from __future__ import annotations

import asyncio
import contextlib
import http.client
import ipaddress
import json
import logging
import re
import socket
import ssl
import urllib.error
import urllib.request
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

_BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata",
}
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]+")
_EXTRA_DISALLOWED_NETWORKS = (
    ipaddress.ip_network("192.88.99.0/24"),  # RFC 7526 deprecated 6to4 relay anycast
    ipaddress.ip_network("::/8"),  # RFC 4291 reserved (covers ::/96, ::ffff:0:0:0/96, 64:ff9b::/96, etc.)
    ipaddress.ip_network("fec0::/10"),  # RFC 3879 deprecated site-local
)


def _strip_header_controls(value: str) -> str:
    return _CONTROL_CHAR_RE.sub(" ", value).strip()


def _is_disallowed_ip(ip_str: str) -> bool:
    if "%" in ip_str:
        return True
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if not ip.is_global:
        return True
    return any(
        ip.version == net.version and ip in net for net in _EXTRA_DISALLOWED_NETWORKS
    )


def _resolve_and_validate_url(url: str) -> tuple[str, str, str] | None:
    """Validate webhook URL against SSRF and return ``(url, hostname, pinned_ip)``."""
    cleaned = (url or "").strip()
    if not cleaned:
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    if parsed.port not in (None, 443):
        return None

    raw_host = parsed.hostname.lower()
    if "%" in raw_host:
        return None
    host = raw_host.rstrip(".")
    if not host or host in _BLOCKED_HOSTNAMES or host.endswith((".local", ".internal")):
        return None

    try:
        ipaddress.ip_address(host)
        if _is_disallowed_ip(host):
            return None
        return cleaned, host, host
    except ValueError:
        try:
            infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        except OSError:
            return None
        if not infos:
            return None
        pinned_ip: str | None = None
        for info in infos:
            resolved_ip = str(info[4][0])
            if _is_disallowed_ip(resolved_ip):
                return None
            if pinned_ip is None:
                pinned_ip = resolved_ip
        if pinned_ip is None:
            return None
        return cleaned, host, pinned_ip


def validate_webhook_url(url: str) -> tuple[str, str] | None:
    """Validate an admin-configured webhook URL against SSRF and unsafe schemes.

    Returns ``(normalized_url, hostname)`` if valid, otherwise ``None``.
    """
    resolved = _resolve_and_validate_url(url)
    if not resolved:
        return None
    return resolved[0], resolved[1]


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse all 3xx redirects so SSRF checks and Bearer tokens cannot be bypassed."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(
            req.full_url,
            code,
            "HTTP redirects are disabled for webhook delivery",
            headers,
            fp,
        )


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Connect directly to the pre-validated IP while verifying TLS SNI against hostname."""

    def __init__(
        self,
        host: str,
        pinned_ip: str,
        timeout: float = 5.0,
        context: ssl.SSLContext | None = None,
    ):
        super().__init__(host=host, port=443, timeout=timeout, context=context)
        self._pinned_ip = pinned_ip
        self._server_hostname = host

    def connect(self) -> None:
        raw_sock = socket.create_connection(
            (self._pinned_ip, self.port),
            timeout=self.timeout,
            source_address=self.source_address,
        )
        if self._tunnel_host:
            self.sock = raw_sock
            self._tunnel()
        self.sock = self._context.wrap_socket(
            raw_sock, server_hostname=self._server_hostname
        )


class _PinnedHTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self, pinned_ip: str, context: ssl.SSLContext):
        super().__init__(context=context)
        self._pinned_ip = pinned_ip

    def https_open(self, req):
        def _factory(host, **kwargs):
            return _PinnedHTTPSConnection(
                host=host,
                pinned_ip=self._pinned_ip,
                timeout=kwargs.get("timeout", 5.0),
                context=self._context,
            )

        return self.do_open(_factory, req)


def _open_webhook_request(
    req: urllib.request.Request, pinned_ip: str, timeout: float = 5.0
):
    ssl_ctx = ssl.create_default_context()
    opener = urllib.request.build_opener(
        _NoRedirectHandler(),
        urllib.request.ProxyHandler({}),
        _PinnedHTTPSHandler(pinned_ip=pinned_ip, context=ssl_ctx),
    )
    return opener.open(req, timeout=timeout)


def _send_webhook_sync(
    webhook_url: str,
    webhook_token: str,
    *,
    email: str,
    name: str,
    note: str,
    app_url: str,
) -> bool:
    validated = _resolve_and_validate_url(webhook_url)
    if not validated:
        logger.warning("Skipping access request webhook: URL failed safety validation")
        return False

    safe_url, host, pinned_ip = validated
    parsed = urlparse(safe_url)
    who = f"{name} ({email})" if name else email
    lines = [f"New access request from {who}"]
    if note:
        lines.append(f'Note: "{note}"')
    if app_url:
        lines.append(f"Review in Connections: {app_url}")
    message = "\n".join(lines)

    headers: dict[str, str] = {"User-Agent": "Connections-App/1.0"}

    if host in {"discord.com", "discordapp.com"} and parsed.path.startswith(
        "/api/webhooks/"
    ):
        body = json.dumps(
            {"content": message, "allowed_mentions": {"parse": []}}
        ).encode("utf-8")
        headers["Content-Type"] = "application/json"
    elif host == "hooks.slack.com" and parsed.path.startswith("/services/"):
        body = json.dumps({"text": message}).encode("utf-8")
        headers["Content-Type"] = "application/json"
    else:
        # Default: ntfy (works with self-hosted ntfy and ntfy.sh)
        body = message.encode("utf-8")
        headers["Content-Type"] = "text/plain; charset=utf-8"
        headers["Title"] = _strip_header_controls("Connections: Access Request")
        headers["Tags"] = "key,bust_in_silhouette"
        if app_url and app_url.lower().startswith("https://"):
            headers["Click"] = _strip_header_controls(app_url)
        if webhook_token and webhook_token.strip():
            headers["Authorization"] = (
                f"Bearer {_strip_header_controls(webhook_token)}"
            )

    req = urllib.request.Request(safe_url, data=body, headers=headers, method="POST")
    try:
        with _open_webhook_request(req, pinned_ip=pinned_ip, timeout=5.0) as resp:
            logger.info(
                f"Sent access request notification to {host} (HTTP {resp.status})"
            )
            return 200 <= resp.status < 300
    except urllib.error.HTTPError as e:
        body_preview = ""
        with contextlib.suppress(OSError):
            raw = e.read(300)
            if raw:
                body_preview = (
                    f" — {_strip_header_controls(raw.decode('utf-8', errors='replace'))}"
                )
        logger.warning(
            f"Failed to deliver access request notification to {host}: HTTP {e.code} {e.reason}{body_preview}"
        )
        return False
    except (urllib.error.URLError, OSError, ValueError) as e:
        logger.warning(f"Failed to deliver access request notification to {host}: {e!r}")
        return False


async def send_access_request_notification(
    webhook_url: str,
    webhook_token: str,
    *,
    email: str,
    name: str,
    note: str,
    app_url: str = "",
) -> bool:
    if not (webhook_url or "").strip():
        return False
    return await asyncio.to_thread(
        _send_webhook_sync,
        webhook_url,
        webhook_token,
        email=email,
        name=name,
        note=note,
        app_url=app_url,
    )
