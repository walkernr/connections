from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
from typing import NamedTuple

from aiolimiter import AsyncLimiter
from google.auth.transport import requests as google_requests
from google.cloud.firestore import ArrayRemove, ArrayUnion
from google.cloud.firestore import AsyncClient as FireStoreAsyncClient
from google.oauth2 import id_token
from settings.settings import Settings

logger = logging.getLogger(__name__)

PROD_SESSION_COOKIE_NAME = "__Host-connections_session"
LOCAL_SESSION_COOKIE_NAME = "connections_session"
CSRF_COOKIE_NAME = "connections_csrf"
CSRF_HEADER_NAME = "x-csrf-token"

_VALID_GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}
_ACCESS_REQUEST_TOKEN_PREFIX = "req."
_ACCESS_REQUEST_PURPOSE = "access_request"


class GoogleIdentity(NamedTuple):
    email: str
    name: str


def is_auth_required(settings: Settings) -> bool:
    if settings.AUTH_REQUIRED is not None:
        return settings.AUTH_REQUIRED
    return settings.DEPLOYMENT_ENV == "gcp"


def is_secure_cookie_env(settings: Settings) -> bool:
    return settings.DEPLOYMENT_ENV == "gcp"


def get_session_cookie_name(settings: Settings) -> str:
    return (
        PROD_SESSION_COOKIE_NAME
        if is_secure_cookie_env(settings)
        else LOCAL_SESSION_COOKIE_NAME
    )


def get_normalized_admin_emails(settings: Settings) -> set[str]:
    return {
        e.strip().lower()
        for e in (settings.ADMIN_EMAILS or [])
        if isinstance(e, str) and e.strip()
    }


def is_admin_email(email: str, settings: Settings) -> bool:
    if not is_auth_required(settings):
        # Local dev without auth allows testing the Admin Access UI against the dev DB.
        return True
    normalized = email.strip().lower()
    if not normalized:
        return False
    return normalized in get_normalized_admin_emails(settings)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def create_session_token(email: str, secret: str, ttl_seconds: int) -> str:
    if not secret:
        raise ValueError("SESSION_SECRET must not be empty")
    now = int(time.time())
    payload = {
        "email": email.strip().lower(),
        "iat": now,
        "exp": now + ttl_seconds,
    }
    payload_b64 = _b64url_encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    signature = hmac.new(
        secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256
    ).digest()
    return f"{payload_b64}.{_b64url_encode(signature)}"


def verify_session_token(token: str, secret: str) -> str | None:
    if not token or not secret or "." not in token:
        return None
    if token.startswith(_ACCESS_REQUEST_TOKEN_PREFIX):
        return None
    parts = token.split(".")
    if len(parts) != 2:
        return None
    payload_b64, sig_b64 = parts
    expected_sig = _b64url_encode(
        hmac.new(
            secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256
        ).digest()
    )
    if not hmac.compare_digest(sig_b64, expected_sig):
        return None
    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception:
        return None
    if payload.get("purpose") is not None:
        return None
    email = payload.get("email")
    exp = payload.get("exp")
    if not isinstance(email, str) or not isinstance(exp, (int, float)):
        return None
    if time.time() >= exp:
        return None
    normalized = email.strip().lower()
    return normalized or None


def create_access_request_token(
    email: str, name: str, secret: str, ttl_seconds: int = 600
) -> str:
    if not secret:
        raise ValueError("SESSION_SECRET must not be empty")
    now = int(time.time())
    payload = {
        "purpose": _ACCESS_REQUEST_PURPOSE,
        "email": email.strip().lower(),
        "name": (name or "").strip()[:120],
        "iat": now,
        "exp": now + ttl_seconds,
    }
    payload_b64 = _b64url_encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    signing_input = f"{_ACCESS_REQUEST_TOKEN_PREFIX}{payload_b64}".encode("ascii")
    signature = hmac.new(
        secret.encode("utf-8"), signing_input, hashlib.sha256
    ).digest()
    return f"{_ACCESS_REQUEST_TOKEN_PREFIX}{payload_b64}.{_b64url_encode(signature)}"


def verify_access_request_token(token: str, secret: str) -> GoogleIdentity | None:
    if not token or not secret or not token.startswith(_ACCESS_REQUEST_TOKEN_PREFIX):
        return None
    body = token[len(_ACCESS_REQUEST_TOKEN_PREFIX) :]
    parts = body.split(".")
    if len(parts) != 2:
        return None
    payload_b64, sig_b64 = parts
    signing_input = f"{_ACCESS_REQUEST_TOKEN_PREFIX}{payload_b64}".encode("ascii")
    expected_sig = _b64url_encode(
        hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    )
    if not hmac.compare_digest(sig_b64, expected_sig):
        return None
    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception:
        return None
    if payload.get("purpose") != _ACCESS_REQUEST_PURPOSE:
        return None
    email = payload.get("email")
    name = payload.get("name", "")
    exp = payload.get("exp")
    if (
        not isinstance(email, str)
        or not isinstance(name, str)
        or not isinstance(exp, (int, float))
    ):
        return None
    if time.time() >= exp:
        return None
    normalized = email.strip().lower()
    if not normalized:
        return None
    return GoogleIdentity(email=normalized, name=name.strip())


def generate_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def _verify_google_id_token_sync(credential: str, client_id: str) -> GoogleIdentity:
    idinfo = id_token.verify_oauth2_token(
        credential,
        google_requests.Request(),
        client_id,
    )
    issuer = idinfo.get("iss")
    if issuer not in _VALID_GOOGLE_ISSUERS:
        raise ValueError("Invalid Google token issuer")
    if not idinfo.get("email_verified"):
        raise ValueError("Google account email is not verified")
    email = idinfo.get("email")
    if not isinstance(email, str) or not email.strip():
        raise ValueError("Google token missing email claim")
    raw_name = idinfo.get("name")
    name = raw_name.strip()[:120] if isinstance(raw_name, str) else ""
    return GoogleIdentity(email=email.strip().lower(), name=name)


async def verify_google_id_token(credential: str, client_id: str) -> GoogleIdentity:
    return await asyncio.to_thread(_verify_google_id_token_sync, credential, client_id)


class AllowlistManager:
    def __init__(
        self,
        async_db_client: FireStoreAsyncClient | None,
        async_db_limiter: AsyncLimiter | None,
        bootstrap_emails: list[str] | None = None,
        cache_ttl_seconds: int = 60,
    ):
        self.async_db_client = async_db_client
        self.async_db_limiter = async_db_limiter
        self.bootstrap_emails: set[str] = {
            e.strip().lower() for e in (bootstrap_emails or []) if e and e.strip()
        }
        self.cache_ttl_seconds = cache_ttl_seconds
        self._cached_emails: set[str] | None = None
        self._last_loaded: float = 0.0

    def invalidate(self) -> None:
        self._cached_emails = None
        self._last_loaded = 0.0

    async def get_allowed_emails(self, force_refresh: bool = False) -> set[str]:
        now = time.monotonic()
        if (
            not force_refresh
            and self._cached_emails is not None
            and (now - self._last_loaded) < self.cache_ttl_seconds
        ):
            return self._cached_emails

        firestore_emails: set[str] = set()
        if self.async_db_client is not None:
            try:
                doc_ref = self.async_db_client.collection("config").document("auth")
                if self.async_db_limiter is not None:
                    async with self.async_db_limiter:
                        doc = await doc_ref.get()
                else:
                    doc = await doc_ref.get()
                if doc.exists:
                    data = doc.to_dict() or {}
                    raw_emails = data.get("allowed_emails", [])
                    if isinstance(raw_emails, list):
                        firestore_emails = {
                            e.strip().lower()
                            for e in raw_emails
                            if isinstance(e, str) and e.strip()
                        }
            except Exception as e:
                logger.error(f"Failed to read Firestore allowlist: {e!r}")
                # Fail closed when uncached; if previously cached, avoid locking out active users on transient blips.
                if self._cached_emails is not None:
                    return self._cached_emails
                return set(self.bootstrap_emails)

        self._cached_emails = self.bootstrap_emails | firestore_emails
        self._last_loaded = now
        return self._cached_emails

    async def is_allowed(self, email: str) -> bool:
        normalized = email.strip().lower()
        if not normalized:
            return False
        allowed = await self.get_allowed_emails(force_refresh=False)
        if normalized in allowed:
            return True
        # Refresh once if cache is older than 5s so newly added users gain immediate access.
        if (time.monotonic() - self._last_loaded) >= 5.0:
            allowed = await self.get_allowed_emails(force_refresh=True)
            return normalized in allowed
        return False

    async def add_allowed_email(self, email: str) -> None:
        normalized = email.strip().lower()
        if not normalized or self.async_db_client is None:
            return
        doc_ref = self.async_db_client.collection("config").document("auth")
        if self.async_db_limiter is not None:
            async with self.async_db_limiter:
                await doc_ref.set(
                    {"allowed_emails": ArrayUnion([normalized])}, merge=True
                )
        else:
            await doc_ref.set({"allowed_emails": ArrayUnion([normalized])}, merge=True)
        self.invalidate()

    async def remove_allowed_email(self, email: str) -> None:
        normalized = email.strip().lower()
        if not normalized or self.async_db_client is None:
            return
        doc_ref = self.async_db_client.collection("config").document("auth")
        if self.async_db_limiter is not None:
            async with self.async_db_limiter:
                await doc_ref.set(
                    {"allowed_emails": ArrayRemove([normalized])}, merge=True
                )
        else:
            await doc_ref.set(
                {"allowed_emails": ArrayRemove([normalized])}, merge=True
            )
        self.invalidate()
