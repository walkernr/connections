from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from generator.generator import GameGenerator
from google.cloud.firestore import Client
from schemas.game import CreateGameRequest, Game, GameID

from api.dependencies import get_firestore_client, get_game_generator

router = APIRouter(prefix="/game", tags=["Game"])


@router.post("/create")
async def create_game(
    payload: CreateGameRequest,
    game_generator: GameGenerator = Depends(get_game_generator),
) -> StreamingResponse:
    async def event_generator():
        async for event in game_generator.create_game(payload):
            yield f"{event.model_dump_json()}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/fetch", response_model=Game)
async def fetch_game(
    payload: GameID, db_client: Client = Depends(get_firestore_client)
):
    return Game.from_db(db_client, payload.game_id)
