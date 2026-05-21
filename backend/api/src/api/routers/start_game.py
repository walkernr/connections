from fastapi import APIRouter, HTTPException, Depends
from schemas.schemas import StartRequest, Game, GameStateResponse
from player.player import Player
from api.dependencies import get_games, get_game_states

router = APIRouter()


@router.post("/game/state/start", response_model=GameStateResponse)
async def start_game(
    payload: StartRequest,
    games: dict[str, Game] = Depends(get_games),
    game_states: dict[str, GameStateResponse] = Depends(get_game_states),
):
    game = games.get(payload.game_id)
    if not game:
        raise HTTPException(status_code=404, detail="Created game not found.")
    player = Player.from_new(game)
    game_state = player.get_game_state()
    game_states[game_state.game_state_id] = game_state
    return game_state
