from fastapi import APIRouter, Depends, Request
from google.cloud.firestore import Client
from schemas.player import Player

from api.dependencies import get_firestore_client

router = APIRouter(prefix="/player", tags=["Player"])


@router.get("/current", response_model=Player)
async def get_current_player(
    request: Request, db_client: Client = Depends(get_firestore_client)
):
    iap_email = request.headers.get("x-goog-authenticated-user-email")
    if iap_email:
        player_id = iap_email.split(":")[-1]
    else:
        player_id = "local-player"

    try:
        player = Player.from_db(db_client, player_id)
    except ValueError:
        player = Player(player_id=player_id)
        player.to_db(db_client)
    return player
