from __future__ import annotations

import logging

from google.cloud.firestore import Client
from pydantic import BaseModel, Field
from settings.settings import get_settings

from schemas.connection import TrueConnections
from schemas.model import ModelSettings
from schemas.player import PlayerID
from schemas.timestamp import TimeStamp

settings = get_settings()
logger = logging.getLogger(__name__)


class GameID(BaseModel):
    game_id: str = Field(..., description="The ID of the game")


class GameSettings(BaseModel):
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


class Game(TrueConnections, GameSettings, GameID, PlayerID, TimeStamp):
    creation_tries: int = Field(..., description="The number of creation tries")

    @staticmethod
    def from_db(client: Client, game_id: str) -> Game:
        base_message = f"game with ID {game_id} from the DB"
        error_message = f"Failed to read {base_message}"
        logger.info(f"Reading {base_message}")
        game_reference = client.collection("games").document(game_id)
        game_doc = game_reference.get()
        if game_doc.exists:
            try:
                game = Game.model_validate(game_doc.to_dict())
                logger.info(f"Successfully read {base_message}")
                return game
            except Exception as e:
                logger.error(f"{error_message}: {repr(e)}")
                raise ValueError(error_message)
        else:
            logger.error(f"{error_message}: Game does not exist")
            raise ValueError(error_message)

    @staticmethod
    def from_nyt(example: dict) -> Game | None:
        if any([connection["level"] == -1 for connection in example["answers"]]):
            return None
        return Game(
            player_id="nyt-archive",
            game_id=example["date"],
            true_connections=TrueConnections.from_nyt(
                example["answers"]
            ).true_connections,
            creation_tries=1,
        )

    def to_db(self, client: Client) -> None:
        base_message = f"game with ID {self.game_id} to the DB"
        logger.info(f"Writing {base_message}")
        try:
            game_reference = client.collection("games").document(self.game_id)
            game_reference.set(self.model_dump(mode="json"), merge=True)
        except Exception as e:
            error_message = f"Failed to write {base_message}"
            logger.error(f"{error_message}: {repr(e)}")
            raise ValueError(error_message)


class CreateGameRequest(GameSettings, ModelSettings, PlayerID): ...


class CreateGameEvent(BaseModel):
    type: str = Field(..., description="The type of the event")
    message: str | None = Field(None, description="The event message")
    data: Game | None = Field(None, description="The event data")
