from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, field_validator

example_difficulty_map: dict[int, str] = {
    0: "STRAIGHTFORWARD",
    1: "CHALLENGING",
    2: "SUBTLE",
    3: "TRICKY",
}


class BaseConnection(BaseModel):
    entries: list[str] = Field(..., description="The entries in a connection")


class Difficulty(StrEnum):
    STRAIGHTFORWARD = "STRAIGHTFORWARD"
    CHALLENGING = "CHALLENGING"
    SUBTLE = "SUBTLE"
    TRICKY = "TRICKY"


# Backwards-compatible alias for legacy typo
Dificulty = Difficulty


class TrueConnection(BaseConnection):
    difficulty: Difficulty = Field(
        ..., description="The difficulty of the true connection"
    )
    description: str = Field(..., description="The description of the true connection")
    explanation: str | None = Field(
        None,
        description="A concise explanation of how the entries fit the connection",
    )

    @field_validator("difficulty", mode="before")
    @classmethod
    def _normalize_difficulty(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @staticmethod
    def from_nyt(example: dict[str, Any]) -> TrueConnection:
        level = example.get("level")
        if not isinstance(level, int) or level not in example_difficulty_map:
            raise ValueError(f"Unsupported NYT difficulty level: {level!r}")
        group = example.get("group")
        members = example.get("members")
        if not isinstance(group, str) or not group.strip():
            raise ValueError("NYT connection missing valid group description")
        if not isinstance(members, list) or not members:
            raise ValueError("NYT connection missing valid members list")
        cleaned_members = [m.strip() for m in members if isinstance(m, str) and m.strip()]
        if len(cleaned_members) != len(members):
            raise ValueError("NYT connection contains empty or non-string entries")
        return TrueConnection(
            difficulty=Difficulty(example_difficulty_map[level]),
            description=group.strip(),
            entries=cleaned_members,
        )


class FalseConnection(BaseConnection):
    one_away: bool = Field(
        False,
        description="Whether the false connection is one away from a true connection",
    )


class TrueConnections(BaseModel):
    true_connections: list[TrueConnection] = Field(
        default_factory=list, description="The true connections in a game"
    )

    @field_validator("true_connections", mode="before")
    @classmethod
    def _coerce_none_true_connections(cls, value: Any) -> Any:
        return [] if value is None else value

    @staticmethod
    def from_nyt(example: list[dict[str, Any]]) -> TrueConnections:
        return TrueConnections(
            true_connections=[TrueConnection.from_nyt(e) for e in example]
        )


class FalseConnections(BaseModel):
    false_connections: list[FalseConnection] = Field(
        default_factory=list, description="The false connections in a game"
    )

    @field_validator("false_connections", mode="before")
    @classmethod
    def _coerce_none_false_connections(cls, value: Any) -> Any:
        return [] if value is None else value
