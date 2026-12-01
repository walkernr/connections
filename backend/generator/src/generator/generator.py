import asyncio
import json
import logging
import random
import uuid
from collections import deque
from collections.abc import AsyncIterator
from copy import deepcopy

from aiolimiter import AsyncLimiter
from google.cloud.firestore import AsyncClient as FireStoreAsyncClient
from google.genai.client import AsyncClient as GenAIAsyncClient
from google.genai.types import (
    AutomaticFunctionCallingConfig,
    Content,
    GenerateContentConfig,
    GoogleSearch,
    Part,
    ThinkingConfig,
    ThinkingLevel,
    Tool,
)
from schemas.connection import TrueConnection
from schemas.game import CreateGameEvent, CreateGameRequest, Game
from schemas.player import Player

from generator.response_schema import game_schema
from generator.system_instruction import generate_system_instruction

logger = logging.getLogger(__name__)


class GameGenerator:
    def __init__(
        self,
        async_db_client: FireStoreAsyncClient,
        async_genai_client: GenAIAsyncClient,
        async_genai_limiter: AsyncLimiter,
        async_db_limiter: AsyncLimiter,
        examples: list[Game],
        seed_vocabulary: list[str] | None = None,
        recent_categories: deque[str] | None = None,
    ):
        self.async_db_client = async_db_client
        self.async_genai_client = async_genai_client
        self.async_genai_limiter = async_genai_limiter
        self.async_db_limiter = async_db_limiter
        self.examples = examples
        self.seed_vocabulary = (
            seed_vocabulary
            if seed_vocabulary is not None
            else sorted(
                {
                    entry
                    for game in examples
                    for conn in game.true_connections
                    for entry in conn.entries
                }
            )
        )
        self.recent_categories = (
            recent_categories if recent_categories is not None else deque(maxlen=80)
        )

    def sample_seed_words(self, k: int = 5) -> list[str]:
        if not self.seed_vocabulary:
            return []
        return random.sample(self.seed_vocabulary, min(k, len(self.seed_vocabulary)))

    def check_duplicates(self, game: Game) -> bool:
        entries = [entry for conn in game.true_connections for entry in conn.entries]
        return len(set(entries)) != len(entries)

    def check_difficulties(self, game: Game) -> bool:
        difficulties = [conn.difficulty for conn in game.true_connections]
        return len(set(difficulties)) != 4

    def resolve_thinking_level(
        self, model_name: str, requested_level: str
    ) -> tuple[str, ThinkingLevel]:
        normalized = (requested_level or "LOW").upper()
        if normalized not in ("MINIMAL", "LOW", "MEDIUM", "HIGH", "XHIGH"):
            normalized = "HIGH"

        disallows_minimal = model_name.startswith("gemini-4-") or model_name in (
            "gemini-3.1-pro-preview",
            "gemini-3.8-flash",
        )
        if disallows_minimal and normalized == "MINIMAL":
            normalized = "LOW"

        allows_xhigh = model_name in ("gemini-4-hydrogen", "gemini-4-neon")
        if normalized == "XHIGH" and not allows_xhigh:
            normalized = "HIGH"

        level_map: dict[str, ThinkingLevel] = {
            "MINIMAL": ThinkingLevel.MINIMAL,
            "LOW": ThinkingLevel.LOW,
            "MEDIUM": ThinkingLevel.MEDIUM,
            "HIGH": ThinkingLevel.HIGH,
            "XHIGH": ThinkingLevel.XHIGH,
        }
        return normalized, level_map[normalized]

    def construct_generation_config(
        self,
        create_game_request: CreateGameRequest,
        seed_words: list[str] | None = None,
    ) -> GenerateContentConfig:
        current_game_schema = deepcopy(game_schema)
        current_game_schema.min_items, current_game_schema.max_items = (
            create_game_request.n_connections,
            create_game_request.n_connections,
        )
        (
            current_game_schema.items.properties["entries"].min_items,
            current_game_schema.items.properties["entries"].max_items,
        ) = create_game_request.n_entries, create_game_request.n_entries
        _, thinking_level = self.resolve_thinking_level(
            create_game_request.model_name,
            create_game_request.model_thinking_level,
        )
        temperature = min(2, max(0, create_game_request.model_generation_temperature))
        if create_game_request.use_google_search:
            tools = [Tool(google_search=GoogleSearch())]
        else:
            tools = None
        generation_config = GenerateContentConfig(
            system_instruction=generate_system_instruction(
                self.examples,
                create_game_request.use_google_search,
                seed_words=seed_words,
                recent_categories=list(self.recent_categories),
            ),
            temperature=temperature,
            response_mime_type="application/json",
            response_schema=current_game_schema,
            thinking_config=ThinkingConfig(
                include_thoughts=True, thinking_level=thinking_level
            ),
            automatic_function_calling=AutomaticFunctionCallingConfig(disable=True),
            tools=tools,
        )
        return generation_config

    def construct_input(
        self,
        create_game_request: CreateGameRequest,
        try_count: int,
        feedback: list[str] | None,
    ) -> list[Content]:
        parts = [
            Part.from_text(
                text=f"""\
Please construct a game of connections based on the provided instructions and schema.
Number of entries per connection: {create_game_request.n_entries}
Number of connections per game: {create_game_request.n_connections}\
"""
            )
        ]
        if create_game_request.theme:
            parts.append(
                Part.from_text(
                    text=f"The user has requested the following theme for the puzzle: {create_game_request.theme}"
                )
            )
        if feedback:
            parts.append(
                Part.from_text(
                    text="Please note that your prior attempt failed for the following reasons:{}\nYou must focus to avoid repeating these mistakes.\nNumber of retries remaining: {}".format(
                        "".join(f"\n* {reason}" for reason in feedback),
                        create_game_request.max_creation_retries - try_count,
                    )
                )
            )
        return [Content(role="user", parts=parts)]

    async def generate_game(
        self,
        create_game_request: CreateGameRequest,
        try_count: int,
        feedback: list[str] | None,
        seed_words: list[str] | None = None,
    ):
        async with self.async_genai_limiter:
            game = await self.async_genai_client.models.generate_content(
                model=create_game_request.model_name,
                contents=self.construct_input(create_game_request, try_count, feedback),
                config=self.construct_generation_config(
                    create_game_request, seed_words=seed_words
                ),
            )
        return game

    async def create_game(
        self, create_game_request: CreateGameRequest
    ) -> AsyncIterator[CreateGameEvent]:
        effective_thinking_level, _ = self.resolve_thinking_level(
            create_game_request.model_name,
            create_game_request.model_thinking_level,
        )
        seed_words = None if create_game_request.theme else self.sample_seed_words()
        logger.info(
            f"""\
Starting game generation with:
Player ID: {create_game_request.player_id}
Number of connections per game: {create_game_request.n_connections}
Number of entries per connection: {create_game_request.n_entries}
Number of mistakes allowed per game: {create_game_request.max_mistakes}
Model name: {create_game_request.model_name}
Model thinking level: {effective_thinking_level} (requested: {create_game_request.model_thinking_level})
Model generation temperature: {create_game_request.model_generation_temperature}
Puzzle theme: {create_game_request.theme}
Seed words: {", ".join(seed_words) if seed_words else None}
Recent categories in taboo list: {len(self.recent_categories)}
Use Google Search: {create_game_request.use_google_search}
Maximum creation retries: {create_game_request.max_creation_retries}\
"""
        )
        player = await Player.from_db(
            self.async_db_client, self.async_db_limiter, create_game_request.player_id
        )
        yield CreateGameEvent(
            type="status",
            message="Consulting the Game Master (this may take a moment)...",
        )
        feedback = None
        for try_count in range(create_game_request.max_creation_retries + 1):
            try:
                task = asyncio.create_task(
                    self.generate_game(
                        create_game_request, try_count, feedback, seed_words=seed_words
                    )
                )
                while not task.done():
                    yield CreateGameEvent(type="status", message="Thinking...")
                    await asyncio.sleep(2)
                response = await task

                if create_game_request.use_google_search:
                    grounding = (
                        response.candidates[0].grounding_metadata
                        if response.candidates
                        else None
                    )
                    queries = (
                        getattr(grounding, "web_search_queries", None)
                        if grounding
                        else None
                    )
                    if queries:
                        logger.info(
                            f"Attempt {try_count} Google Searches: {', '.join(str(q) for q in queries)}"
                        )
                    else:
                        logger.info(
                            f"Attempt {try_count}: Google Search was enabled but not utilized."
                        )

                parsed_connections = response.parsed
                if parsed_connections is None:
                    if not response.text:
                        raise ValueError("Model returned an empty response.")
                    parsed_connections = json.loads(response.text)

                game_request_data = create_game_request.model_dump()
                game_request_data["model_thinking_level"] = effective_thinking_level

                game = Game(
                    game_id=str(uuid.uuid4()),
                    creation_tries=try_count + 1,
                    true_connections=[
                        TrueConnection.model_validate(conn)
                        for conn in parsed_connections
                    ],
                    **game_request_data,
                )

                has_duplicates = self.check_duplicates(game)
                has_invalid_difficulties = self.check_difficulties(game)

                temp_feedback = []
                if has_duplicates:
                    temp_feedback.append("Duplicate entries")
                if has_invalid_difficulties:
                    temp_feedback.append("Incorrect difficulty distribution")

                if temp_feedback:
                    feedback = temp_feedback
                    if try_count < create_game_request.max_creation_retries:
                        logger.warning(
                            f"Attempt {try_count} failed validation: {', '.join(feedback)}. Retrying..."
                        )
                        yield CreateGameEvent(
                            type="retry",
                            message=f"Attempt {try_count} did not meet quality standards. Retrying...",
                        )
                        continue
                    else:
                        raise ValueError(
                            f"Failed to generate a valid game after {create_game_request.max_creation_retries} attempts due to validation failures: {', '.join(feedback)}."
                        )
                yield CreateGameEvent(type="status", message="Game generated!")
                player.games_created += 1
                await player.to_db(self.async_db_client, self.async_db_limiter)
                await game.to_db(self.async_db_client, self.async_db_limiter)
                for conn in game.true_connections:
                    if conn.description:
                        self.recent_categories.append(conn.description)
                yield CreateGameEvent(
                    type="result",
                    data=game,
                )
                break
            except Exception as e:
                if try_count == create_game_request.max_creation_retries:
                    logger.error(f"Game generation failed: {e}")
                    yield CreateGameEvent(type="error", message=str(e))
                    raise
                else:
                    logger.warning(
                        f"Attempt {try_count} failed with exception: {e!r}. Retrying..."
                    )
                    feedback = [
                        f"A logic error occurred while creating the game: {e!r}"
                    ]
                    yield CreateGameEvent(
                        type="retry",
                        message=f"Attempt {try_count} failed. Retrying...",
                    )
