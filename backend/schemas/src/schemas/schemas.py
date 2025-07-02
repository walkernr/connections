from pydantic import BaseModel, Field
from typing import Optional, List
import uuid


class Connection(BaseModel):
    difficulty: str
    description: str
    entries: List[str]


class GameSpec(BaseModel):
    connections: List[Connection]


class GameRequest(BaseModel):
    game_id: str


class Game(BaseModel):
    game_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    n_connections: int
    n_entries: int
    max_mistakes: int
    connections: List[Connection]


class StartRequest(BaseModel):
    game_id: str


class CheckRequest(BaseModel):
    game_state_id: str


class SubmissionRequest(BaseModel):
    game_state_id: str
    connection: List[str]


class GameStateResponse(BaseModel):
    game_state_id: str
    game_id: str
    n_connections: int
    n_entries: int
    max_mistakes: int
    mistakes: int
    won: bool
    lost: bool
    remaining_entries: List[str]
    found_connections: List[Connection]
    bad_submissions: list[list[str]]


class SubmissionResponse(BaseModel):
    over: bool = False
    invalid_length: bool = False
    invalid_entry: bool = False
    repeat: bool = False
    one_away: bool = False
    match: bool = False
    game_state: GameStateResponse
    submission: List[str]
    connection: Optional[Connection] = None
