from datetime import UTC, datetime
from pydantic import BaseModel, Field


class TimeStamp(BaseModel):
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(UTC), description="A timestamp"
    )
