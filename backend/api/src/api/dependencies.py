from fastapi import Depends, Request
from settings import Settings, get_settings
from schemas.schemas import GenerateGameRequest
from generator.generator import GameGenerator
from google.genai.client import AsyncClient
from aiolimiter import AsyncLimiter


def get_async_client(request: Request) -> AsyncClient:
    return request.app.state.async_client


def get_limiter(request: Request) -> AsyncLimiter:
    return request.app.state.limiter


def get_game_settings(
    request: GenerateGameRequest, settings: Settings = Depends(get_settings)
) -> Settings:
    """
    Creates a copy of the settings with overrides from the request.
    """
    # Create a copy of the settings to avoid mutating the cached instance
    game_settings = settings.model_copy()

    # Override with request values
    game_settings.N_CONNECTIONS = request.n_connections
    game_settings.N_ENTRIES = request.n_entries
    game_settings.MAX_MISTAKES = request.max_mistakes
    game_settings.THINKING_LEVEL = request.thinking_level

    return game_settings


def get_game_generator(
    settings: Settings = Depends(get_game_settings),
    client: AsyncClient = Depends(get_async_client),
    limiter: AsyncLimiter = Depends(get_limiter),
) -> GameGenerator:
    return GameGenerator(settings=settings, client=client, limiter=limiter)
