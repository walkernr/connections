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

import requests
from aiolimiter import AsyncLimiter
from google.auth.transport import requests as google_requests
from google.cloud.firestore import ArrayRemove, ArrayUnion
from google.cloud.firestore import AsyncClient as FireStoreAsyncClient
from google.oauth2 import id_token
from settings.settings import Settings

from api.access_requests import is_valid_email

logger = logging.getLogger(__name__)

PROD_SESSION_COOKIE_NAME = "__Host-connections_session"
LOCAL_SESSION_COOKIE_NAME = "connections_session"
PROD_CSRF_COOKIE_NAME = "__Host-connections_csrf"
LOCAL_CSRF_COOKIE_NAME = "connections_csrf"
CSRF_COOKIE_NAME = LOCAL_CSRF_COOKIE_NAME
CSRF_HEADER_NAME = "x-csrf-token"

_VALID_GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}
_ACCESS_REQUEST_TOKEN_PREFIX = "req."
_ACCESS_REQUEST_PURPOSE = "access_request"

# Reuse a pooled HTTP session for Google's JWKS certificate verification
_GOOGLE_HTTP_SESSION = requests.Session()


class _TimeoutGoogleRequest(google_requests.Request):
    def __init__(self, session: requests.Session, default_timeout: float = 5.0):
        super().__init__(session=session)
        self._default_timeout = default_timeout

    def __call__(self, *args, **kwargs):
        kwargs.setdefault("timeout", self._default_timeout)
        return super().__call__(*args, **kwargs)


_SHARED_GOOGLE_REQUEST = _TimeoutGoogleRequest(_GOOGLE_HTTP_SESSION, default_timeout=5.0)


class GoogleIdentity(NamedTuple):
    email: str
    name: str


class SessionClaims(NamedTuple):
    email: str
    iat: float
    exp: float


def _email_hash(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()[:32]


def is_auth_required(settings: Settings) -> bool:
    if settings.AUTH_REQUIRED is not None:
        return settings.AUTH_REQUIRED
    return settings.DEPLOYMENT_ENV.strip().lower() != "local"


def is_secure_cookie_env(settings: Settings) -> bool:
    if settings.COOKIE_SECURE is not None:
        return settings.COOKIE_SECURE
    return settings.DEPLOYMENT_ENV.strip().lower() != "local"


def get_session_cookie_name(settings: Settings) -> str:
    return (
        PROD_SESSION_COOKIE_NAME
        if is_secure_cookie_env(settings)
        else LOCAL_SESSION_COOKIE_NAME
    )


def get_csrf_cookie_name(settings: Settings) -> str:
    return (
        PROD_CSRF_COOKIE_NAME
        if is_secure_cookie_env(settings)
        else LOCAL_CSRF_COOKIE_NAME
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


def verify_session_claims(token: str, secret: str) -> SessionClaims | None:
    if not token or not secret or "." not in token or not token.isascii():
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
    if not hmac.compare_digest(sig_b64.encode("ascii"), expected_sig.encode("ascii")):
        return None
    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(payload, dict) or payload.get("purpose") is not None:
        return None
    email = payload.get("email")
    exp = payload.get("exp")
    iat = payload.get("iat", 0)
    if (
        not isinstance(email, str)
        or not isinstance(exp, (int, float))
        or not isinstance(iat, (int, float))
    ):
        return None
    if time.time() >= exp:
        return None
    normalized = email.strip().lower()
    if not normalized:
        return None
    return SessionClaims(email=normalized, iat=float(iat), exp=float(exp))


def verify_session_token(token: str, secret: str) -> str | None:
    claims = verify_session_claims(token, secret)
    return claims.email if claims else None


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
    if (
        not token
        or not secret
        or not token.isascii()
        or not token.startswith(_ACCESS_REQUEST_TOKEN_PREFIX)
    ):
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
    if not hmac.compare_digest(sig_b64.encode("ascii"), expected_sig.encode("ascii")):
        return None
    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(payload, dict) or payload.get("purpose") != _ACCESS_REQUEST_PURPOSE:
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


def _has_jwt_shape(credential: str) -> bool:
    if not credential or len(credential) > 8192 or not credential.isascii():
        return False
    parts = credential.split(".")
    return len(parts) == 3 and all(bool(p) for p in parts)


def _verify_google_id_token_sync(credential: str, client_id: str) -> GoogleIdentity:
    if not _has_jwt_shape(credential):
        raise ValueError("Malformed Google ID token")
    idinfo = id_token.verify_oauth2_token(
        credential,
        _SHARED_GOOGLE_REQUEST,
        client_id,
    )
    issuer = idinfo.get("iss")
    if issuer not in _VALID_GOOGLE_ISSUERS:
        raise ValueError("Invalid Google token issuer")
    if idinfo.get("email_verified") is not True:
        raise ValueError("Google account email is not verified")
    email = idinfo.get("email")
    if not isinstance(email, str) or not is_valid_email(email):
        raise ValueError("Google token missing valid email claim")
    raw_name = idinfo.get("name")
    name = raw_name.strip()[:120] if isinstance(raw_name, str) else ""
    return GoogleIdentity(email=email.strip().lower(), name=name)


async def verify_google_id_token(credential: str, client_id: str) -> GoogleIdentity:
    if not _has_jwt_shape(credential):
        raise ValueError("Malformed Google ID token")
    return await asyncio.to_thread(_verify_google_id_token_sync, credential, client_id)


class AllowlistManager:
    def __init__(
        self,
        async_db_client: FireStoreAsyncClient | None,
        async_db_limiter: AsyncLimiter | None,
        bootstrap_emails: list[str] | None = None,
        cache_ttl_seconds: int = 15,
    ):
        self.async_db_client = async_db_client
        self.async_db_limiter = async_db_limiter
        self.bootstrap_emails: set[str] = {
            e.strip().lower() for e in (bootstrap_emails or []) if e and e.strip()
        }
        self.cache_ttl_seconds = max(1, cache_ttl_seconds)
        self._cached_emails: set[str] | None = None
        self._cached_revocations: dict[str, float] = {}
        self._last_loaded: float = 0.0
        self._lock = asyncio.Lock()

    def invalidate(self) -> None:
        self._cached_emails = None
        self._last_loaded = 0.0

    async def _load_auth_config(self, force_refresh: bool = False) -> None:
        now = time.monotonic()
        if (
            not force_refresh
            and self._cached_emails is not None
            and (now - self._last_loaded) < self.cache_ttl_seconds
        ):
            return

        async with self._lock:
            now = time.monotonic()
            if (
                not force_refresh
                and self._cached_emails is not None
                and (now - self._last_loaded) < self.cache_ttl_seconds
            ):
                return

            firestore_emails: set[str] = set()
            revoked_before: dict[str, float] = {}
            if self.async_db_client is not None:
                try:
                    doc_ref = self.async_db_client.collection("config").document("auth")
                    if self.async_db_limiter is not None:
                        async with self.async_db_limiter:
                            doc = await asyncio.wait_for(doc_ref.get(), timeout=10.0)
                    else:
                        doc = await asyncio.wait_for(doc_ref.get(), timeout=10.0)
                    if doc.exists:
                        data = doc.to_dict() or {}
                        raw_emails = data.get("allowed_emails", [])
                        if isinstance(raw_emails, list):
                            firestore_emails = {
                                e.strip().lower()
                                for e in raw_emails
                                if isinstance(e, str) and e.strip()
                            }
                        raw_rev = data.get("revoked_before", {})
                        if isinstance(raw_rev, dict):
                            revoked_before = {
                                str(k): float(v)
                                for k, v in raw_rev.items()
                                if isinstance(v, (int, float))
                            }
                except Exception as e:  # noqa: BLE001 — fail-safe stale fallback on Firestore RPC errors
                    logger.error(f"Failed to read Firestore allowlist: {e!r}")
                    # Allow brief stale fallback (up to 2x TTL) on transient blips, then fail closed
                    max_stale = max(self.cache_ttl_seconds * 2, 30)
                    if (
                        self._cached_emails is not None
                        and (now - self._last_loaded) <= max_stale
                    ):
                        return
                    self._cached_emails = set(self.bootstrap_emails)
                    return

            self._cached_emails = self.bootstrap_emails | firestore_emails
            self._cached_revocations = revoked_before
            self._last_loaded = time.monotonic()

    async def get_allowed_emails(self, force_refresh: bool = False) -> set[str]:
        await self._load_auth_config(force_refresh=force_refresh)
        return set(self._cached_emails or self.bootstrap_emails)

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

    async def is_token_revoked(self, email: str, token_iat: float) -> bool:
        normalized = email.strip().lower()
        if not normalized:
            return True
        await self._load_auth_config(force_refresh=False)
        cutoff = self._cached_revocations.get(_email_hash(normalized), 0.0)
        return cutoff > token_iat

    async def revoke_user_sessions(self, email: str) -> None:
        normalized = email.strip().lower()
        if not normalized:
            return
        revoked_at = time.time()
        key = _email_hash(normalized)
        self._cached_revocations[key] = revoked_at
        if self.async_db_client is None:
            return
        doc_ref = self.async_db_client.collection("config").document("auth")
        payload = {"revoked_before": {key: revoked_at}}
        try:
            if self.async_db_limiter is not None:
                async with self.async_db_limiter:
                    await doc_ref.set(payload, merge=True)
            else:
                await doc_ref.set(payload, merge=True)
        except Exception as e:  # noqa: BLE001 — best-effort revocation persistence on logout
            logger.warning(f"Failed to persist session revocation timestamp: {e!r}")
        self.invalidate()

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
        revoked_at = time.time()
        key = _email_hash(normalized)
        doc_ref = self.async_db_client.collection("config").document("auth")
        payload = {
            "allowed_emails": ArrayRemove([normalized]),
            "revoked_before": {key: revoked_at},
        }
        if self.async_db_limiter is not None:
            async with self.async_db_limiter:
                await doc_ref.set(payload, merge=True)
        else:
            await doc_ref.set(payload, merge=True)
        self.invalidate()
