from pydantic import BaseModel, Field
from settings.settings import get_settings

settings = get_settings()


class ModelSettings(BaseModel):
    model_name: str = Field(settings.MODEL_NAME, description="The name of the model")
    model_thinking_level: str = Field(
        settings.MODEL_THINKING_LEVEL, description="The thinking level of the model"
    )
    model_generation_temperature: float = Field(
        settings.MODEL_GENERATION_TEMPERATURE,
        description="The temperature for model content generation",
    )
