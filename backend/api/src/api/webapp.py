import base64
import hashlib
import logging
import os
from collections import deque
from contextlib import asynccontextmanager
from html.parser import HTMLParser
from importlib.resources import as_file, files
from pathlib import Path

from aiolimiter import AsyncLimiter
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from google import genai
from google.cloud.firestore import AsyncClient as FireStoreAsyncClient
from google.cloud.firestore import Query
from google.genai.types import HttpOptions, HttpRetryOptions
from settings import get_settings

from api.access_requests import AccessRequestManager
from api.auth import AllowlistManager, is_auth_required
from api.routers import admin, auth, game, player, session
from api.utils import load_examples

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


class _InlineScriptExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self._in_inline_script = False
        self._buf: list[str] = []
        self.scripts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]):
        if tag.lower() == "script":
            attr_names = {k.lower() for k, _ in attrs}
            if "src" not in attr_names:
                self._in_inline_script = True
                self._buf = []

    def handle_data(self, data: str):
        if self._in_inline_script:
            self._buf.append(data)

    def handle_endtag(self, tag: str):
        if tag.lower() == "script" and self._in_inline_script:
            content = "".join(self._buf)
            if content:
                self.scripts.append(content)
            self._in_inline_script = False
            self._buf = []


def build_csp_header(index_html: Path | None = None) -> str:
    script_sources = ["'self'", "https://accounts.google.com/gsi/client"]
    if index_html and index_html.is_file():
        parser = _InlineScriptExtractor()
        parser.feed(index_html.read_text(encoding="utf-8"))
        for script_text in parser.scripts:
            digest = hashlib.sha256(script_text.encode("utf-8")).digest()
            b64_hash = base64.b64encode(digest).decode("ascii")
            script_sources.append(f"'sha256-{b64_hash}'")

    return (
        "default-src 'self'; "
        f"script-src {' '.join(script_sources)}; "
        "style-src 'self' 'unsafe-inline' https://accounts.google.com/gsi/style https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' data: https:; "
        "frame-src https://accounts.google.com/gsi/; "
        "connect-src 'self' https://accounts.google.com/gsi/; "
        "object-src 'none'; "
        "frame-ancestors 'none'; "
        "base-uri 'self'"
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting: Initializing async client and limiter")
    settings = get_settings()
    if is_auth_required(settings):
        if not settings.GOOGLE_OAUTH_CLIENT_ID:
            raise RuntimeError(
                "GOOGLE_OAUTH_CLIENT_ID must be set when authentication is required."
            )
        if not settings.SESSION_SECRET or len(settings.SESSION_SECRET) < 32:
            raise RuntimeError(
                "SESSION_SECRET (at least 32 characters) must be set when authentication is required."
            )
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
    app.state.allowlist_manager = AllowlistManager(
        async_db_client=app.state.async_firestore_client,
        async_db_limiter=app.state.async_firestore_limiter,
        bootstrap_emails=settings.ALLOWED_USERS,
        cache_ttl_seconds=settings.ALLOWLIST_CACHE_TTL_SECONDS,
    )
    app.state.access_request_manager = AccessRequestManager(
        async_db_client=app.state.async_firestore_client,
        async_db_limiter=app.state.async_firestore_limiter,
    )
    if is_auth_required(settings):
        allowed = await app.state.allowlist_manager.get_allowed_emails(
            force_refresh=True
        )
        logger.info(f"Loaded {len(allowed)} allowlisted user(s) for access control")
    logger.info("Initializing archive of example games")
    if settings.EXAMPLES_PATH:
        examples_path = Path(settings.EXAMPLES_PATH)
        logger.info(f"Loading custom example games from {examples_path}")
        app.state.examples = load_examples(examples_path)
    else:
        local_override = files("api.resources").joinpath("examples.local.json")
        examples_resource = (
            local_override
            if local_override.is_file()
            else files("api.resources").joinpath("examples.json")
        )
        logger.info(f"Loading bundled example games from {examples_resource.name}")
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
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token"],
    )

    static_dir = Path(settings.STATIC_DIR).resolve() if settings.STATIC_DIR else None
    index_html = static_dir / "index.html" if static_dir else None
    csp_header = build_csp_header(index_html)

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault(
            "Referrer-Policy", "strict-origin-when-cross-origin"
        )
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        response.headers.setdefault("Content-Security-Policy", csp_header)
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    app.include_router(admin.router, prefix="/api")
    app.include_router(auth.router, prefix="/api")
    app.include_router(game.router, prefix="/api")
    app.include_router(player.router, prefix="/api")
    app.include_router(session.router, prefix="/api")

    if static_dir and index_html and index_html.is_file():
        static_root_prefix = str(static_dir) + os.sep
        logger.info(f"Serving frontend static files from {static_dir}")

        @app.get("/", include_in_schema=False)
        async def serve_spa_root():
            return FileResponse(index_html, headers={"Cache-Control": "no-cache"})

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str):
            if full_path == "api" or full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Not Found")
            candidate = (static_dir / full_path).resolve()
            if str(candidate).startswith(static_root_prefix) and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(index_html, headers={"Cache-Control": "no-cache"})
    else:

        @app.get("/", tags=["Root"])
        async def read_root():
            return {"message": "Welcome to the Connections API"}

    return app


app = create_app()
