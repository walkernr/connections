from fastapi import APIRouter, HTTPException
from schemas.schemas import SubmissionRequest, SubmissionResponse
from player.player import Player
from ..state import GAMES, GAME_STATES

router = APIRouter()


@router.post("/game/state/submit", response_model=SubmissionResponse)
async def submit_connection(payload: SubmissionRequest):
    game_state = GAME_STATES.get(payload.game_state_id)
    if not game_state:
        raise HTTPException(status_code=404, detail="Active game not found.")
    game = GAMES.get(game_state.game_id)
    if not game:
        raise HTTPException(status_code=404, detail="Created game not found.")
    if len(payload.connection) != game.n_entries:
        raise HTTPException(
            status_code=400,
            detail=f"Submission must contain exactly {game.n_entries} entries.",
        )
    if any([e not in game_state.remaining_entries for e in payload.connection]):
        raise HTTPException(
            status_code=400, detail="Submission contains invalid entries."
        )
    player = Player.from_existing(game, game_state)
    submission_response = player.submit(payload)
    GAME_STATES[game_state.game_state_id] = submission_response.game_state
    return submission_response
