from pydantic import BaseModel, Field


class PlayerID(BaseModel):
    player_id: str = Field(..., description="The ID of the player")


class GameID(BaseModel):
    game_id: str = Field(..., description="The ID of the game")


class GameStateID(GameID, PlayerID): ...
