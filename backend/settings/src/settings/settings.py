import logging
import os
from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


def get_gemini_api_key_from_gcp(project_id: str | None) -> str | None:
    try:
        from google.cloud import secretmanager

        client = secretmanager.SecretManagerServiceClient()
        project_id = os.getenv("GCLOUD_PROJECT", project_id)
        name = f"projects/{project_id}/secrets/gemini-api-key/versions/latest"
        response = client.access_secret_version(request={"name": name})
        return response.payload.data.decode("UTF-8")
    except Exception as e:
        logger.warning(f"Could not fetch secret from GCP: {e}")
        return None


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )
    DEPLOYMENT_ENV: str = Field("local", description="The deployment environment")
    ALLOWED_HOSTS: list[str] = Field(
        ["http://localhost:5173", "http://127.0.0.1:5173", "http://10.0.0.119:5173"],
        description="The allowed hosts",
    )
    GCLOUD_PROJECT: str = Field(..., description="The GCP project name")
    DEV_FIREBASE_DB: str = Field("connections-dev", description="Firebase DB name")
    SAT_FIREBASE_DB: str = Field("connections-sat", description="Firebase DB name")
    DB_ASYNC_RATE: int = Field(100, description="Max async DB request rate")
    DB_ASYNC_PERIOD: int = Field(60, description="Async DB request period")
    GEMINI_API_KEY: str = Field(..., description="The Gemini API key")
    MODEL_NAME: str = Field("gemini-3.5-flash", description="The model name")
    MODEL_THINKING_LEVEL: str = Field("MINIMAL", description="The model thinking level")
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

    @model_validator(mode="after")
    def load_api_key_based_on_env(self) -> "Settings":
        if self.DEPLOYMENT_ENV == "gcp":
            gcp_key = get_gemini_api_key_from_gcp(self.GCLOUD_PROJECT)
            if gcp_key:
                self.GEMINI_API_KEY = gcp_key
            else:
                raise ValueError(
                    "GCP environment specified but failed to fetch GEMINI_API_KEY. Ensure GCLOUD_PROJECT is set and the secret exists."
                )
        if not self.GEMINI_API_KEY:
            raise ValueError(
                "GEMINI_API_KEY is not set. It must be in the .env file for local deployment or available in Secret Manager for GCP."
            )
        return self


@lru_cache
def get_settings() -> Settings:
    env_file = os.getenv("ENV_FILE", ".env")
    return Settings(_env_file=env_file) if env_file else Settings()
