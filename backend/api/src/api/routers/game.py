from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from generator.generator import GameGenerator
from google.cloud.firestore import Client
import logging
from schemas.browse import BrowsableGame, BrowsableGames
from schemas.game import CreateGameRequest, Game
from schemas.game_state import GameState
from schemas.id import GameID

from api.dependencies import get_firestore_client, get_game_generator

logger = logging.getLogger(__name__)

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


@router.get("/browse", response_model=BrowsableGames)
async def browse_games(
    request: Request, db_client: Client = Depends(get_firestore_client)
):
    iap_email = request.headers.get("x-goog-authenticated-user-email")
    if iap_email:
        player_id = iap_email.split(":")[-1]
    else:
        player_id = "local-player"

    games_ref = db_client.collection("games").stream()
    all_games = []
    for g in games_ref:
        g_dict = g.to_dict()
        if g_dict:
            all_games.append(g_dict)

    game_states_ref = (
        db_client.collection("players").document(player_id).collection("games").stream()
    )
    game_states = {}
    for gs in game_states_ref:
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
