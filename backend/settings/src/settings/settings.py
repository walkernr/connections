import os
from functools import lru_cache
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
import logging

logger = logging.getLogger(__name__)


def get_gemini_api_key_from_gcp(project_id: str | None) -> str | None:
    try:
        from google.cloud import secretmanager

        client = secretmanager.SecretManagerServiceClient()
        project_id = os.getenv("GCLOUD_PROJECT", "your-gcp-project-id")  # Fallback
        name = f"projects/{project_id}/secrets/gemini-api-key/versions/latest"
        response = client.access_secret_version(request={"name": name})
        return response.payload.data.decode("UTF-8")
    except Exception as e:
        logger.warning(f"Could not fetch secret from GCP: {e}")
        return None


class Settings(BaseSettings):
    DEPLOYMENT_ENV: str = Field(default="local")
    ALLOWED_HOSTS: list[str] = []
    GCLOUD_PROJECT: str | None = Field(default=None)
    GEMINI_API_KEY: str | None = Field(default=None)
    GEMINI_MODEL_VERSION: str = "gemini-3-pro-preview"
    GEMINI_GENERATION_TEMPERATURE: float = 1
    N_CONNECTIONS: int = 4
    N_ENTRIES: int = 4
    MAX_MISTAKES: int = 4
    THINKING_LEVEL: str = "HIGH"

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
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
