from fastapi import APIRouter, HTTPException, Depends
from schemas.schemas import CheckRequest, Game, GameStateResponse
from player.player import Player
from api.dependencies import get_games, get_game_states

router = APIRouter()


@router.post("/game/state/check", response_model=GameStateResponse)
async def check_game(
    payload: CheckRequest,
    games: dict[str, Game] = Depends(get_games),
    game_states: dict[str, GameStateResponse] = Depends(get_game_states),
):
    game_state = game_states.get(payload.game_state_id)
    if not game_state:
        raise HTTPException(status_code=404, detail="Active game not found.")
    game = games.get(game_state.game_id)
    if not game:
        raise HTTPException(status_code=404, detail="Created game not found.")
    player = Player.from_existing(game, game_state)
    return player.get_game_state()
