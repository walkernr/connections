from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from generator.generator import GameGenerator
from schemas.schemas import Game, GameSpec, GameGenerationEvent
from api.dependencies import get_games, get_game_generator


router = APIRouter()


@router.post("/game/generate")
async def generate_game(
    game_generator: GameGenerator = Depends(get_game_generator),
    games: dict[str, Game] = Depends(get_games),
):
    async def event_generator():
        try:
            # The generator is already configured with the correct settings via DI
            async for event in game_generator.create_game():
                if event.type == "result" and event.data:
                    # Transform GameSpec to Game
                    game_spec = event.data
                    if isinstance(game_spec, GameSpec):
                        # We need to access the settings used by the generator to create the Game object
                        # Since the generator holds the settings, we can access them
                        settings = game_generator.settings

                        game = Game(
                            n_connections=settings.N_CONNECTIONS,
                            n_entries=settings.N_ENTRIES,
                            max_mistakes=settings.MAX_MISTAKES,
                            connections=game_spec.connections,
                        )
                        games[game.game_id] = game
                        # Update event data to be the full Game object
                        event.data = game

                yield f"{event.model_dump_json()}\n\n"

        except Exception as e:
            error_event = GameGenerationEvent(type="error", message=str(e))
            yield f"{error_event.model_dump_json()}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")
