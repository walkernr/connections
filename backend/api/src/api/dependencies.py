from collections import deque

from aiolimiter import AsyncLimiter
from fastapi import Depends, Request
from generator.generator import GameGenerator
from google.cloud.firestore import AsyncClient as FireStoreAsyncClient
from google.genai.client import AsyncClient as GenAIAsyncClient
from schemas.game import Game
from session.session import Session


def get_current_player_id(request: Request) -> str:
    iap_email = request.headers.get("x-goog-authenticated-user-email")
    if iap_email:
        return iap_email.split(":")[-1]
    return "local-player"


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
