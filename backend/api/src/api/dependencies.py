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
    CSRF_COOKIE_NAME,
    CSRF_HEADER_NAME,
    AllowlistManager,
    get_session_cookie_name,
    is_admin_email,
    is_auth_required,
    verify_session_token,
)


def get_allowlist_manager(request: Request) -> AllowlistManager:
    return request.app.state.allowlist_manager


def get_access_request_manager(request: Request) -> AccessRequestManager:
    return request.app.state.access_request_manager


def verify_csrf(request: Request) -> None:
    settings = get_settings()
    if not is_auth_required(settings):
        return
    if request.method.upper() not in ("POST", "PUT", "PATCH", "DELETE"):
        return
    cookie_token = request.cookies.get(CSRF_COOKIE_NAME, "")
    header_token = request.headers.get(CSRF_HEADER_NAME, "")
    if (
        not cookie_token
        or not header_token
        or not hmac.compare_digest(cookie_token, header_token)
    ):
        raise HTTPException(status_code=403, detail="CSRF validation failed")


async def get_current_player_id(
    request: Request,
    allowlist_manager: AllowlistManager = Depends(get_allowlist_manager),
) -> str:
    settings = get_settings()
    cookie_name = get_session_cookie_name(settings)
    session_token = request.cookies.get(cookie_name)

    if not is_auth_required(settings):
        if session_token and settings.SESSION_SECRET:
            email = verify_session_token(session_token, settings.SESSION_SECRET)
            if email:
                return email
        return "local-player"

    if not session_token or not settings.SESSION_SECRET:
        raise HTTPException(status_code=401, detail="Authentication required")

    email = verify_session_token(session_token, settings.SESSION_SECRET)
    if not email:
        raise HTTPException(status_code=401, detail="Session expired or invalid")

    if not await allowlist_manager.is_allowed(email):
        raise HTTPException(status_code=403, detail="Account is not authorized")

    return email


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
    request: Request,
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
    request: Request,
    async_db_client: FireStoreAsyncClient = Depends(get_async_firestore_client),
    async_limiter: AsyncLimiter = Depends(get_async_firestore_limiter),
) -> Session:
    return Session(async_db_client=async_db_client, async_limiter=async_limiter)
