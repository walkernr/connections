import logging
import os
from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

DEFAULT_ALLOWED_MODELS: tuple[str, ...] = (
    "gemini-4-hydrogen",
    "gemini-4-neon",
    "gemini-4-carbon",
    "gemini-3.1-pro-preview",
    "gemini-3-flash-preview",
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )
    DEPLOYMENT_ENV: str = Field("local", description="The deployment environment")
    ALLOWED_HOSTS: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"],
        description="The allowed hosts",
    )
    GCLOUD_PROJECT: str = Field(..., description="The GCP project name")
    GCLOUD_LOCATION: str = Field("global", description="The GCP location")
    DEV_FIREBASE_DB: str = Field("connections-dev", description="Firebase DB name")
    SAT_FIREBASE_DB: str = Field("connections-sat", description="Firebase DB name")
    DB_ASYNC_RATE: int = Field(100, ge=1, description="Max async DB request rate")
    DB_ASYNC_PERIOD: int = Field(60, ge=1, description="Async DB request period")
    MODEL_NAME: str = Field("gemini-4-hydrogen", description="The model name")
    ALLOWED_MODELS: list[str] = Field(
        default_factory=lambda: list(DEFAULT_ALLOWED_MODELS),
        description="Allowlist of Vertex AI model IDs clients may select for puzzle generation",
    )
    MODEL_THINKING_LEVEL: str = Field("LOW", description="The model thinking level")
    MODEL_GENERATION_TEMPERATURE: float = Field(
        1.0,
        ge=0.0,
        le=2.0,
        description="The model generation temperature",
    )
    MODEL_MAX_OUTPUT_TOKENS: int = Field(
        8192,
        ge=1024,
        le=65536,
        description="Maximum output tokens for Gemini puzzle generation",
    )
    MODEL_ASYNC_RATE: int = Field(100, ge=1, description="Max async model request rate")
    MODEL_ASYNC_PERIOD: int = Field(60, ge=1, description="Async model request period")
    MODEL_RETRY_ATTEMPTS: int = Field(5, ge=1, le=10, description="Max model retries")
    MODEL_RETRY_INITIAL_DELAY: float = Field(
        1.0, gt=0.0, description="Model retry initial delay"
    )
    MODEL_RETRY_MAX_DELAY: float = Field(
        10.0, gt=0.0, description="Model retry max delay"
    )
    MODEL_RETRY_EXP_BASE: float = Field(
        2.0, gt=1.0, description="Model retry exponential base"
    )
    MODEL_RETRY_JITTER: float = Field(
        0.5, ge=0.0, description="Model retry jitter"
    )
    MODEL_RETRY_STATUS_CODES: list[int] = Field(
        default_factory=lambda: [429, 500, 502, 503, 504],
        description="Model retry status codes",
    )
    MAX_CREATION_RETRIES: int = Field(
        5, ge=0, le=5, description="The maximum number of game creation retries"
    )
    GENERATION_TIMEOUT_SECONDS: float = Field(
        120.0,
        gt=0.0,
        le=540.0,
        description="Per-attempt timeout in seconds for Gemini puzzle generation",
    )
    GENERATION_HEARTBEAT_SECONDS: float = Field(
        2.0,
        gt=0.1,
        le=30.0,
        description="SSE heartbeat interval in seconds during puzzle generation",
    )
    TABOO_CATEGORY_LIMIT: int = Field(
        80,
        ge=0,
        le=500,
        description="Number of recent unthemed categories kept in memory to discourage repeats",
    )
    FEW_SHOT_EXAMPLE_COUNT: int = Field(
        5,
        ge=0,
        le=20,
        description="Number of few-shot example puzzles sampled per generation",
    )
    SEED_WORD_COUNT: int = Field(
        5,
        ge=0,
        le=20,
        description="Number of creative seed words sampled for unthemed puzzle generation",
    )
    N_CONNECTIONS: int = Field(
        4, ge=2, le=4, description="The number of connections in a game"
    )
    N_ENTRIES: int = Field(
        4, ge=2, le=6, description="The number of entries in a connection"
    )
    MAX_MISTAKES: int = Field(
        4, ge=1, le=10, description="The maximum number of mistakes allowed in a game"
    )
    GOOGLE_OAUTH_CLIENT_ID: str = Field(
        "", description="Google OAuth 2.0 Web Client ID for Sign-In"
    )
    SESSION_SECRET: SecretStr = Field(
        SecretStr(""), description="Secret key used to sign session cookies"
    )
    SESSION_TTL_DAYS: int = Field(
        14, ge=1, le=90, description="Session cookie lifetime in days"
    )
    ALLOWED_USERS: list[str] = Field(
        default_factory=list,
        description="Bootstrap/fallback list of allowlisted user emails",
    )
    ADMIN_EMAILS: list[str] = Field(
        default_factory=list,
        description="Authorized emails granted access to in-app access management",
    )
    ACCESS_REQUEST_WEBHOOK_URL: str = Field(
        "",
        description="Optional HTTPS webhook URL (Discord, Slack, or ntfy) for access request alerts",
    )
    ACCESS_REQUEST_WEBHOOK_TOKEN: SecretStr = Field(
        SecretStr(""),
        description="Optional Bearer token for authenticated webhook endpoints (e.g. ntfy)",
    )
    ALLOWLIST_CACHE_TTL_SECONDS: int = Field(
        15,
        ge=1,
        le=300,
        description="Cache TTL in seconds for Firestore allowlist lookups",
    )
    STATIC_DIR: str = Field(
        "", description="Optional directory path containing built frontend assets"
    )
    EXAMPLES_PATH: str = Field(
        "",
        description="Optional path to a custom examples JSON file (native or NYT archive format)",
    )
    AUTH_REQUIRED: bool | None = Field(
        None,
        description="Override auth requirement; defaults to fail-closed (True whenever DEPLOYMENT_ENV is not 'local')",
    )
    COOKIE_SECURE: bool | None = Field(
        None,
        description="Override Secure/__Host- cookie attributes; defaults to True whenever DEPLOYMENT_ENV is not 'local'",
    )
    MAX_REQUEST_BODY_BYTES: int = Field(
        65536,
        ge=4096,
        le=1048576,
        description="Maximum allowed HTTP request body size in bytes for /api/* routes",
    )
    AUTH_RATE_LIMIT_PER_MINUTE: int = Field(
        30,
        ge=1,
        le=1000,
        description="Per-IP requests per minute allowed on unauthenticated auth endpoints",
    )
    GAME_CREATE_RATE_LIMIT_PER_HOUR: int = Field(
        30,
        ge=1,
        le=1000,
        description="Per-user puzzle creations allowed per hour",
    )


@lru_cache
def get_settings() -> Settings:
    env_file = os.getenv("ENV_FILE", ".env")
    return Settings(_env_file=env_file) if env_file else Settings()
