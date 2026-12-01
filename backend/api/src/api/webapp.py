import logging
from collections import deque
from contextlib import asynccontextmanager
from importlib.resources import as_file, files

from aiolimiter import AsyncLimiter
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from google import genai
from google.cloud.firestore import AsyncClient as FireStoreAsyncClient
from google.cloud.firestore import Query
from google.genai.types import HttpOptions, HttpRetryOptions
from settings import get_settings

from api.routers import game, player, session
from api.utils import load_examples

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting: Initializing async client and limiter")
    settings = get_settings()
    app.state.async_genai_client = genai.Client(
        vertexai=True,
        project=settings.GCLOUD_PROJECT,
        location=settings.GCLOUD_LOCATION,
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
    ).aio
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
    logger.info("Initializing archive of example games")
    examples_resource = files("api.resources").joinpath("examples.json")
    with as_file(examples_resource) as examples_path:
        app.state.examples = load_examples(examples_path)
    logger.info(f"Successfully loaded {len(app.state.examples)} example games")
    app.state.seed_vocabulary = sorted(
        {
            entry
            for game in app.state.examples
            for conn in game.true_connections
            for entry in conn.entries
        }
    )
    logger.info(
        f"Indexed {len(app.state.seed_vocabulary)} unique seed words from example games"
    )
    app.state.recent_categories = deque(maxlen=80)
    try:
        recent_games_docs = []
        async with app.state.async_firestore_limiter:
            async for doc in (
                app.state.async_firestore_client.collection("games")
                .order_by("timestamp", direction=Query.DESCENDING)
                .limit(20)
                .stream()
            ):
                doc_dict = doc.to_dict()
                if doc_dict:
                    recent_games_docs.append(doc_dict)
        for doc_dict in reversed(recent_games_docs):
            for conn in doc_dict.get("true_connections", []):
                desc = conn.get("description") if isinstance(conn, dict) else None
                if desc:
                    app.state.recent_categories.append(desc)
        logger.info(
            f"Loaded {len(app.state.recent_categories)} recent category descriptions from Firestore"
        )
    except Exception as e:
        logger.warning(
            f"Could not preload recent categories from Firestore (continuing with empty taboo list): {e!r}"
        )
    logger.info("Starting server...")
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
