from pydantic import BaseModel, Field
import uuid


class Connection(BaseModel):
    difficulty: str
    description: str
    entries: list[str]


class GameSpec(BaseModel):
    connections: list[Connection]


class GameRequest(BaseModel):
    game_id: str


class Game(BaseModel):
    game_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    n_connections: int
    n_entries: int
    max_mistakes: int
    connections: list[Connection]


class StartRequest(BaseModel):
    game_id: str


class CheckRequest(BaseModel):
    game_state_id: str


class SubmissionRequest(BaseModel):
    game_state_id: str
    connection: list[str]


class GameStateResponse(BaseModel):
    game_state_id: str
    game_id: str
    n_connections: int
    n_entries: int
    max_mistakes: int
    mistakes: int
    won: bool
    lost: bool
    remaining_entries: list[str]
    found_connections: list[Connection]
    bad_submissions: list[list[str]]


class SubmissionResponse(BaseModel):
    over: bool = False
    invalid_length: bool = False
    invalid_entry: bool = False
    repeat: bool = False
    one_away: bool = False
    match: bool = False
    game_state: GameStateResponse
    submission: list[str]


class GenerateGameRequest(BaseModel):
    model_name: str = "gemini-3-flash-preview"
    thinking_level: str = "MINIMAL"
    temperature: float = 1
    n_connections: int = 4
    n_entries: int = 4
    max_mistakes: int = 4


class GameGenerationEvent(BaseModel):
    type: str
    message: str | None = None
    data: Game | GameSpec | None = None
