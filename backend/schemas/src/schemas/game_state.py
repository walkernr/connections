from __future__ import annotations

import logging
import re

from aiolimiter import AsyncLimiter
from google.cloud.firestore import AsyncClient
from pydantic import Field, ValidationError, field_validator, model_validator

from schemas.connection import (
    BaseConnection,
    Difficulty,
    FalseConnections,
    TrueConnections,
)
from schemas.exceptions import (
    DatabaseError,
    DocumentNotFoundError,
    DocumentValidationError,
)
from schemas.game import GameGeneration
from schemas.id import GameStateID
from schemas.timestamp import TimeStamp

logger = logging.getLogger(__name__)
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]+")


def _safe_log_value(value: str) -> str:
    return _CONTROL_CHAR_RE.sub(" ", str(value)).strip()


class GameState(FalseConnections, TrueConnections, GameGeneration):
    won: bool = Field(False, description="Whether the game has been won")
    lost: bool = Field(False, description="Whether the game has been lost")
    mistakes: int = Field(0, ge=0, description="The number of mistakes made thus far")
    remaining_entries: list[str] = Field(
        ..., description="The remaining entries in the game"
    )
    turn_count: int = Field(0, ge=0, description="The number of turns")
    guess_history: list[list[str]] = Field(
        default_factory=list,
        description="Chronological list of valid submitted entry groups",
    )

    @model_validator(mode="after")
    def _validate_terminal_exclusivity(self) -> GameState:
        if self.won and self.lost:
            raise ValueError("GameState cannot be both won and lost simultaneously")
        return self

    @staticmethod
    async def from_db(
        client: AsyncClient, limiter: AsyncLimiter, player_id: str, game_id: str
    ) -> GameState:
        safe_game_id = _safe_log_value(game_id)
        base_message = f"game state for game {safe_game_id} from the DB"
        error_message = f"Failed to read {base_message}"
        logger.debug(f"Reading {base_message}")
        game_state_reference = (
            client.collection("players")
            .document(player_id)
            .collection("games")
            .document(game_id)
        )
        try:
            async with limiter:
                game_state_doc = await game_state_reference.get()
        except Exception as e:
            logger.error(f"{error_message}: {e!r}")
            raise DatabaseError(error_message) from e
        if not game_state_doc.exists:
            logger.debug(f"{error_message}: Game state does not exist")
            raise DocumentNotFoundError(
                f"Game state for game '{safe_game_id}' does not exist"
            )
        try:
            game_state = GameState.model_validate(game_state_doc.to_dict())
            return game_state
        except ValidationError as e:
            logger.error(f"{error_message}: {e!r}")
            raise DocumentValidationError(error_message) from e

    async def create_in_db(self, client: AsyncClient, limiter: AsyncLimiter) -> None:
        """Atomically create a new game state document; raises AlreadyExists on race."""
        game_state_reference = (
            client.collection("players")
            .document(self.player_id)
            .collection("games")
            .document(self.game_id)
        )
        async with limiter:
            await game_state_reference.create(self.model_dump(mode="json"))

    async def to_db(self, client: AsyncClient, limiter: AsyncLimiter) -> None:
        safe_game_id = _safe_log_value(self.game_id)
        base_message = f"game state for game {safe_game_id} to the DB"
        logger.debug(f"Writing {base_message}")
        try:
            game_state_reference = (
                client.collection("players")
                .document(self.player_id)
                .collection("games")
                .document(self.game_id)
            )
            async with limiter:
                await game_state_reference.set(self.model_dump(mode="json"), merge=True)
        except Exception as e:
            error_message = f"Failed to write {base_message}"
            logger.error(f"{error_message}: {e!r}")
            raise DatabaseError(error_message) from e


class ConnectionTurnSubmission(BaseConnection, GameStateID):
    entries: list[str] = Field(
        ...,
        max_length=16,
        description="The entries submitted in a turn",
    )

    @field_validator("entries")
    @classmethod
    def _validate_entry_lengths(cls, values: list[str]) -> list[str]:
        for entry in values:
            if len(entry) > 120:
                raise ValueError("Each submitted entry must be 120 characters or fewer")
        return values


class ConnectionTurn(ConnectionTurnSubmission, TimeStamp):
    turn_number: int = Field(..., ge=0, description="The turn count")
    match: bool = Field(
        False,
        description="Whether the submission was a match for a remaining true connection",
    )
    difficulty: Difficulty | None = Field(
        None, description="The difficulty of the match, if there was one"
    )
    description: str | None = Field(
        None, description="The description of the match, if there was one"
    )
    explanation: str | None = Field(
        None, description="The explanation of the match, if there was one"
    )
    one_away: bool = Field(
        False, description="Whether the submission was one away from a true connection"
    )
    repeat: bool = Field(
        False, description="Whether the submission was a repeat of a prior submission"
    )
    invalid_length: bool = Field(
        False, description="Whether the submission was of invalid length"
    )
    invalid_entry: bool = Field(
        False, description="Whether the submission contains an invalid entry"
    )
    invalid_uniqueness: bool = Field(
        False, description="Whether the submission includes duplicates"
    )

    async def to_db(self, client: AsyncClient, limiter: AsyncLimiter) -> None:
        safe_game_id = _safe_log_value(self.game_id)
        base_message = f"Turn {self.turn_number} for game {safe_game_id} to the DB"
        logger.debug(f"Writing {base_message}")
        try:
            turn_reference = (
                client.collection("players")
                .document(self.player_id)
                .collection("games")
                .document(self.game_id)
                .collection("turns")
                .document(str(self.turn_number))
            )
            async with limiter:
                await turn_reference.set(self.model_dump(mode="json"), merge=True)
        except Exception as e:
            error_message = f"Failed to write {base_message}"
            logger.error(f"{error_message}: {e!r}")
            raise DatabaseError(error_message) from e
