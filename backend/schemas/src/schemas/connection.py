from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

example_difficulty_map = {
    0: "STRAIGHTFORWARD",
    1: "CHALLENGING",
    2: "SUBTLE",
    3: "TRICKY",
}


class BaseConnection(BaseModel):
    entries: list[str] = Field(..., description="The entries in a connection")


class Dificulty(str, Enum):
    STRAIGHTFORWARD = "STRAIGHTFORWARD"
    TRICKY = "TRICKY"
    SUBTLE = "SUBTLE"
    CHALLENGING = "CHALLENGING"


class TrueConnection(BaseConnection):
    difficulty: Dificulty = Field(
        ..., description="The difficulty of the true connection"
    )
    description: str = Field(..., description="The description of the true connection")
    explanation: str | None = Field(
        None,
        description="A concise explanation of how the entries fit the connection",
    )

    @staticmethod
    def from_nyt(example: dict) -> TrueConnection:
        return TrueConnection(
            difficulty=example_difficulty_map[example["level"]],
            description=example["group"],
            entries=example["members"],
        )


class FalseConnection(BaseConnection):
    one_away: bool = Field(
        False,
        description="Whether the false connection is one away from a true connection",
    )


class TrueConnections(BaseModel):
    true_connections: list[TrueConnection] = Field(
        [], description="The true connections in a game"
    )

    @staticmethod
    def from_nyt(example: list[dict]) -> TrueConnections:
        return TrueConnections(
            true_connections=[TrueConnection.from_nyt(e) for e in example]
        )


class FalseConnections(BaseModel):
    false_connections: list[FalseConnection] = Field(
        [], description="The false connections in a game"
    )
