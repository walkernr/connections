from __future__ import annotations

import hmac
from collections import deque

from aiolimiter import AsyncLimiter
from fastapi import Depends, HTTPException, Request
from generator.generator import GameGenerator
from google.cloud.firestore import AsyncClient as FireStoreAsyncClient
from google.genai.client import AsyncClient as GenAIAsyncClient
from schemas.game import Game
from session.session import Session
from settings import get_settings

from api.access_requests import AccessRequestManager
from api.auth import (
    CSRF_HEADER_NAME,
    AllowlistManager,
    get_csrf_cookie_name,
    get_session_cookie_name,
    is_admin_email,
    is_auth_required,
    verify_session_claims,
)
from api.rate_limit import (
    ConcurrentUserGuard,
    SlidingWindowRateLimiter,
    extract_client_ip,
)


def get_allowlist_manager(request: Request) -> AllowlistManager:
    return request.app.state.allowlist_manager


def get_access_request_manager(request: Request) -> AccessRequestManager:
    return request.app.state.access_request_manager


def get_auth_rate_limiter(request: Request) -> SlidingWindowRateLimiter:
    return request.app.state.auth_rate_limiter


def get_game_create_rate_limiter(request: Request) -> SlidingWindowRateLimiter:
    return request.app.state.game_create_rate_limiter


def get_active_generation_guard(request: Request) -> ConcurrentUserGuard:
    return request.app.state.active_generation_guard


def enforce_auth_rate_limit(
    request: Request,
    limiter: SlidingWindowRateLimiter = Depends(get_auth_rate_limiter),
) -> None:
    ip = extract_client_ip(request)
    allowed, retry_after = limiter.check(ip)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Too many authentication attempts. Please wait a moment and try again.",
            headers={"Retry-After": str(retry_after)},
        )


def verify_csrf(request: Request) -> None:
    settings = get_settings()
    if not is_auth_required(settings):
        return
    if request.method.upper() not in ("POST", "PUT", "PATCH", "DELETE"):
        return
    csrf_cookie_name = get_csrf_cookie_name(settings)
    cookie_token = request.cookies.get(csrf_cookie_name, "")
    header_token = request.headers.get(CSRF_HEADER_NAME, "")
    if (
        not cookie_token
        or not header_token
        or not cookie_token.isascii()
        or not header_token.isascii()
        or not hmac.compare_digest(
            cookie_token.encode("ascii"), header_token.encode("ascii")
        )
    ):
        raise HTTPException(status_code=403, detail="CSRF validation failed")


async def get_current_player_id(
    request: Request,
    allowlist_manager: AllowlistManager = Depends(get_allowlist_manager),
) -> str:
    settings = get_settings()
    cookie_name = get_session_cookie_name(settings)
    session_token = request.cookies.get(cookie_name)
    session_secret = settings.SESSION_SECRET.get_secret_value()

    if not is_auth_required(settings):
        if session_token and session_secret:
            claims = verify_session_claims(session_token, session_secret)
            if claims:
                return claims.email
        return "local-player"

    if not session_token or not session_secret:
        raise HTTPException(status_code=401, detail="Authentication required")

    claims = verify_session_claims(session_token, session_secret)
    if not claims:
        raise HTTPException(status_code=401, detail="Session expired or invalid")

    if await allowlist_manager.is_token_revoked(claims.email, claims.iat):
        raise HTTPException(status_code=401, detail="Session expired or invalid")

    if not await allowlist_manager.is_allowed(claims.email):
        raise HTTPException(status_code=403, detail="Account is not authorized")

    return claims.email


async def require_admin(
    player_id: str = Depends(get_current_player_id),
) -> str:
    settings = get_settings()
    if not is_admin_email(player_id, settings):
        raise HTTPException(status_code=403, detail="Admin privileges required")
    return player_id


def get_async_genai_client(request: Request) -> GenAIAsyncClient:
    return request.app.state.async_genai_client


def get_async_genai_limiter(request: Request) -> AsyncLimiter:
    return request.app.state.async_genai_limiter


def get_async_firestore_client(request: Request) -> FireStoreAsyncClient:
    return request.app.state.async_firestore_client


def get_async_firestore_limiter(request: Request) -> AsyncLimiter:
    return request.app.state.async_firestore_limiter


def get_examples(request: Request) -> list[Game]:
    return request.app.state.examples


def get_seed_vocabulary(request: Request) -> list[str]:
    return request.app.state.seed_vocabulary


def get_recent_categories(request: Request) -> deque[str]:
    return request.app.state.recent_categories


def get_game_generator(
    async_db_client: FireStoreAsyncClient = Depends(get_async_firestore_client),
    async_db_limiter: AsyncLimiter = Depends(get_async_firestore_limiter),
    async_genai_client: GenAIAsyncClient = Depends(get_async_genai_client),
    async_genai_limiter: AsyncLimiter = Depends(get_async_genai_limiter),
    examples: list[Game] = Depends(get_examples),
    seed_vocabulary: list[str] = Depends(get_seed_vocabulary),
    recent_categories: deque[str] = Depends(get_recent_categories),
) -> GameGenerator:
    return GameGenerator(
        async_db_client=async_db_client,
        async_db_limiter=async_db_limiter,
        async_genai_client=async_genai_client,
        async_genai_limiter=async_genai_limiter,
        examples=examples,
        seed_vocabulary=seed_vocabulary,
        recent_categories=recent_categories,
    )


def get_session(
    async_db_client: FireStoreAsyncClient = Depends(get_async_firestore_client),
    async_limiter: AsyncLimiter = Depends(get_async_firestore_limiter),
) -> Session:
    return Session(async_db_client=async_db_client, async_limiter=async_limiter)
