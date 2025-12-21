from __future__ import annotations
from uuid import uuid4
from schemas.schemas import (
    Game,
    Connection,
    SubmissionRequest,
    GameStateResponse,
    SubmissionResponse,
)


class Player:
    def __init__(self, game: Game):
        self.game_state_id = str(uuid4())
        self.game_id = game.game_id
        self.max_mistakes = game.max_mistakes
        self.n_connections = game.n_connections
        self.n_entries = game.n_entries
        self.solution: dict[str, Connection] = {
            conn.description: conn for conn in game.connections
        }
        self.entry_to_description: dict[str, str] = {
            entry: conn.description
            for conn in game.connections
            for entry in conn.entries
        }
        self.remaining_entries: set[str] = {
            entry for connection in game.connections for entry in connection.entries
        }
        self.found_connections: dict[str, Connection] = {}
        self.bad_submissions: list[list[str]] = []
        self.mistakes: int = 0

    def set_game_state(
        self,
        game_state: GameStateResponse,
    ) -> None:
        self.game_state_id = game_state.game_state_id
        self.mistakes = game_state.mistakes
        self.found_connections = {
            connection.description: connection
            for connection in game_state.found_connections
        }
        self.remaining_entries = {
            entry
            for description, connection in self.solution.items()
            if description not in self.found_connections
            for entry in connection.entries
        }
        self.bad_submissions = game_state.bad_submissions

    @staticmethod
    def from_new(game: Game) -> Player:
        return Player(game)

    @staticmethod
    def from_existing(
        game: Game,
        game_state: GameStateResponse,
    ) -> Player:
        player = Player(game)
        player.set_game_state(game_state)
        return player

    def is_game_over(self) -> bool:
        return self.mistakes >= self.max_mistakes or len(self.remaining_entries) == 0

    def get_game_state(
        self,
    ) -> GameStateResponse:
        return GameStateResponse(
            game_state_id=self.game_state_id,
            game_id=self.game_id,
            n_connections=self.n_connections,
            n_entries=self.n_entries,
            max_mistakes=self.max_mistakes,
            mistakes=self.mistakes,
            won=len(self.remaining_entries) == 0,
            lost=self.mistakes >= self.max_mistakes,
            remaining_entries=list(self.remaining_entries),
            found_connections=list(self.found_connections.values()),
            bad_submissions=self.bad_submissions,
        )

    def submit(self, submission: SubmissionRequest) -> SubmissionResponse:
        if self.is_game_over():
            return SubmissionResponse(
                over=True,
                game_state=self.get_game_state(),
                submission=submission.connection,
                connection=None,
            )

        if len(submission.connection) != self.n_entries:
            return SubmissionResponse(
                invalid_length=True,
                game_state=self.get_game_state(),
                submission=submission.connection,
                connection=None,
            )

        if not all(e in self.remaining_entries for e in submission.connection):
            return SubmissionResponse(
                invalid_entry=True,
                game_state=self.get_game_state(),
                submission=submission.connection,
                connection=None,
            )

        best_score = 0
        best_target_description = None
        for e in submission.connection:
            target_description = self.entry_to_description.get(e)
            score = sum(
                [
                    self.entry_to_description.get(e) == target_description
                    for e in submission.connection
                ]
            )
            if score > best_score:
                best_score = score
                best_target_description = target_description

        if any(
            set(submission.connection) == set(bad_submission)
            for bad_submission in self.bad_submissions
        ):
            return SubmissionResponse(
                repeat=True,
                one_away=(best_score == self.n_entries - 1),
                game_state=self.get_game_state(),
                submission=submission.connection,
                connection=None,
            )

        if best_score == self.n_entries:
            self.remaining_entries.difference_update(submission.connection)
            self.found_connections[best_target_description] = self.solution[
                best_target_description
            ]
            return SubmissionResponse(
                over=self.is_game_over(),
                match=True,
                game_state=self.get_game_state(),
                submission=submission.connection,
                connection=self.solution[target_description],
            )
        elif best_score == self.n_entries - 1:
            self.mistakes += 1
            self.bad_submissions.append(submission.connection)
            return SubmissionResponse(
                over=self.is_game_over(),
                one_away=True,
                game_state=self.get_game_state(),
                submission=submission.connection,
                connection=None,
            )
        else:
            self.mistakes += 1
            self.bad_submissions.append(submission.connection)
            return SubmissionResponse(
                over=self.is_game_over(),
                game_state=self.get_game_state(),
                submission=submission.connection,
                connection=None,
            )
