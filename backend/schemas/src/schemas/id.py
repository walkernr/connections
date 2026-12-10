from __future__ import annotations

import re

from pydantic import BaseModel, Field, field_validator

_GAME_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_RESERVED_DOC_RE = re.compile(r"^__.*__$")
_CONTROL_OR_SPACE_RE = re.compile(r"[\x00-\x20\x7f]")


def _validate_doc_id_common(value: str, label: str, max_length: int) -> str:
    cleaned = value.strip()
    if not cleaned or len(cleaned) > max_length:
        raise ValueError(f"{label} must be between 1 and {max_length} characters")
    if cleaned in {".", ".."} or _RESERVED_DOC_RE.match(cleaned):
        raise ValueError(f"{label} uses a reserved document identifier")
    if "/" in cleaned or "\\" in cleaned or _CONTROL_OR_SPACE_RE.search(cleaned):
        raise ValueError(f"{label} contains disallowed characters")
    return cleaned


class PlayerID(BaseModel):
    player_id: str = Field(..., description="The ID of the player")

    @field_validator("player_id")
    @classmethod
    def _validate_player_id(cls, value: str) -> str:
        return _validate_doc_id_common(value, "player_id", max_length=254)


class GameID(BaseModel):
    game_id: str = Field(..., description="The ID of the game")

    @field_validator("game_id")
    @classmethod
    def _validate_game_id(cls, value: str) -> str:
        cleaned = _validate_doc_id_common(value, "game_id", max_length=128)
        if not _GAME_ID_RE.match(cleaned):
            raise ValueError(
                "game_id may only contain ASCII letters, digits, '.', '_', and '-'"
            )
        return cleaned


class GameStateID(GameID, PlayerID): ...
