from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from aiolimiter import AsyncLimiter
import logging
from google.genai._api_client import BaseApiClient
from google.genai.client import AsyncClient
from google.genai.types import HttpOptions, HttpRetryOptions
from api.routers import (
    generate_game,
    fetch_game,
    start_game,
    check_game_state,
    submit_connection,
)
from settings import get_settings

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # --- Code to run on startup ---
    # Configure CORS
    logging.info("Starting: Initializing async client and limiter")
    settings = get_settings()
    app.state.async_client = AsyncClient(
        BaseApiClient(
            api_key=settings.GEMINI_API_KEY,
            http_options=HttpOptions(
                retry_options=HttpRetryOptions(
                    attempts=5,
                    initial_delay=1.0,
                    max_delay=10.0,
                    exp_base=2.0,
                    jitter=0.5,
                    http_status_codes=[429, 500, 502, 503, 504],
                ),
            ),
        )
    )
    app.state.limiter = AsyncLimiter(10, 60)
    app.state.games = {}
    app.state.game_states = {}
    yield


def create_app() -> FastAPI:
    """
    Application Factory: Creates and configures the FastAPI application instance.
    """
    settings = get_settings()
    app = FastAPI(
        title="Connections",
        description="API for Playing the Connections Game.",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.ALLOWED_HOSTS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(generate_game.router, prefix="/api", tags=["Game"])
    app.include_router(fetch_game.router, prefix="/api", tags=["Game"])
    app.include_router(start_game.router, prefix="/api", tags=["Game"])
    app.include_router(check_game_state.router, prefix="/api", tags=["Game"])
    app.include_router(submit_connection.router, prefix="/api", tags=["Game"])

    @app.get("/", tags=["Root"])
    async def read_root():
        return {"message": "Welcome to the Connections API"}

    return app


app = create_app()
