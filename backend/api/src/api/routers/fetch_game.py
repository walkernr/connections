from fastapi import APIRouter, HTTPException, Depends
from schemas.schemas import GameRequest, Game
from api.dependencies import get_games


router = APIRouter()


@router.post("/game/fetch", response_model=Game)
async def create_new_game(
    payload: GameRequest, games: dict[str, Game] = Depends(get_games)
):
    game = games.get(payload.game_id)
    if not game:
        raise HTTPException(status_code=404, detail="Created game not found.")
    return game
