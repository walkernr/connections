from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import json
import logging
import socket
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


def _strip_header_newlines(value: str) -> str:
    return value.replace("\r", " ").replace("\n", " ").strip()


def _is_disallowed_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_webhook_url(url: str) -> tuple[str, str] | None:
    """Validate an admin-configured webhook URL against SSRF and unsafe schemes.

    Returns ``(normalized_url, hostname)`` if valid, otherwise ``None``.
    """
    cleaned = (url or "").strip()
    if not cleaned:
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        return None

    host = parsed.hostname.lower()
    if host in _BLOCKED_HOSTNAMES or host.endswith((".local", ".internal")):
        return None

    # Reject literal private/loopback/link-local/metadata IP addresses.
    try:
        ipaddress.ip_address(host)
        if _is_disallowed_ip(host):
            return None
    except ValueError:
        # Hostname — resolve DNS and ensure no resolved address is private/internal.
        try:
            infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
        except OSError:
            return None
        if not infos:
            return None
        for info in infos:
            if _is_disallowed_ip(info[4][0]):
                return None

    return cleaned, host


def _send_webhook_sync(
    webhook_url: str,
    webhook_token: str,
    *,
    email: str,
    name: str,
    note: str,
    app_url: str,
) -> bool:
    validated = validate_webhook_url(webhook_url)
    if not validated:
        logger.warning("Skipping access request webhook: URL failed safety validation")
        return False

    safe_url, host = validated
    who = f"{name} ({email})" if name else email
    lines = [f"New access request from {who}"]
    if note:
        lines.append(f'Note: "{note}"')
    if app_url:
        lines.append(f"Review in Connections: {app_url}")
    message = "\n".join(lines)

    headers: dict[str, str] = {"User-Agent": "Connections-App/1.0"}
    lower_url = safe_url.lower()

    if "discord.com/api/webhooks/" in lower_url or "discordapp.com/api/webhooks/" in lower_url:
        body = json.dumps({"content": message}).encode("utf-8")
        headers["Content-Type"] = "application/json"
    elif "hooks.slack.com/" in lower_url:
        body = json.dumps({"text": message}).encode("utf-8")
        headers["Content-Type"] = "application/json"
    else:
        # Default: ntfy (works with https://ntfy.sh/<topic> and self-hosted ntfy servers)
        body = message.encode("utf-8")
        headers["Content-Type"] = "text/plain; charset=utf-8"
        headers["Title"] = _strip_header_newlines("Connections: Access Request")
        headers["Tags"] = "key,bust_in_silhouette"
        if app_url and app_url.lower().startswith("https://"):
            headers["Click"] = _strip_header_newlines(app_url)
        if webhook_token and webhook_token.strip():
            headers["Authorization"] = f"Bearer {_strip_header_newlines(webhook_token)}"

    req = urllib.request.Request(safe_url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            logger.info(
                f"Sent access request notification to {host} (HTTP {resp.status})"
            )
            return 200 <= resp.status < 300
    except urllib.error.HTTPError as e:
        body_preview = ""
        with contextlib.suppress(OSError):
            raw = e.read(300)
            if raw:
                body_preview = f" — {_strip_header_newlines(raw.decode('utf-8', errors='replace'))}"
        logger.warning(
            f"Failed to deliver access request notification to {host}: HTTP {e.code} {e.reason}{body_preview}"
        )
        return False
    except Exception as e:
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
