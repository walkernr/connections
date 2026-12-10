from __future__ import annotations

from aiolimiter import AsyncLimiter
from fastapi import APIRouter, Depends
from google.api_core.exceptions import AlreadyExists
from google.cloud.firestore import AsyncClient
from schemas.exceptions import DocumentNotFoundError
from schemas.player import Player

from api.dependencies import (
    get_async_firestore_client,
    get_async_firestore_limiter,
    get_current_player_id,
)

router = APIRouter(prefix="/player", tags=["Player"])


@router.get("/current", response_model=Player)
async def get_current_player(
    player_id: str = Depends(get_current_player_id),
    async_db_client: AsyncClient = Depends(get_async_firestore_client),
    async_db_limiter: AsyncLimiter = Depends(get_async_firestore_limiter),
):
    try:
        return await Player.from_db(async_db_client, async_db_limiter, player_id)
    except DocumentNotFoundError:
        player = Player(player_id=player_id)
        try:
            await player.create_in_db(async_db_client, async_db_limiter)
            return player
        except AlreadyExists:
            return await Player.from_db(async_db_client, async_db_limiter, player_id)
