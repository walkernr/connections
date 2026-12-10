from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, Field, field_serializer, field_validator


class TimeStamp(BaseModel):
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(UTC), description="A UTC timestamp"
    )

    @field_validator("timestamp", mode="after")
    @classmethod
    def _ensure_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)

    @field_serializer("timestamp")
    def _serialize_timestamp(self, value: datetime) -> str:
        utc = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
        return utc.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
