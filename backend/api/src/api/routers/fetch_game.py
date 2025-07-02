from fastapi import APIRouter, HTTPException
from schemas.schemas import GameRequest, Game
from ..state import GAMES


router = APIRouter()


@router.post("/game/fetch", response_model=Game)
async def create_new_game(payload: GameRequest):
    game = GAMES.get(payload.game_id)
    if not game:
        raise HTTPException(status_code=404, detail="Created game not found.")
    return game
