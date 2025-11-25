from functools import lru_cache
from fastapi import Depends
from .settings import Settings
from schemas.schemas import GenerateGameRequest
from generator.generator import GameGenerator


@lru_cache
def get_settings():
    return Settings()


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
) -> GameGenerator:
    return GameGenerator(settings=settings)
