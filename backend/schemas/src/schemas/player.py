from __future__ import annotations

import logging

from aiolimiter import AsyncLimiter
from google.cloud.firestore import AsyncClient
from pydantic import BaseModel, Field, ValidationError

from schemas.exceptions import (
    DatabaseError,
    DocumentNotFoundError,
    DocumentValidationError,
)
from schemas.id import PlayerID
from schemas.timestamp import TimeStamp

logger = logging.getLogger(__name__)


class PlayerStats(BaseModel):
    games_created: int = Field(0, ge=0, description="The number of games created")
    games_played: int = Field(0, ge=0, description="The number of games played")
    games_won: int = Field(0, ge=0, description="The number of games won")
    games_lost: int = Field(0, ge=0, description="The number of games lost")
    tricky_first: int = Field(
        0,
        ge=0,
        description="The number of times the tricky connection was discovered first",
    )
    subtle_first: int = Field(
        0,
        ge=0,
        description="The number of times the subtle connection was discovered first",
    )
    challenging_first: int = Field(
        0,
        ge=0,
        description="The number of times the challenging connection was discovered first",
    )
    straightforward_first: int = Field(
        0,
        ge=0,
        description="The number of times the straightforward connection was discovered first",
    )
    zero_mistakes: int = Field(
        0, ge=0, description="The number of times the game was won in zero mistakes"
    )
    one_mistake: int = Field(
        0, ge=0, description="The number of times the game was won in one mistake"
    )
    two_mistakes: int = Field(
        0, ge=0, description="The number of times the game was won in two mistakes"
    )
    three_mistakes: int = Field(
        0, ge=0, description="The number of times the game was won in three mistakes"
    )
    four_mistakes: int = Field(
        0, ge=0, description="The number of times the game was lost in four mistakes"
    )
    submissions: int = Field(0, ge=0, description="The number of submissions")
    correct_submissions: int = Field(
        0, ge=0, description="The number of correct submissions"
    )
    repeat_submissions: int = Field(
        0, ge=0, description="The number of repeat submissions"
    )
    one_away_submissions: int = Field(
        0, ge=0, description="The number of one away submissions"
    )
    invalid_submissions: int = Field(
        0, ge=0, description="The number of invalid submissions"
    )
    incorrect_submissions: int = Field(
        0, ge=0, description="The number of incorrect submissions"
    )


class Player(PlayerStats, PlayerID, TimeStamp):
    @staticmethod
    async def from_db(
        client: AsyncClient, limiter: AsyncLimiter, player_id: str
    ) -> Player:
        base_message = "player record from the DB"
        error_message = f"Failed to read {base_message}"
        logger.debug(f"Reading {base_message}")
        player_reference = client.collection("players").document(player_id)
        try:
            async with limiter:
                player_doc = await player_reference.get()
        except Exception as e:
            logger.error(f"{error_message}: {e!r}")
            raise DatabaseError(error_message) from e
        if not player_doc.exists:
            logger.debug(f"{error_message}: Player does not exist")
            raise DocumentNotFoundError("Player record does not exist")
        try:
            player = Player.model_validate(player_doc.to_dict())
            return player
        except ValidationError as e:
            logger.error(f"{error_message}: {e!r}")
            raise DocumentValidationError(error_message) from e

    async def create_in_db(self, client: AsyncClient, limiter: AsyncLimiter) -> None:
        """Atomically create a new player document; raises AlreadyExists on race."""
        player_reference = client.collection("players").document(self.player_id)
        async with limiter:
            await player_reference.create(self.model_dump(mode="json"))

    async def to_db(self, client: AsyncClient, limiter: AsyncLimiter) -> None:
        base_message = "player record to the DB"
        logger.debug(f"Writing {base_message}")
        try:
            player_reference = client.collection("players").document(self.player_id)
            async with limiter:
                await player_reference.set(self.model_dump(mode="json"), merge=True)
        except Exception as e:
            error_message = f"Failed to write {base_message}"
            logger.error(f"{error_message}: {e!r}")
            raise DatabaseError(error_message) from e
