from __future__ import annotations

import logging

from aiolimiter import AsyncLimiter
from google.cloud.firestore import AsyncClient
from pydantic import BaseModel, Field
from settings.settings import get_settings

from schemas.connection import TrueConnections
from schemas.id import GameStateID, PlayerID
from schemas.model import ModelSettings
from schemas.timestamp import TimeStamp

settings = get_settings()
logger = logging.getLogger(__name__)


class GameSettings(ModelSettings):
    max_creation_retries: int = Field(
        settings.MAX_CREATION_RETRIES,
        description="The maximum number of creation retries",
    )
    n_connections: int = Field(
        settings.N_CONNECTIONS, description="The number of connections in a game"
    )
    n_entries: int = Field(
        settings.N_ENTRIES, description="The number of entries in a connection"
    )
    max_mistakes: int = Field(
        settings.MAX_MISTAKES,
        description="The maximum number of mistakes allowed in a game",
    )
    theme: str | None = Field(None, description="The optional theme for the puzzle")
    use_google_search: bool = Field(
        False, description="Whether to use Google Search to aid in puzzle creation"
    )


class GameGeneration(GameSettings, GameStateID, TimeStamp):
    creation_tries: int = Field(..., description="The number of creation tries")


class Game(TrueConnections, GameGeneration):
    @staticmethod
    async def from_db(client: AsyncClient, limiter: AsyncLimiter, game_id: str) -> Game:
        base_message = f"game with ID {game_id} from the DB"
        error_message = f"Failed to read {base_message}"
        logger.info(f"Reading {base_message}")
        game_reference = client.collection("games").document(game_id)
        async with limiter:
            game_doc = await game_reference.get()
        if game_doc.exists:
            try:
                game = Game.model_validate(game_doc.to_dict())
                logger.info(f"Successfully read {base_message}")
                return game
            except Exception as e:
                logger.error(f"{error_message}: {e!r}")
                raise ValueError(error_message)
        else:
            logger.error(f"{error_message}: Game does not exist")
            raise ValueError(error_message)

    @staticmethod
    def from_nyt(example: dict) -> Game | None:
        if any(connection["level"] == -1 for connection in example["answers"]):
            return None
        return Game(
            player_id="nyt-archive",
            game_id=str(example.get("date") or example.get("id") or "nyt-example"),
            true_connections=TrueConnections.from_nyt(
                example["answers"]
            ).true_connections,
            creation_tries=1,
        )

    @staticmethod
    def from_example(example: dict, index: int = 0) -> Game | None:
        """Auto-detect and load an example from native schema or Eyefyre NYT format."""
        if "true_connections" in example:
            parsed = TrueConnections.model_validate(example)
            if not parsed.true_connections:
                return None
            return Game(
                player_id=example.get("player_id") or "example-archive",
                game_id=str(
                    example.get("game_id")
                    or example.get("id")
                    or f"example-{index + 1}"
                ),
                true_connections=parsed.true_connections,
                creation_tries=1,
            )
        if "answers" in example:
            return Game.from_nyt(example)
        raise ValueError(
            "Unsupported example format: expected 'true_connections' (native) or 'answers' (NYT archive)."
        )

    async def to_db(self, client: AsyncClient, limiter: AsyncLimiter) -> None:
        base_message = f"game with ID {self.game_id} to the DB"
        logger.info(f"Writing {base_message}")
        try:
            game_reference = client.collection("games").document(self.game_id)
            async with limiter:
                await game_reference.set(self.model_dump(mode="json"), merge=True)
        except Exception as e:
            error_message = f"Failed to write {base_message}"
            logger.error(f"{error_message}: {e!r}")
            raise ValueError(error_message)


class CreateGameRequest(GameSettings, PlayerID): ...


class CreateGameEvent(BaseModel):
    type: str = Field(..., description="The type of the event")
    message: str | None = Field(None, description="The event message")
    data: Game | None = Field(None, description="The event data")
