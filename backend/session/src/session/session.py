from __future__ import annotations

import logging
import random
from collections import Counter

from aiolimiter import AsyncLimiter
from google.api_core.exceptions import AlreadyExists
from google.cloud import firestore
from google.cloud.firestore import AsyncClient
from pydantic import ValidationError
from schemas.connection import Difficulty, FalseConnection, TrueConnection
from schemas.exceptions import (
    DatabaseError,
    DocumentNotFoundError,
    DocumentValidationError,
)
from schemas.game import Game
from schemas.game_state import (
    ConnectionTurn,
    ConnectionTurnSubmission,
    GameState,
    GameStateID,
)
from schemas.player import Player

logger = logging.getLogger(__name__)


def _build_initial_game_state(player_id: str, game: Game) -> GameState:
    entries = [
        entry
        for connection in game.true_connections
        for entry in connection.entries
    ]
    random.shuffle(entries)
    return GameState(
        player_id=player_id,
        game_id=game.game_id,
        model_name=game.model_name,
        model_thinking_level=game.model_thinking_level,
        model_generation_temperature=game.model_generation_temperature,
        max_creation_retries=game.max_creation_retries,
        n_connections=game.n_connections,
        n_entries=game.n_entries,
        max_mistakes=game.max_mistakes,
        creation_tries=game.creation_tries,
        theme=game.theme,
        use_google_search=game.use_google_search,
        remaining_entries=entries,
    )


def _is_invalid_or_repeat(turn: ConnectionTurn) -> bool:
    return bool(
        turn.repeat
        or turn.invalid_length
        or turn.invalid_entry
        or turn.invalid_uniqueness
    )


class Session:
    def __init__(
        self,
        async_db_client: AsyncClient,
        async_limiter: AsyncLimiter,
    ):
        self.async_db_client = async_db_client
        self.async_limiter = async_limiter

    async def start_game(self, player: Player, game: Game) -> GameState:
        try:
            return await GameState.from_db(
                self.async_db_client, self.async_limiter, player.player_id, game.game_id
            )
        except DocumentNotFoundError:
            game_state = _build_initial_game_state(player.player_id, game)
            try:
                await game_state.create_in_db(self.async_db_client, self.async_limiter)
                return game_state
            except AlreadyExists:
                return await GameState.from_db(
                    self.async_db_client,
                    self.async_limiter,
                    player.player_id,
                    game.game_id,
                )

    def apply_turn_to_game_state(
        self, game_state: GameState, connection_turn: ConnectionTurn
    ) -> None:
        if _is_invalid_or_repeat(connection_turn):
            return

        game_state.turn_count += 1
        if (
            connection_turn.match
            and connection_turn.difficulty is not None
            and connection_turn.description is not None
        ):
            game_state.guess_history.append(list(connection_turn.entries))
            game_state.true_connections.append(
                TrueConnection(
                    entries=list(connection_turn.entries),
                    difficulty=connection_turn.difficulty,
                    description=connection_turn.description,
                    explanation=connection_turn.explanation,
                )
            )
            matched_set = set(connection_turn.entries)
            game_state.remaining_entries = [
                entry
                for entry in game_state.remaining_entries
                if entry not in matched_set
            ]
            if len(game_state.remaining_entries) == 0:
                game_state.won = True
        else:
            game_state.guess_history.append(list(connection_turn.entries))
            game_state.mistakes += 1
            game_state.false_connections.append(
                FalseConnection(
                    entries=list(connection_turn.entries),
                    one_away=connection_turn.one_away,
                )
            )
            if game_state.mistakes >= game_state.max_mistakes:
                game_state.lost = True

    async def game_turn_state_update(
        self, game_state: GameState, connection_turn: ConnectionTurn
    ) -> None:
        self.apply_turn_to_game_state(game_state, connection_turn)
        await game_state.to_db(self.async_db_client, self.async_limiter)

    def apply_turn_to_player(
        self, player: Player, game_state: GameState, connection_turn: ConnectionTurn
    ) -> None:
        player.submissions += 1
        if connection_turn.match and not _is_invalid_or_repeat(connection_turn):
            player.correct_submissions += 1
            if (
                len(game_state.true_connections) == 1
                and connection_turn.difficulty is not None
            ):
                field_name = f"{connection_turn.difficulty.value.lower()}_first"
                if hasattr(player, field_name):
                    setattr(player, field_name, getattr(player, field_name) + 1)
        else:
            if (
                connection_turn.invalid_length
                or connection_turn.invalid_entry
                or connection_turn.invalid_uniqueness
            ):
                player.invalid_submissions += 1
            elif connection_turn.repeat:
                player.repeat_submissions += 1
            elif connection_turn.one_away:
                player.one_away_submissions += 1
            else:
                player.incorrect_submissions += 1

    async def game_turn_player_update(
        self, player: Player, game_state: GameState, connection_turn: ConnectionTurn
    ) -> None:
        self.apply_turn_to_player(player, game_state, connection_turn)
        await player.to_db(self.async_db_client, self.async_limiter)

    def apply_game_end_to_player(self, player: Player, game_state: GameState) -> None:
        if game_state.won:
            player.games_played += 1
            player.games_won += 1
            if game_state.mistakes == 0:
                player.zero_mistakes += 1
            elif game_state.mistakes == 1:
                player.one_mistake += 1
            elif game_state.mistakes == 2:
                player.two_mistakes += 1
            elif game_state.mistakes == 3:
                player.three_mistakes += 1
        elif game_state.lost:
            player.games_played += 1
            player.games_lost += 1
            if game_state.mistakes >= 4:
                player.four_mistakes += 1

    async def game_player_update(self, player: Player, game_state: GameState) -> None:
        if not (game_state.won or game_state.lost):
            return
        self.apply_game_end_to_player(player, game_state)
        await player.to_db(self.async_db_client, self.async_limiter)

    def get_entry_to_difficulty_description(
        self, game: Game
    ) -> dict[str, tuple[Difficulty, str, str | None]]:
        return {
            entry: (
                true_connection.difficulty,
                true_connection.description,
                true_connection.explanation,
            )
            for true_connection in game.true_connections
            for entry in true_connection.entries
        }

    def check_invalid_entry(
        self,
        game_state: GameState,
        connection_turn_submission: ConnectionTurnSubmission,
    ) -> bool:
        remaining = set(game_state.remaining_entries)
        return any(
            entry not in remaining for entry in connection_turn_submission.entries
        )

    def check_invalid_length(
        self,
        game: Game,
        connection_turn_submission: ConnectionTurnSubmission,
    ) -> bool:
        return len(connection_turn_submission.entries) != game.n_entries

    def check_invalid_uniqueness(
        self, connection_turn_submission: ConnectionTurnSubmission
    ) -> bool:
        return len(set(connection_turn_submission.entries)) < len(
            connection_turn_submission.entries
        )

    def check_match(
        self, game: Game, connection_turn_submission: ConnectionTurnSubmission
    ) -> TrueConnection | FalseConnection:
        entries = connection_turn_submission.entries
        unique_entries = list(dict.fromkeys(entries))
        if len(entries) != game.n_entries or len(unique_entries) != game.n_entries:
            return FalseConnection(entries=list(entries), one_away=False)

        entry_to_target = self.get_entry_to_difficulty_description(game)
        target_counts: Counter[tuple[Difficulty, str, str | None]] = Counter()
        for entry in unique_entries:
            target = entry_to_target.get(entry)
            if target is not None:
                target_counts[target] += 1

        if not target_counts:
            return FalseConnection(entries=list(entries), one_away=False)

        best_target, best_score = target_counts.most_common(1)[0]
        if best_score == game.n_entries:
            return TrueConnection(
                entries=list(entries),
                difficulty=best_target[0],
                description=best_target[1],
                explanation=best_target[2],
            )
        if best_score == game.n_entries - 1:
            return FalseConnection(entries=list(entries), one_away=True)
        return FalseConnection(entries=list(entries), one_away=False)

    def check_repeat(
        self,
        game_state: GameState,
        connection_turn_submission: ConnectionTurnSubmission,
    ) -> bool:
        submitted_set = set(connection_turn_submission.entries)
        for false_connection in game_state.false_connections:
            if submitted_set == set(false_connection.entries):
                return True
        return False

    def build_evaluated_turn(
        self,
        game: Game,
        game_state: GameState,
        connection_turn_submission: ConnectionTurnSubmission,
    ) -> ConnectionTurn:
        invalid_length = self.check_invalid_length(game, connection_turn_submission)
        invalid_entry = self.check_invalid_entry(game_state, connection_turn_submission)
        invalid_uniqueness = self.check_invalid_uniqueness(connection_turn_submission)
        repeat = self.check_repeat(game_state, connection_turn_submission)

        match = False
        difficulty: Difficulty | None = None
        description: str | None = None
        explanation: str | None = None
        one_away = False

        if not (invalid_length or invalid_entry or invalid_uniqueness or repeat):
            connection = self.check_match(game, connection_turn_submission)
            if isinstance(connection, TrueConnection):
                match = True
                difficulty = connection.difficulty
                description = connection.description
                explanation = connection.explanation
            else:
                one_away = connection.one_away

        return ConnectionTurn(
            player_id=game_state.player_id,
            game_id=game_state.game_id,
            entries=list(connection_turn_submission.entries),
            turn_number=game_state.turn_count,
            match=match,
            difficulty=difficulty,
            description=description,
            explanation=explanation,
            one_away=one_away,
            repeat=repeat,
            invalid_length=invalid_length,
            invalid_entry=invalid_entry,
            invalid_uniqueness=invalid_uniqueness,
        )

    async def evaluate_turn(
        self,
        game: Game,
        game_state: GameState,
        connection_turn_submission: ConnectionTurnSubmission,
    ) -> ConnectionTurn:
        turn = self.build_evaluated_turn(game, game_state, connection_turn_submission)
        if not _is_invalid_or_repeat(turn):
            await turn.to_db(self.async_db_client, self.async_limiter)
        return turn

    async def load_from_db(
        self, game_state_id: GameStateID
    ) -> tuple[Player, Game, GameState | None]:
        player = await Player.from_db(
            self.async_db_client, self.async_limiter, game_state_id.player_id
        )
        game = await Game.from_db(
            self.async_db_client, self.async_limiter, game_state_id.game_id
        )
        try:
            game_state = await GameState.from_db(
                self.async_db_client,
                self.async_limiter,
                game_state_id.player_id,
                game_state_id.game_id,
            )
        except DocumentNotFoundError:
            game_state = None
        return player, game, game_state

    async def load_or_start_game(self, game_state_id: GameStateID) -> GameState:
        player, game, game_state = await self.load_from_db(game_state_id)
        if game_state is None:
            game_state = _build_initial_game_state(player.player_id, game)
            try:
                await game_state.create_in_db(self.async_db_client, self.async_limiter)
            except AlreadyExists:
                game_state = await GameState.from_db(
                    self.async_db_client,
                    self.async_limiter,
                    player.player_id,
                    game.game_id,
                )
        return game_state

    async def _submit_turn_transactional(
        self,
        game: Game,
        connection_turn_submission: ConnectionTurnSubmission,
    ) -> GameState:
        player_ref = self.async_db_client.collection("players").document(
            connection_turn_submission.player_id
        )
        game_state_ref = player_ref.collection("games").document(
            connection_turn_submission.game_id
        )

        @firestore.async_transactional
        async def _txn(transaction) -> GameState:
            player_snap = await player_ref.get(transaction=transaction)
            if not player_snap.exists:
                raise DocumentNotFoundError("Player record does not exist")
            try:
                player = Player.model_validate(player_snap.to_dict())
            except ValidationError as e:
                raise DocumentValidationError("Failed to validate player record") from e

            state_snap = await game_state_ref.get(transaction=transaction)
            if state_snap.exists:
                try:
                    game_state = GameState.model_validate(state_snap.to_dict())
                except ValidationError as e:
                    raise DocumentValidationError(
                        "Failed to validate game state record"
                    ) from e
            else:
                game_state = _build_initial_game_state(player.player_id, game)

            if game_state.won or game_state.lost:
                logger.info(
                    f"Ignoring turn submission for completed game {game_state.game_id}"
                )
                return game_state

            turn = self.build_evaluated_turn(
                game, game_state, connection_turn_submission
            )
            self.apply_turn_to_game_state(game_state, turn)
            self.apply_turn_to_player(player, game_state, turn)
            self.apply_game_end_to_player(player, game_state)

            if not _is_invalid_or_repeat(turn):
                turn_ref = game_state_ref.collection("turns").document(
                    str(turn.turn_number)
                )
                transaction.set(turn_ref, turn.model_dump(mode="json"), merge=True)

            transaction.set(
                game_state_ref, game_state.model_dump(mode="json"), merge=True
            )
            transaction.set(player_ref, player.model_dump(mode="json"), merge=True)
            return game_state

        transaction = self.async_db_client.transaction()
        try:
            async with self.async_limiter:
                return await _txn(transaction)
        except (DocumentNotFoundError, DocumentValidationError):
            raise
        except Exception as e:
            logger.error(f"Transactional turn submission failed: {e!r}")
            raise DatabaseError("Failed to submit turn") from e

    async def submit_turn(
        self,
        connection_turn_submission: ConnectionTurnSubmission,
    ) -> GameState:
        if self.async_db_client is not None and callable(
            getattr(self.async_db_client, "transaction", None)
        ):
            game = await Game.from_db(
                self.async_db_client,
                self.async_limiter,
                connection_turn_submission.game_id,
            )
            return await self._submit_turn_transactional(
                game, connection_turn_submission
            )

        player, game, game_state = await self.load_from_db(
            GameStateID(
                player_id=connection_turn_submission.player_id,
                game_id=connection_turn_submission.game_id,
            )
        )
        if game_state is None:
            game_state = await self.start_game(player, game)
        if game_state.won or game_state.lost:
            logger.info(
                f"Ignoring turn submission for completed game {game_state.game_id}"
            )
            return game_state
        turn = await self.evaluate_turn(game, game_state, connection_turn_submission)
        self.apply_turn_to_game_state(game_state, turn)
        self.apply_turn_to_player(player, game_state, turn)
        self.apply_game_end_to_player(player, game_state)
        await game_state.to_db(self.async_db_client, self.async_limiter)
        await player.to_db(self.async_db_client, self.async_limiter)
        return game_state
