from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator
from settings.settings import get_settings


class ModelSettings(BaseModel):
    model_name: str = Field(
        default_factory=lambda: get_settings().MODEL_NAME,
        description="The name of the model",
    )
    model_thinking_level: str = Field(
        default_factory=lambda: get_settings().MODEL_THINKING_LEVEL,
        description="The thinking level of the model",
    )
    model_generation_temperature: float = Field(
        default_factory=lambda: get_settings().MODEL_GENERATION_TEMPERATURE,
        description="The temperature for model content generation",
    )

    @field_validator("model_thinking_level", mode="before")
    @classmethod
    def _coerce_none_thinking_level(cls, value: Any) -> Any:
        if value is None:
            return ""
        return value
