from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import logging
from collections import deque
from contextlib import asynccontextmanager
from html.parser import HTMLParser
from importlib.resources import as_file, files
from pathlib import Path

from aiolimiter import AsyncLimiter
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from generator.system_instruction import sanitize_prompt_category
from google import genai
from google.cloud.firestore import AsyncClient as FireStoreAsyncClient
from google.cloud.firestore import Query
from google.genai.types import HttpOptions, HttpRetryOptions
from schemas.exceptions import (
    DatabaseError,
    DocumentNotFoundError,
    DocumentValidationError,
)
from settings import get_settings

from api.access_requests import AccessRequestManager
from api.auth import AllowlistManager, is_auth_required, is_secure_cookie_env
from api.rate_limit import ConcurrentUserGuard, SlidingWindowRateLimiter
from api.routers import admin, auth, game, player, session
from api.utils import load_examples

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

_NON_LOCAL_ENVS = {"gcp", "prod", "production", "staging"}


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


def build_csp_header(index_html: Path | None = None, *, secure: bool = False) -> str:
    script_sources = ["'self'", "https://accounts.google.com/gsi/client"]
    if index_html and index_html.is_file():
        parser = _InlineScriptExtractor()
        parser.feed(index_html.read_text(encoding="utf-8"))
        for script_text in parser.scripts:
            digest = hashlib.sha256(script_text.encode("utf-8")).digest()
            b64_hash = base64.b64encode(digest).decode("ascii")
            script_sources.append(f"'sha256-{b64_hash}'")

    directives = [
        "default-src 'self'",
        f"script-src {' '.join(script_sources)}",
        "style-src 'self' 'unsafe-inline' https://accounts.google.com/gsi/style https://fonts.googleapis.com",
        "font-src 'self' https://fonts.gstatic.com",
        "img-src 'self' data: https://*.googleusercontent.com https://accounts.google.com",
        "frame-src https://accounts.google.com/gsi/",
        "connect-src 'self' https://accounts.google.com/gsi/",
        "object-src 'none'",
        "frame-ancestors 'none'",
        "base-uri 'self'",
        "form-action 'self'",
    ]
    if secure:
        directives.append("upgrade-insecure-requests")
    return "; ".join(directives)


def _validate_runtime_security_settings() -> None:
    settings = get_settings()
    env_name = settings.DEPLOYMENT_ENV.strip().lower()
    auth_req = is_auth_required(settings)
    secure = is_secure_cookie_env(settings)

    if env_name in _NON_LOCAL_ENVS and not auth_req:
        raise RuntimeError(
            f"Refusing to start with authentication disabled in DEPLOYMENT_ENV='{settings.DEPLOYMENT_ENV}'."
        )

    if auth_req:
        if not settings.GOOGLE_OAUTH_CLIENT_ID:
            raise RuntimeError(
                "GOOGLE_OAUTH_CLIENT_ID must be set when authentication is required."
            )
        session_secret = settings.SESSION_SECRET.get_secret_value()
        if not session_secret or len(session_secret) < 32:
            raise RuntimeError(
                "SESSION_SECRET (at least 32 characters) must be set when authentication is required."
            )
        if not settings.ALLOWED_HOSTS:
            logger.warning(
                "ALLOWED_HOSTS is empty; CORS will deny all cross-origin requests (same-origin requests still work)."
            )
        for origin in settings.ALLOWED_HOSTS:
            if origin.strip() == "*":
                raise RuntimeError(
                    "ALLOWED_HOSTS must not contain wildcard '*' when credentials are enabled."
                )
            if secure and not origin.lower().startswith("https://"):
                raise RuntimeError(
                    f"ALLOWED_HOSTS origin '{origin}' must use https:// in secure deployments."
                )


def _apply_security_headers(
    response: Response,
    request_path: str,
    *,
    csp_header: str,
    secure: bool,
    auth_required: bool,
) -> Response:
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
    )
    response.headers.setdefault(
        "Cross-Origin-Opener-Policy", "same-origin-allow-popups"
    )
    if secure:
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    # In local dev only, allow Swagger/ReDoc UI assets on /docs and /redoc
    is_local_docs = not auth_required and request_path in ("/docs", "/redoc")
    if not is_local_docs:
        response.headers.setdefault("Content-Security-Policy", csp_header)
    if request_path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting: Initializing async client and limiter")
    settings = get_settings()
    _validate_runtime_security_settings()

    genai_root_client = genai.Client(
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
    )
    app.state.async_genai_client = genai_root_client.aio
    app.state.async_genai_limiter = AsyncLimiter(
        max_rate=settings.MODEL_ASYNC_RATE, time_period=settings.MODEL_ASYNC_PERIOD
    )
    if settings.DEPLOYMENT_ENV.strip().lower() != "local":
        db_resource = settings.SAT_FIREBASE_DB
    else:
        db_resource = settings.DEV_FIREBASE_DB
    app.state.async_firestore_client = FireStoreAsyncClient(
        project=settings.GCLOUD_PROJECT, database=db_resource
    )
    app.state.async_firestore_limiter = AsyncLimiter(
        max_rate=settings.DB_ASYNC_RATE, time_period=settings.DB_ASYNC_PERIOD
    )
    # Decouple unauthenticated auth/access-request DB queries from gameplay limiter
    app.state.auth_firestore_limiter = AsyncLimiter(
        max_rate=max(20, settings.DB_ASYNC_RATE // 2),
        time_period=settings.DB_ASYNC_PERIOD,
    )
    app.state.auth_rate_limiter = SlidingWindowRateLimiter(
        max_requests=settings.AUTH_RATE_LIMIT_PER_MINUTE,
        window_seconds=60.0,
    )
    app.state.game_create_rate_limiter = SlidingWindowRateLimiter(
        max_requests=settings.GAME_CREATE_RATE_LIMIT_PER_HOUR,
        window_seconds=3600.0,
    )
    app.state.active_generation_guard = ConcurrentUserGuard(max_concurrent=1)

    app.state.allowlist_manager = AllowlistManager(
        async_db_client=app.state.async_firestore_client,
        async_db_limiter=app.state.auth_firestore_limiter,
        bootstrap_emails=settings.ALLOWED_USERS,
        cache_ttl_seconds=settings.ALLOWLIST_CACHE_TTL_SECONDS,
    )
    app.state.access_request_manager = AccessRequestManager(
        async_db_client=app.state.async_firestore_client,
        async_db_limiter=app.state.auth_firestore_limiter,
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
            cleaned
            for game_item in app.state.examples
            for conn in game_item.true_connections
            for entry in conn.entries
            if (cleaned := entry.strip())
        }
    )
    logger.info(
        f"Indexed {len(app.state.seed_vocabulary)} unique seed words from example games"
    )
    app.state.recent_categories = deque(maxlen=settings.TABOO_CATEGORY_LIMIT)

    async def _preload_recent_categories() -> list[dict]:
        docs: list[dict] = []
        async with app.state.async_firestore_limiter:
            async for doc in (
                app.state.async_firestore_client.collection("games")
                .order_by("timestamp", direction=Query.DESCENDING)
                .limit(20)
                .stream()
            ):
                doc_dict = doc.to_dict()
                if doc_dict:
                    docs.append(doc_dict)
        return docs

    try:
        recent_games_docs = await asyncio.wait_for(
            _preload_recent_categories(), timeout=5.0
        )
        for doc_dict in reversed(recent_games_docs):
            # Keep themed puzzles out of the shared cross-user taboo list
            if doc_dict.get("theme"):
                continue
            for conn in doc_dict.get("true_connections", []):
                desc = conn.get("description") if isinstance(conn, dict) else None
                if isinstance(desc, str):
                    cleaned = sanitize_prompt_category(desc)
                    if cleaned:
                        app.state.recent_categories.append(cleaned)
        logger.info(
            f"Loaded {len(app.state.recent_categories)} recent category descriptions from Firestore"
        )
    except Exception as e:  # noqa: BLE001 — startup taboo preload is best-effort
        logger.warning(
            f"Could not preload recent categories from Firestore (continuing with empty taboo list): {e!r}"
        )

    logger.info("Starting server...")
    try:
        yield
    finally:
        logger.info("Shutting down: closing async clients")
        with contextlib.suppress(Exception):
            close_fn = getattr(app.state.async_firestore_client, "close", None)
            if callable(close_fn):
                res = close_fn()
                if hasattr(res, "__await__"):
                    await res
        with contextlib.suppress(Exception):
            aclose_fn = getattr(app.state.async_genai_client, "aclose", None)
            if callable(aclose_fn):
                await aclose_fn()


def create_app() -> FastAPI:
    settings = get_settings()
    auth_required = is_auth_required(settings)
    secure = is_secure_cookie_env(settings)

    app = FastAPI(
        title="Connections",
        description="API for Playing the Connections Game.",
        version="1.0.0",
        lifespan=lifespan,
        docs_url=None if auth_required else "/docs",
        redoc_url=None if auth_required else "/redoc",
        openapi_url=None if auth_required else "/openapi.json",
    )

    static_dir = Path(settings.STATIC_DIR).resolve() if settings.STATIC_DIR else None
    index_html = static_dir / "index.html" if static_dir else None
    csp_header = build_csp_header(index_html, secure=secure)
    max_body_bytes = settings.MAX_REQUEST_BODY_BYTES

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.ALLOWED_HOSTS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token"],
    )

    @app.middleware("http")
    async def enforce_request_body_limit(request: Request, call_next):
        if request.url.path.startswith("/api/") and request.method.upper() in (
            "POST",
            "PUT",
            "PATCH",
        ):
            content_length = request.headers.get("content-length")
            if content_length:
                try:
                    if int(content_length) > max_body_bytes:
                        return _apply_security_headers(
                            JSONResponse(
                                status_code=413,
                                content={"detail": "Request payload too large."},
                            ),
                            request.url.path,
                            csp_header=csp_header,
                            secure=secure,
                            auth_required=auth_required,
                        )
                except ValueError:
                    return _apply_security_headers(
                        JSONResponse(
                            status_code=400,
                            content={"detail": "Invalid Content-Length header."},
                        ),
                        request.url.path,
                        csp_header=csp_header,
                        secure=secure,
                        auth_required=auth_required,
                    )
            else:
                body = await request.body()
                if len(body) > max_body_bytes:
                    return _apply_security_headers(
                        JSONResponse(
                            status_code=413,
                            content={"detail": "Request payload too large."},
                        ),
                        request.url.path,
                        csp_header=csp_header,
                        secure=secure,
                        auth_required=auth_required,
                    )
        return await call_next(request)

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)
        return _apply_security_headers(
            response,
            request.url.path,
            csp_header=csp_header,
            secure=secure,
            auth_required=auth_required,
        )

    @app.exception_handler(DocumentNotFoundError)
    async def handle_not_found(request: Request, exc: DocumentNotFoundError):
        return _apply_security_headers(
            JSONResponse(status_code=404, content={"detail": "Resource not found."}),
            request.url.path,
            csp_header=csp_header,
            secure=secure,
            auth_required=auth_required,
        )

    @app.exception_handler(DocumentValidationError)
    @app.exception_handler(DatabaseError)
    async def handle_db_error(request: Request, exc: DatabaseError):
        logger.error("Database error on %s: %r", request.url.path, exc)
        return _apply_security_headers(
            JSONResponse(
                status_code=503,
                content={"detail": "Temporary database error. Please try again."},
            ),
            request.url.path,
            csp_header=csp_header,
            secure=secure,
            auth_required=auth_required,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception):
        logger.exception("Unhandled error on %s", request.url.path)
        return _apply_security_headers(
            JSONResponse(
                status_code=500,
                content={"detail": "Internal server error."},
            ),
            request.url.path,
            csp_header=csp_header,
            secure=secure,
            auth_required=auth_required,
        )

    @app.get("/healthz", include_in_schema=False)
    async def healthz():
        return {"status": "ok"}

    app.include_router(admin.router, prefix="/api")
    app.include_router(auth.router, prefix="/api")
    app.include_router(game.router, prefix="/api")
    app.include_router(player.router, prefix="/api")
    app.include_router(session.router, prefix="/api")

    if static_dir and index_html and index_html.is_file():
        logger.info(f"Serving frontend static files from {static_dir}")

        @app.get("/", include_in_schema=False)
        async def serve_spa_root():
            return FileResponse(index_html, headers={"Cache-Control": "no-cache"})

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str):
            if full_path == "api" or full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Not Found")
            try:
                candidate = (static_dir / full_path).resolve()
            except (ValueError, OSError):
                raise HTTPException(status_code=400, detail="Invalid path") from None

            if candidate.is_relative_to(static_dir) and candidate.is_file():
                if candidate == index_html:
                    return FileResponse(
                        candidate, headers={"Cache-Control": "no-cache"}
                    )
                if full_path.startswith("_app/immutable/"):
                    return FileResponse(
                        candidate,
                        headers={
                            "Cache-Control": "public, max-age=31536000, immutable"
                        },
                    )
                return FileResponse(candidate)

            # Never return 200 index.html for missing hashed app chunks or assets
            if full_path.startswith("_app/") or full_path == "favicon.ico":
                raise HTTPException(status_code=404, detail="Not Found")
            return FileResponse(index_html, headers={"Cache-Control": "no-cache"})
    else:

        @app.get("/", tags=["Root"])
        async def read_root():
            return {"message": "Welcome to the Connections API"}

    return app


app = create_app()
