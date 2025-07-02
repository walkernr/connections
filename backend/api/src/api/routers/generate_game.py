from fastapi import APIRouter, HTTPException
from generator.generator import GameGenerator
from schemas.schemas import Game, GameSpec
from ..state import GAMES
from ..settings import settings


router = APIRouter()


@router.post("/game/generate", response_model=Game)
async def generate_game():
    try:
        n_connections = settings.N_CONNECTIONS
        n_entries = settings.N_ENTRIES
        max_mistakes = settings.MAX_MISTAKES
        game_generator = GameGenerator(
            api_key=settings.GEMINI_API_KEY,
            model_version=settings.GEMINI_MODEL_VERSION,
            generation_temperature=settings.GEMINI_GENERATION_TEMPERATURE,
        )
        game_spec: GameSpec = await game_generator.create_game(
            n_connections=n_connections, n_entries=n_entries
        )
        game = Game(
            n_connections=n_connections,
            n_entries=n_entries,
            max_mistakes=max_mistakes,
            connections=game_spec.connections,
        )
        GAMES[game.game_id] = game
        return game

    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to generate a new game: {e}"
        )
