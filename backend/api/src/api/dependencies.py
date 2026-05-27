from aiolimiter import AsyncLimiter
from fastapi import Depends, Request
from generator.generator import GameGenerator
from google.cloud.firestore import Client
from google.genai.client import AsyncClient
from schemas.game import Game
from session.session import Session


def get_async_genai_client(request: Request) -> AsyncClient:
    return request.app.state.async_genai_client


def get_async_genai_limiter(request: Request) -> AsyncLimiter:
    return request.app.state.async_genai_limiter


def get_firestore_client(request: Request) -> Client:
    return request.app.state.firebase_client


def get_examples(request: Request) -> list[Game]:
    return request.app.state.examples


def get_game_generator(
    request: Request,
    db_client: Client = Depends(get_firestore_client),
    async_genai_client: AsyncClient = Depends(get_async_genai_client),
    async_genai_limiter: AsyncLimiter = Depends(get_async_genai_limiter),
    examples: list[Game] = Depends(get_examples),
) -> GameGenerator:
    return GameGenerator(
        db_client=db_client,
        genai_client=async_genai_client,
        genai_limiter=async_genai_limiter,
        examples=examples,
    )


def get_session(
    request: Request,
    db_client: Client = Depends(get_firestore_client),
) -> Session:
    return Session(db_client=db_client)
