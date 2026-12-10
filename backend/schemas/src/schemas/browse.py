from __future__ import annotations

from pydantic import BaseModel, Field

from schemas.game import Game, GameGeneration
from schemas.game_state import GameState


def mask_creator_id(player_id: str) -> str:
    """Return a non-PII display handle (strip email domain) for cross-user responses."""
    cleaned = (player_id or "").strip()
    if "@" in cleaned:
        local = cleaned.split("@", 1)[0].strip()
        return local or "player"
    return cleaned or "player"


class GameProgress(BaseModel):
    started: bool = Field(False, description="True if the game has started")
    completed: bool = Field(False, description="True if the game has completed")
    won: bool = Field(False, description="True if the game was won")
    lost: bool = Field(False, description="True if the game was lost")
    mistakes: int = Field(0, ge=0, description="Number of mistakes made in the game")
    connections_found: int = Field(
        0, ge=0, description="Number of connections found in the game"
    )
    turns: int = Field(0, ge=0, description="Number of turns taken in the game")

    @staticmethod
    def from_game_state(game_state: GameState | None) -> GameProgress:
        return GameProgress(
            started=bool(game_state),
            completed=(game_state.won or game_state.lost) if game_state else False,
            won=game_state.won if game_state else False,
            lost=game_state.lost if game_state else False,
            mistakes=game_state.mistakes if game_state else 0,
            connections_found=len(game_state.true_connections) if game_state else 0,
            turns=game_state.turn_count if game_state else 0,
        )


class BrowsableGame(GameGeneration):
    progress: GameProgress = Field(..., description="The progress of the game")

    @staticmethod
    def from_game_state(
        game: Game,
        game_state: GameState | None,
    ) -> BrowsableGame:
        return BrowsableGame(
            timestamp=game.timestamp,
            player_id=mask_creator_id(game.player_id),
            game_id=game.game_id,
            model_name=game.model_name,
            model_thinking_level=game.model_thinking_level,
            model_generation_temperature=game.model_generation_temperature,
            max_creation_retries=game.max_creation_retries,
            n_connections=game.n_connections,
            n_entries=game.n_entries,
            max_mistakes=game.max_mistakes,
            creation_tries=game.creation_tries,
            theme=game.theme,
            use_google_search=game.use_google_search,
            progress=GameProgress.from_game_state(game_state),
        )


class BrowsableGames(BaseModel):
    games: list[BrowsableGame] = Field(..., description="The list of games")
    next_cursor: str | None = Field(
        None, description="Cursor timestamp to fetch the next page of games"
    )
    has_more: bool = Field(
        False, description="True if more games exist beyond this page"
    )
