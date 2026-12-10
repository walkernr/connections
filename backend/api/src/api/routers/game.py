from __future__ import annotations

import logging
import re
from datetime import datetime

from aiolimiter import AsyncLimiter
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from generator.generator import GameGenerator
from google.cloud.firestore import AsyncClient
from google.cloud.firestore import Query as FirestoreQuery
from schemas.browse import BrowsableGame, BrowsableGames, mask_creator_id
from schemas.exceptions import DocumentNotFoundError
from schemas.game import CreateGameRequest, Game
from schemas.game_state import GameState
from schemas.id import GameID
from settings import get_settings

from api.dependencies import (
    get_active_generation_guard,
    get_async_firestore_client,
    get_async_firestore_limiter,
    get_current_player_id,
    get_game_create_rate_limiter,
    get_game_generator,
    verify_csrf,
)
from api.rate_limit import ConcurrentUserGuard, SlidingWindowRateLimiter

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/game",
    tags=["Game"],
    dependencies=[Depends(verify_csrf)],
)

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]+")


def _safe_log(value: str) -> str:
    return _CONTROL_CHAR_RE.sub(" ", str(value)).strip()


def _validate_cursor(cursor: str | None) -> str | None:
    if cursor is None:
        return None
    cleaned = cursor.strip()
    if not cleaned:
        return None
    if len(cleaned) > 64 or _CONTROL_CHAR_RE.search(cleaned):
        raise HTTPException(status_code=400, detail="Invalid pagination cursor.")
    try:
        datetime.fromisoformat(cleaned)
    except ValueError as e:
        raise HTTPException(
            status_code=400, detail="Invalid pagination cursor."
        ) from e
    return cleaned


@router.post("/create")
async def create_game(
    payload: CreateGameRequest,
    player_id: str = Depends(get_current_player_id),
    _: None = Depends(verify_csrf),
    game_generator: GameGenerator = Depends(get_game_generator),
    rate_limiter: SlidingWindowRateLimiter = Depends(get_game_create_rate_limiter),
    concurrency_guard: ConcurrentUserGuard = Depends(get_active_generation_guard),
) -> StreamingResponse:
    settings = get_settings()
    allowed, retry_after = rate_limiter.check(player_id)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="You have reached the hourly puzzle generation limit. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    acquired = await concurrency_guard.try_acquire(player_id)
    if not acquired:
        raise HTTPException(
            status_code=429,
            detail="A puzzle is already being generated for your account. Please wait for it to finish.",
        )

    authenticated_payload = payload.model_copy(
        update={
            "player_id": player_id,
            "max_creation_retries": min(
                payload.max_creation_retries, settings.MAX_CREATION_RETRIES
            ),
        }
    )

    async def event_generator():
        try:
            async for event in game_generator.create_game(authenticated_payload):
                yield f"{event.model_dump_json()}\n\n"
        finally:
            await concurrency_guard.release(player_id)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/fetch", response_model=Game)
async def fetch_game(
    payload: GameID,
    player_id: str = Depends(get_current_player_id),
    _csrf: None = Depends(verify_csrf),
    async_db_client: AsyncClient = Depends(get_async_firestore_client),
    async_db_limiter: AsyncLimiter = Depends(get_async_firestore_limiter),
):
    try:
        game_state = await GameState.from_db(
            async_db_client, async_db_limiter, player_id, payload.game_id
        )
    except DocumentNotFoundError as e:
        raise HTTPException(
            status_code=403,
            detail="Puzzle solution is only available after completing the game.",
        ) from e

    if not (game_state.won or game_state.lost):
        raise HTTPException(
            status_code=403,
            detail="Puzzle solution is only available after completing the game.",
        )

    game = await Game.from_db(async_db_client, async_db_limiter, payload.game_id)
    return game.model_copy(update={"player_id": mask_creator_id(game.player_id)})


@router.get("/browse", response_model=BrowsableGames)
async def browse_games(
    limit: int = Query(20, ge=1, le=100, description="Number of games per page"),
    cursor: str | None = Query(
        None,
        max_length=64,
        description="Timestamp cursor from previous page's next_cursor",
    ),
    player_id: str = Depends(get_current_player_id),
    async_db_client: AsyncClient = Depends(get_async_firestore_client),
    async_db_limiter: AsyncLimiter = Depends(get_async_firestore_limiter),
):
    validated_cursor = _validate_cursor(cursor)
    query = async_db_client.collection("games").order_by(
        "timestamp", direction=FirestoreQuery.DESCENDING
    )
    if validated_cursor:
        query = query.start_after({"timestamp": validated_cursor})
    query = query.limit(limit + 1)

    fetched_games: list[dict] = []
    async with async_db_limiter:
        async for g in query.stream():
            g_dict = g.to_dict()
            if g_dict:
                fetched_games.append(g_dict)

    has_more = len(fetched_games) > limit
    page_games = fetched_games[:limit]
    next_cursor = (
        str(page_games[-1]["timestamp"])
        if has_more and page_games and page_games[-1].get("timestamp")
        else None
    )

    game_states: dict[str, dict] = {}
    page_game_ids = [
        g_dict["game_id"] for g_dict in page_games if g_dict.get("game_id")
    ]
    if page_game_ids:
        state_refs = [
            async_db_client.collection("players")
            .document(player_id)
            .collection("games")
            .document(game_id)
            for game_id in page_game_ids
        ]
        async with async_db_limiter:
            async for gs in async_db_client.get_all(state_refs):
                if gs.exists:
                    gs_dict = gs.to_dict()
                    if gs_dict and "game_id" in gs_dict:
                        game_states[gs_dict["game_id"]] = gs_dict

    browsable_games = []
    for g_dict in page_games:
        game_id = g_dict.get("game_id")
        if not game_id:
            continue
        gs_dict = game_states.get(game_id)
        try:
            game_obj = Game.model_validate(g_dict)
            gs_obj = GameState.model_validate(gs_dict) if gs_dict else None
            game = BrowsableGame.from_game_state(game_obj, gs_obj)
            browsable_games.append(game)
        except (ValueError, TypeError) as e:
            logger.error(
                f"Failed to validate game or game state for ID {_safe_log(str(game_id))}: {e!r}"
            )
            continue

    return BrowsableGames(
        games=browsable_games,
        next_cursor=next_cursor,
        has_more=has_more,
    )
