import logging
from contextlib import asynccontextmanager
from importlib.resources import as_file, files

from aiolimiter import AsyncLimiter
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from google.cloud.firestore import AsyncClient as FireStoreAsyncClient
from google.genai._api_client import BaseApiClient
from google.genai.client import AsyncClient as GenAIAsyncClient
from google.genai.types import HttpOptions, HttpRetryOptions
from settings import get_settings

from api.routers import game, player, session
from api.utils import load_examples

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.info("Starting: Initializing async client and limiter")
    settings = get_settings()
    app.state.async_genai_client = GenAIAsyncClient(
        BaseApiClient(
            api_key=settings.GEMINI_API_KEY,
            http_options=HttpOptions(
                retry_options=HttpRetryOptions(
                    attempts=settings.MODEL_RETRY_ATTEMPTS,
                    initial_delay=settings.MODEL_RETRY_INITIAL_DELAY,
                    max_delay=settings.MODEL_RETRY_MAX_DELAY,
                    exp_base=settings.MODEL_RETRY_EXP_BASE,
                    jitter=settings.MODEL_RETRY_JITTER,
                    http_status_codes=settings.MODEL_RETRY_STATUS_CODES,
                ),
            ),
        )
    )
    app.state.async_genai_limiter = AsyncLimiter(
        max_rate=settings.MODEL_ASYNC_RATE, time_period=settings.MODEL_ASYNC_PERIOD
    )
    if settings.DEPLOYMENT_ENV == "gcp":
        db_resource = settings.SAT_FIREBASE_DB
    else:
        db_resource = settings.DEV_FIREBASE_DB
    app.state.async_firestore_client = FireStoreAsyncClient(
        project=settings.GCLOUD_PROJECT, database=db_resource
    )
    app.state.async_firestore_limiter = AsyncLimiter(
        max_rate=settings.DB_ASYNC_RATE, time_period=settings.DB_ASYNC_PERIOD
    )
    logging.info("Initializing archive of example games")
    examples_resource = files("api.resources").joinpath("examples.json")
    with as_file(examples_resource) as examples_path:
        app.state.examples = load_examples(examples_path)
    logging.info(f"Successfully loaded {len(app.state.examples)} example games")
    logging.info("Starting server...")
    yield


def create_app() -> FastAPI:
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
    app.include_router(game.router, prefix="/api")
    app.include_router(player.router, prefix="/api")
    app.include_router(session.router, prefix="/api")

    @app.get("/", tags=["Root"])
    async def read_root():
        return {"message": "Welcome to the Connections API"}

    return app


app = create_app()
