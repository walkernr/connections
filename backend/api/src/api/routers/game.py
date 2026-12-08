import logging

from aiolimiter import AsyncLimiter
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from generator.generator import GameGenerator
from google.cloud.firestore import AsyncClient
from schemas.browse import BrowsableGame, BrowsableGames
from schemas.game import CreateGameRequest, Game
from schemas.game_state import GameState
from schemas.id import GameID

from api.dependencies import (
    get_async_firestore_client,
    get_async_firestore_limiter,
    get_current_player_id,
    get_game_generator,
    verify_csrf,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/game", tags=["Game"])


@router.post("/create")
async def create_game(
    payload: CreateGameRequest,
    player_id: str = Depends(get_current_player_id),
    _: None = Depends(verify_csrf),
    game_generator: GameGenerator = Depends(get_game_generator),
) -> StreamingResponse:
    authenticated_payload = payload.model_copy(update={"player_id": player_id})

    async def event_generator():
        async for event in game_generator.create_game(authenticated_payload):
            yield f"{event.model_dump_json()}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/fetch", response_model=Game)
async def fetch_game(
    payload: GameID,
    _player_id: str = Depends(get_current_player_id),
    _csrf: None = Depends(verify_csrf),
    async_db_client: AsyncClient = Depends(get_async_firestore_client),
    async_db_limiter: AsyncLimiter = Depends(get_async_firestore_limiter),
):
    return await Game.from_db(async_db_client, async_db_limiter, payload.game_id)


@router.get("/browse", response_model=BrowsableGames)
async def browse_games(
    player_id: str = Depends(get_current_player_id),
    async_db_client: AsyncClient = Depends(get_async_firestore_client),
    async_db_limiter: AsyncLimiter = Depends(get_async_firestore_limiter),
):

    all_games = []
    async with async_db_limiter:
        async for g in async_db_client.collection("games").stream():
            g_dict = g.to_dict()
            if g_dict:
                all_games.append(g_dict)

    game_states = {}
    async with async_db_limiter:
        async for gs in (
            async_db_client.collection("players")
            .document(player_id)
            .collection("games")
            .stream()
        ):
            gs_dict = gs.to_dict()
            if gs_dict and "game_id" in gs_dict:
                game_states[gs_dict["game_id"]] = gs_dict

    browsable_games = []
    for g_dict in all_games:
        game_id = g_dict.get("game_id")
        if not game_id:
            continue
        gs_dict = game_states.get(game_id)
        try:
            game_obj = Game.model_validate(g_dict)
            gs_obj = GameState.model_validate(gs_dict) if gs_dict else None
            game = BrowsableGame.from_game_state(game_obj, gs_obj)
            browsable_games.append(game)
        except Exception as e:
            logger.error(f"Failed to validate game or game state for ID {game_id}: {e}")
            continue

    browsable_games.sort(key=lambda x: x.timestamp or "", reverse=True)
    return BrowsableGames(games=browsable_games)
