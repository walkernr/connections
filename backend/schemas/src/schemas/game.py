from __future__ import annotations

import logging
import re
from typing import Any, Literal

from aiolimiter import AsyncLimiter
from google.cloud.firestore import AsyncClient
from pydantic import BaseModel, Field, ValidationError, field_validator
from settings.settings import get_settings

from schemas.connection import TrueConnection, TrueConnections
from schemas.exceptions import (
    DatabaseError,
    DocumentNotFoundError,
    DocumentValidationError,
)
from schemas.id import GameStateID, PlayerID
from schemas.model import ModelSettings
from schemas.timestamp import TimeStamp

logger = logging.getLogger(__name__)

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]+")
_WHITESPACE_RE = re.compile(r"\s+")

ThinkingLevel = Literal["MINIMAL", "LOW", "MEDIUM", "HIGH", "XHIGH"]


def _safe_log_value(value: str) -> str:
    return _CONTROL_CHAR_RE.sub(" ", str(value)).strip()


def sanitize_theme(theme: str | None, max_length: int = 150) -> str | None:
    if theme is None:
        return None
    cleaned = _WHITESPACE_RE.sub(" ", _CONTROL_CHAR_RE.sub(" ", theme)).strip()
    if not cleaned:
        return None
    return cleaned[:max_length]


def _validate_example_connections(connections: list[TrueConnection]) -> bool:
    if not connections:
        return False
    expected_len = len(connections[0].entries)
    if expected_len < 2:
        return False
    seen_entries: set[str] = set()
    for conn in connections:
        if not conn.description.strip():
            return False
        if len(conn.entries) != expected_len:
            return False
        for entry in conn.entries:
            normalized = entry.strip().upper()
            if not normalized or normalized in seen_entries:
                return False
            seen_entries.add(normalized)
    return True


class GameSettings(ModelSettings):
    max_creation_retries: int = Field(
        default_factory=lambda: get_settings().MAX_CREATION_RETRIES,
        description="The maximum number of creation retries",
    )
    n_connections: int = Field(
        default_factory=lambda: get_settings().N_CONNECTIONS,
        description="The number of connections in a game",
    )
    n_entries: int = Field(
        default_factory=lambda: get_settings().N_ENTRIES,
        description="The number of entries in a connection",
    )
    max_mistakes: int = Field(
        default_factory=lambda: get_settings().MAX_MISTAKES,
        description="The maximum number of mistakes allowed in a game",
    )
    theme: str | None = Field(None, description="The optional theme for the puzzle")
    use_google_search: bool = Field(
        False, description="Whether to use Google Search to aid in puzzle creation"
    )


class GameGeneration(GameSettings, GameStateID, TimeStamp):
    creation_tries: int = Field(
        1, ge=1, description="The number of creation tries"
    )


class CreatedGameSummary(GameGeneration):
    """Public metadata returned after puzzle generation without revealing answers."""


class Game(TrueConnections, GameGeneration):
    @staticmethod
    async def from_db(client: AsyncClient, limiter: AsyncLimiter, game_id: str) -> Game:
        safe_id = _safe_log_value(game_id)
        base_message = f"game with ID {safe_id} from the DB"
        error_message = f"Failed to read {base_message}"
        logger.info(f"Reading {base_message}")
        game_reference = client.collection("games").document(game_id)
        try:
            async with limiter:
                game_doc = await game_reference.get()
        except Exception as e:
            logger.error(f"{error_message}: {e!r}")
            raise DatabaseError(error_message) from e
        if not game_doc.exists:
            logger.info(f"{error_message}: Game does not exist")
            raise DocumentNotFoundError(f"Game '{safe_id}' does not exist")
        try:
            game = Game.model_validate(game_doc.to_dict())
            logger.info(f"Successfully read {base_message}")
            return game
        except ValidationError as e:
            logger.error(f"{error_message}: {e!r}")
            raise DocumentValidationError(error_message) from e

    @staticmethod
    def from_nyt(example: dict[str, Any]) -> Game | None:
        if not isinstance(example, dict):
            return None
        answers = example.get("answers")
        if not isinstance(answers, list) or not answers:
            return None
        try:
            parsed = TrueConnections.from_nyt(answers)
        except (KeyError, TypeError, ValueError, ValidationError):
            return None
        if not _validate_example_connections(parsed.true_connections):
            return None
        return Game(
            player_id="nyt-archive",
            game_id=str(example.get("date") or example.get("id") or "nyt-example"),
            true_connections=parsed.true_connections,
            creation_tries=1,
        )

    @staticmethod
    def from_example(example: dict[str, Any], index: int = 0) -> Game | None:
        """Auto-detect and load an example from native schema or Eyefyre NYT format."""
        if not isinstance(example, dict):
            return None
        if "true_connections" in example:
            try:
                parsed = TrueConnections.model_validate(example)
            except ValidationError:
                return None
            cleaned_connections = [
                TrueConnection(
                    difficulty=conn.difficulty,
                    description=conn.description.strip(),
                    explanation=conn.explanation,
                    entries=[e.strip() for e in conn.entries],
                )
                for conn in parsed.true_connections
            ]
            if not _validate_example_connections(cleaned_connections):
                return None
            return Game(
                player_id=example.get("player_id") or "example-archive",
                game_id=str(
                    example.get("game_id")
                    or example.get("id")
                    or f"example-{index + 1}"
                ),
                true_connections=cleaned_connections,
                creation_tries=1,
            )
        if "answers" in example:
            return Game.from_nyt(example)
        raise ValueError(
            "Unsupported example format: expected 'true_connections' (native) or 'answers' (NYT archive)."
        )

    async def to_db(self, client: AsyncClient, limiter: AsyncLimiter) -> None:
        safe_id = _safe_log_value(self.game_id)
        base_message = f"game with ID {safe_id} to the DB"
        logger.info(f"Writing {base_message}")
        try:
            game_reference = client.collection("games").document(self.game_id)
            async with limiter:
                await game_reference.set(self.model_dump(mode="json"), merge=True)
        except Exception as e:
            error_message = f"Failed to write {base_message}"
            logger.error(f"{error_message}: {e!r}")
            raise DatabaseError(error_message) from e


class CreateGameRequest(GameSettings, PlayerID):
    model_name: str = Field(
        default_factory=lambda: get_settings().MODEL_NAME,
        description="The Vertex AI model name from the server allowlist",
    )
    model_thinking_level: ThinkingLevel = Field(
        default_factory=lambda: get_settings().MODEL_THINKING_LEVEL.strip().upper(),  # type: ignore[return-value]
        description="The thinking level of the model",
    )
    model_generation_temperature: float = Field(
        default_factory=lambda: get_settings().MODEL_GENERATION_TEMPERATURE,
        ge=0.0,
        le=2.0,
        allow_inf_nan=False,
        description="The temperature for model content generation",
    )
    max_creation_retries: int = Field(
        default_factory=lambda: get_settings().MAX_CREATION_RETRIES,
        ge=0,
        le=5,
        description="The maximum number of creation retries (capped server-side)",
    )
    n_connections: int = Field(
        default_factory=lambda: get_settings().N_CONNECTIONS,
        ge=2,
        le=4,
        description="The number of connections in a game",
    )
    n_entries: int = Field(
        default_factory=lambda: get_settings().N_ENTRIES,
        ge=2,
        le=6,
        description="The number of entries in a connection",
    )
    max_mistakes: int = Field(
        default_factory=lambda: get_settings().MAX_MISTAKES,
        ge=1,
        le=10,
        description="The maximum number of mistakes allowed in a game",
    )
    theme: str | None = Field(
        None,
        max_length=150,
        description="Optional short theme for the puzzle",
    )

    @field_validator("model_name")
    @classmethod
    def _validate_model_name(cls, value: str) -> str:
        cleaned = value.strip()
        allowed = get_settings().ALLOWED_MODELS
        if cleaned not in allowed:
            raise ValueError(
                f"Unsupported model '{cleaned}'. Allowed models: {', '.join(allowed)}"
            )
        return cleaned

    @field_validator("model_thinking_level", mode="before")
    @classmethod
    def _normalize_thinking_level(cls, value: Any) -> Any:
        if value is None or (isinstance(value, str) and not value.strip()):
            return get_settings().MODEL_THINKING_LEVEL.strip().upper()
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("theme", mode="before")
    @classmethod
    def _clean_theme(cls, value: Any) -> Any:
        if value is None:
            return None
        if not isinstance(value, str):
            raise TypeError("theme must be a string")
        cleaned = _WHITESPACE_RE.sub(" ", _CONTROL_CHAR_RE.sub(" ", value)).strip()
        return cleaned or None


class CreateGameEvent(BaseModel):
    type: Literal["status", "retry", "result", "error"] = Field(
        ..., description="The type of the event"
    )
    message: str | None = Field(None, description="The event message")
    data: CreatedGameSummary | None = Field(None, description="The event data")
