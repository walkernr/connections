from fastapi import Depends, Request
from settings import Settings, get_settings
from schemas.schemas import GenerateGameRequest, Game, GameStateResponse
from generator.generator import GameGenerator
from google.genai.client import AsyncClient
from aiolimiter import AsyncLimiter


def get_async_client(request: Request) -> AsyncClient:
    return request.app.state.async_client


def get_limiter(request: Request) -> AsyncLimiter:
    return request.app.state.limiter


def get_games(request: Request) -> dict[str, Game]:
    return request.app.state.games


def get_game_states(request: Request) -> dict[str, GameStateResponse]:
    return request.app.state.game_states


def get_game_settings(
    request: GenerateGameRequest, settings: Settings = Depends(get_settings)
) -> Settings:
    """
    Creates a copy of the settings with overrides from the request.
    """
    # Create a copy of the settings to avoid mutating the cached instance
    game_settings = settings.model_copy()

    # Override with request values
    game_settings.MODEL_NAME = request.model_name
    game_settings.THINKING_LEVEL = request.thinking_level
    game_settings.TEMPERATURE = request.temperature
    game_settings.N_CONNECTIONS = request.n_connections
    game_settings.N_ENTRIES = request.n_entries
    game_settings.MAX_MISTAKES = request.max_mistakes

    return game_settings


def get_game_generator(
    settings: Settings = Depends(get_game_settings),
    client: AsyncClient = Depends(get_async_client),
    limiter: AsyncLimiter = Depends(get_limiter),
) -> GameGenerator:
    return GameGenerator(settings=settings, client=client, limiter=limiter)
