from fastapi import APIRouter, Depends
from schemas.game_state import ConnectionTurnSubmission, GameState, GameStateID
from session.session import Session

from api.dependencies import get_session

router = APIRouter(prefix="/session", tags=["Session"])


@router.post("/get", response_model=GameState)
async def start(payload: GameStateID, session: Session = Depends(get_session)):
    return await session.load_or_start_game(payload)


@router.post("/submit", response_model=GameState)
async def submit_turn(
    payload: ConnectionTurnSubmission,
    session: Session = Depends(get_session),
):
    return await session.submit_turn(payload)
