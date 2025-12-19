from copy import deepcopy
import asyncio
from google.genai.client import AsyncClient
from aiolimiter import AsyncLimiter
from google.genai.types import (
    GenerateContentConfig,
    AutomaticFunctionCallingConfig,
    ThinkingLevel,
    ThinkingConfig,
    Content,
    Part,
)
from collections.abc import AsyncIterator
import logging
from settings import Settings
from schemas.schemas import GameSpec, Connection, GameGenerationEvent
from .response_schema import game
from .system_instruction import generate_system_instruction

logger = logging.getLogger(__name__)


class GameGenerator:
    def __init__(self, settings: Settings, client: AsyncClient, limiter: AsyncLimiter):
        self.settings = settings
        self.client = client
        self.limiter = limiter

    async def generate_game(
        self,
        generation_config: GenerateContentConfig,
        n_connections: int,
        n_entries: int,
    ):
        async with self.limiter:
            game = await self.client.models.generate_content(
                model=self.settings.MODEL_NAME,
                contents=[
                    Content(
                        parts=[
                            Part.from_text(
                                text=f"Please construct a game of connections based on the provided instructions and schema.\nn_entries: {n_entries}\nn_connections: {n_connections}"
                            )
                        ]
                    )
                ],
                config=generation_config,
            )
        return game

    async def create_game(self) -> AsyncIterator[GameGenerationEvent]:
        n_connections = self.settings.N_CONNECTIONS
        n_entries = self.settings.N_ENTRIES
        thinking_level = self.settings.THINKING_LEVEL

        logger.info(
            f"Starting game generation with n_connections={n_connections}, n_entries={n_entries}, thinking_level={thinking_level}"
        )
        yield GameGenerationEvent(
            type="status", message="Initializing game generation..."
        )

        game_spec = deepcopy(game)
        game_spec.min_items = n_connections
        game_spec.max_items = n_connections
        game_spec.items.properties["entries"].min_items = n_entries
        game_spec.items.properties["entries"].max_items = n_entries

        if self.settings.MODEL_NAME == "gemini-3-pro-preview":
            t_level = (
                ThinkingLevel.LOW if thinking_level == "LOW" else ThinkingLevel.HIGH
            )
        else:
            if thinking_level == "MINIMAL":
                t_level = ThinkingLevel.MINIMAL
            elif thinking_level == "LOW":
                t_level = ThinkingLevel.LOW
            elif thinking_level == "MEDIUM":
                t_level = ThinkingLevel.MEDIUM
            else:
                t_level = ThinkingLevel.HIGH
        temperature = min(2, max(0, self.settings.TEMPERATURE))
        generation_config = GenerateContentConfig(
            system_instruction=generate_system_instruction(),
            temperature=temperature,
            response_mime_type="application/json",
            response_schema=game_spec,
            thinking_config=ThinkingConfig(
                include_thoughts=True, thinking_level=t_level
            ),
            automatic_function_calling=AutomaticFunctionCallingConfig(disable=True),
        )

        yield GameGenerationEvent(
            type="status",
            message="Consulting the Game Master (this may take a moment)...",
        )

        try:
            # Run generation in a separate task to allow yielding keep-alive events
            task = asyncio.create_task(
                self.generate_game(generation_config, n_connections, n_entries)
            )

            while not task.done():
                yield GameGenerationEvent(type="status", message="Thinking...")
                await asyncio.sleep(2)

            response = await task

            yield GameGenerationEvent(type="status", message="Game generated!")

            connections = [Connection(**conn) for conn in response.parsed]
            yield GameGenerationEvent(
                type="result", data=GameSpec(connections=connections)
            )

        except Exception as e:
            logger.error(f"Game generation failed: {e}")
            yield GameGenerationEvent(type="error", message=str(e))
            raise e
