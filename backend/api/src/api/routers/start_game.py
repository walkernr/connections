from fastapi import APIRouter, HTTPException
from schemas.schemas import StartRequest, GameStateResponse
from player.player import Player
from ..state import GAMES, GAME_STATES

router = APIRouter()


@router.post("/game/state/start", response_model=GameStateResponse)
async def start_game(payload: StartRequest):
    game = GAMES.get(payload.game_id)
    if not game:
        raise HTTPException(status_code=404, detail="Created game not found.")
    player = Player.from_new(game)
    game_state = player.get_game_state()
    GAME_STATES[game_state.game_state_id] = game_state
    return game_state
