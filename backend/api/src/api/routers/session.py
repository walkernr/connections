from __future__ import annotations

from fastapi import APIRouter, Depends
from schemas.game_state import ConnectionTurnSubmission, GameState, GameStateID
from session.session import Session

from api.dependencies import get_current_player_id, get_session, verify_csrf

router = APIRouter(
    prefix="/session",
    tags=["Session"],
    dependencies=[Depends(verify_csrf)],
)


@router.post("/get", response_model=GameState)
async def start(
    payload: GameStateID,
    player_id: str = Depends(get_current_player_id),
    _: None = Depends(verify_csrf),
    session: Session = Depends(get_session),
):
    authenticated_payload = payload.model_copy(update={"player_id": player_id})
    return await session.load_or_start_game(authenticated_payload)


@router.post("/submit", response_model=GameState)
async def submit_turn(
    payload: ConnectionTurnSubmission,
    player_id: str = Depends(get_current_player_id),
    _: None = Depends(verify_csrf),
    session: Session = Depends(get_session),
):
    authenticated_payload = payload.model_copy(update={"player_id": player_id})
    return await session.submit_turn(authenticated_payload)
