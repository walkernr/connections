from __future__ import annotations

import logging

from aiolimiter import AsyncLimiter
from google.cloud.firestore import AsyncClient
from pydantic import Field

from schemas.connection import BaseConnection, FalseConnections, TrueConnections
from schemas.game import GameGeneration
from schemas.id import GameStateID
from schemas.timestamp import TimeStamp

logger = logging.getLogger(__name__)


class GameState(
    FalseConnections, TrueConnections, GameGeneration, GameStateID, TimeStamp
):
    won: bool = Field(False, description="Whether the game has been won")
    lost: bool = Field(False, description="Whether the game has been lost")
    mistakes: int = Field(0, description="The number of mistakes made thus far")
    remaining_entries: list[str] = Field(
        ..., description="The remaining entries in the game"
    )
    turn_count: int = Field(0, description="The number of turns")
    guess_history: list[list[str]] = Field(
        default_factory=list,
        description="Chronological list of valid submitted entry groups",
    )

    @staticmethod
    async def from_db(
        client: AsyncClient, limiter: AsyncLimiter, player_id: str, game_id: str
    ) -> GameState:
        base_message = f"game state for player with ID {player_id} and game with ID {game_id} from the DB"
        error_message = f"Failed to read {base_message}"
        logger.info(f"Reading {base_message}")
        game_state_reference = (
            client.collection("players")
            .document(player_id)
            .collection("games")
            .document(game_id)
        )
        async with limiter:
            game_state_doc = await game_state_reference.get()
        if game_state_doc.exists:
            try:
                game_state = GameState.model_validate(game_state_doc.to_dict())
                logger.info(f"Successfully read {base_message}")
                return game_state
            except Exception as e:
                logger.error(f"{error_message}: {e!r}")
                raise ValueError(error_message)
        else:
            logger.error(f"{error_message}: Game state does not exist")
            raise ValueError(error_message)

    async def to_db(self, client: AsyncClient, limiter: AsyncLimiter) -> None:
        base_message = f"game state for player with ID {self.player_id} and game with ID {self.game_id} to the DB"
        logger.info(f"Writing {base_message}")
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
            raise ValueError(error_message)


class ConnectionTurnSubmission(BaseConnection, GameStateID): ...


class ConnectionTurn(ConnectionTurnSubmission, TimeStamp):
    turn_number: int = Field(..., description="The turn count")
    match: bool = Field(
        False,
        description="Whether the submission was a match for a remaining true connection",
    )
    difficulty: str | None = Field(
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

    @staticmethod
    async def from_db(
        client: AsyncClient,
        limiter: AsyncLimiter,
        player_id: str,
        game_id: str,
        turn_number: int,
    ) -> ConnectionTurn:
        base_message = f"turn {turn_number} for player with ID {player_id} and game with ID {game_id} from the DB"
        error_message = f"Failed to read {base_message}"
        logger.info(f"Reading {base_message}")
        turn_reference = (
            client.collection("players")
            .document(player_id)
            .collection("games")
            .document(game_id)
            .collection("turns")
            .document(str(turn_number))
        )
        async with limiter:
            turn_doc = await turn_reference.get()
        if turn_doc.exists:
            try:
                turn = ConnectionTurn.model_validate(turn_doc.to_dict())
                logger.info(f"Successfully read {base_message}")
                return turn
            except Exception as e:
                logger.error(f"{error_message}: {e!r}")
                raise ValueError(error_message)
        else:
            logger.error(f"{error_message}: Turn does not exist")
            raise ValueError(error_message)

    async def to_db(self, client: AsyncClient, limiter: AsyncLimiter) -> None:
        base_message = f"Turn {self.turn_number} for player with ID {self.player_id} and game with ID {self.game_id} to the DB"
        logger.info(f"Writing {base_message}")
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
            raise ValueError(error_message)
