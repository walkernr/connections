import logging
import os
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )
    DEPLOYMENT_ENV: str = Field("local", description="The deployment environment")
    ALLOWED_HOSTS: list[str] = Field(
        ["http://localhost:5173", "http://127.0.0.1:5173"],
        description="The allowed hosts",
    )
    GCLOUD_PROJECT: str = Field(..., description="The GCP project name")
    GCLOUD_LOCATION: str = Field("global", description="The GCP location")
    DEV_FIREBASE_DB: str = Field("connections-dev", description="Firebase DB name")
    SAT_FIREBASE_DB: str = Field("connections-sat", description="Firebase DB name")
    DB_ASYNC_RATE: int = Field(100, description="Max async DB request rate")
    DB_ASYNC_PERIOD: int = Field(60, description="Async DB request period")
    MODEL_NAME: str = Field("gemini-4-hydrogen", description="The model name")
    MODEL_THINKING_LEVEL: str = Field("LOW", description="The model thinking level")
    MODEL_GENERATION_TEMPERATURE: float = Field(
        1, description="The model generation temperatures"
    )
    MODEL_ASYNC_RATE: int = Field(100, description="Max async model request rate")
    MODEL_ASYNC_PERIOD: int = Field(60, description="Async model request period")
    MODEL_RETRY_ATTEMPTS: int = Field(5, description="Max model retries")
    MODEL_RETRY_INITIAL_DELAY: float = Field(
        1.0, description="Model retry initial delay"
    )
    MODEL_RETRY_MAX_DELAY: float = Field(10.0, description="Model retry max delay")
    MODEL_RETRY_EXP_BASE: float = Field(2.0, description="Model retry exponential base")
    MODEL_RETRY_JITTER: float = Field(0.5, description="Model retry jitter")
    MODEL_RETRY_STATUS_CODES: list[int] = Field(
        [429, 500, 502, 503, 504], description="Model retry status codes"
    )
    MAX_CREATION_RETRIES: int = Field(
        5, description="The maximum number of game creation retries"
    )
    N_CONNECTIONS: int = Field(4, description="The number of connections in a game")
    N_ENTRIES: int = Field(4, description="The number of entries in a connection")
    MAX_MISTAKES: int = Field(
        4, description="The maximum number of mistakes allowed in a game"
    )
    GOOGLE_OAUTH_CLIENT_ID: str = Field(
        "", description="Google OAuth 2.0 Web Client ID for Sign-In"
    )
    SESSION_SECRET: str = Field(
        "", description="Secret key used to sign session cookies"
    )
    SESSION_TTL_DAYS: int = Field(14, description="Session cookie lifetime in days")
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
        description="Optional HTTPS webhook URL (ntfy.sh, Discord, or Slack) for access request alerts",
    )
    ACCESS_REQUEST_WEBHOOK_TOKEN: str = Field(
        "",
        description="Optional Bearer token for authenticated webhook endpoints (e.g. ntfy)",
    )
    ALLOWLIST_CACHE_TTL_SECONDS: int = Field(
        60, description="Cache TTL in seconds for Firestore allowlist lookups"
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
        description="Override auth requirement; defaults to True when DEPLOYMENT_ENV is gcp",
    )


@lru_cache
def get_settings() -> Settings:
    env_file = os.getenv("ENV_FILE", ".env")
    return Settings(_env_file=env_file) if env_file else Settings()
