from copy import deepcopy
import asyncio
from google.genai.client import BaseApiClient, AsyncClient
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
from schemas.schemas import GameSpec, Connection, GameGenerationEvent
from .response_schema import game
from .system_instruction import generate_system_instruction

logger = logging.getLogger(__name__)


class GameGenerator:
    def __init__(self, settings):
        self.settings = settings
        self.client = AsyncClient(
            api_client=BaseApiClient(
                api_key=settings.GEMINI_API_KEY,
            )
        )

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

        t_level = ThinkingLevel.HIGH if thinking_level == "HIGH" else ThinkingLevel.LOW

        generation_config = GenerateContentConfig(
            system_instruction=generate_system_instruction(),
            temperature=self.settings.GEMINI_GENERATION_TEMPERATURE,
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
                self.client.models.generate_content(
                    model=self.settings.GEMINI_MODEL_VERSION,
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
