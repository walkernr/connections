from fastapi import APIRouter, HTTPException
from schemas.schemas import CheckRequest, GameStateResponse
from player.player import Player
from ..state import GAMES, GAME_STATES

router = APIRouter()


@router.post("/game/state/check", response_model=GameStateResponse)
async def check_game(payload: CheckRequest):
    game_state = GAME_STATES.get(payload.game_state_id)
    if not game_state:
        raise HTTPException(status_code=404, detail="Active game not found.")
    game = GAMES.get(game_state.game_id)
    if not game:
        raise HTTPException(status_code=404, detail="Created game not found.")
    player = Player.from_existing(game, game_state)
    return player.get_game_state()
