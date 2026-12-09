from __future__ import annotations

import logging

from aiolimiter import AsyncLimiter
from google.cloud.firestore import AsyncClient
from schemas.connection import FalseConnection, TrueConnection
from schemas.game import Game
from schemas.game_state import (
    ConnectionTurn,
    ConnectionTurnSubmission,
    GameState,
    GameStateID,
)
from schemas.player import Player

logger = logging.getLogger(__name__)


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
            game_state = await GameState.from_db(
                self.async_db_client, self.async_limiter, player.player_id, game.game_id
            )
        except Exception:
            game_state = GameState(
                player_id=player.player_id,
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
                remaining_entries=[
                    entry
                    for connection in game.true_connections
                    for entry in connection.entries
                ],
            )
            await game_state.to_db(self.async_db_client, self.async_limiter)
        return game_state

    async def game_turn_state_update(
        self, game_state: GameState, connection_turn: ConnectionTurn
    ) -> None:
        game_state.turn_count += 1
        if connection_turn.match:
            game_state.guess_history.append(list(connection_turn.entries))
            game_state.true_connections.append(
                TrueConnection(
                    entries=connection_turn.entries,
                    difficulty=connection_turn.difficulty,
                    description=connection_turn.description,
                    explanation=connection_turn.explanation,
                )
            )
            game_state.remaining_entries = list(
                set(game_state.remaining_entries) - set(connection_turn.entries)
            )
            if len(game_state.remaining_entries) == 0:
                game_state.won = True
        else:
            if not (
                connection_turn.repeat
                or connection_turn.invalid_length
                or connection_turn.invalid_entry
                or connection_turn.invalid_uniqueness
            ):
                game_state.guess_history.append(list(connection_turn.entries))
                game_state.mistakes += 1
                game_state.false_connections.append(
                    FalseConnection(
                        entries=connection_turn.entries,
                        one_away=connection_turn.one_away,
                    )
                )
            if game_state.mistakes >= game_state.max_mistakes:
                game_state.lost = True
        await game_state.to_db(self.async_db_client, self.async_limiter)

    async def game_turn_player_update(
        self, player: Player, game_state: GameState, connection_turn: ConnectionTurn
    ) -> None:
        player.submissions += 1
        if connection_turn.match:
            player.correct_submissions += 1
            if len(game_state.true_connections) == 1:
                setattr(
                    player,
                    f"{connection_turn.difficulty.lower()}_first",
                    getattr(
                        player,
                        f"{connection_turn.difficulty.lower()}_first",
                    )
                    + 1,
                )
        else:
            if connection_turn.invalid_length or connection_turn.invalid_entry:
                player.invalid_submissions += 1
            elif connection_turn.repeat:
                player.repeat_submissions += 1
            elif connection_turn.one_away:
                player.one_away_submissions += 1
            else:
                player.incorrect_submissions += 1
        await player.to_db(self.async_db_client, self.async_limiter)

    async def game_player_update(self, player: Player, game_state: GameState) -> None:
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
        if game_state.lost:
            player.games_played += 1
            player.games_lost += 1
            if game_state.mistakes == 4:
                player.four_mistakes += 1
        await player.to_db(self.async_db_client, self.async_limiter)

    def get_entry_to_difficulty_description(
        self, game: Game
    ) -> dict[str, tuple[str, str, str | None]]:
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
        return any(
            entry not in game_state.remaining_entries
            for entry in connection_turn_submission.entries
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
        best_score = 0
        best_target = None
        entry_to_difficulty_description = self.get_entry_to_difficulty_description(game)
        for u in connection_turn_submission.entries:
            target = entry_to_difficulty_description.get(u)
            score = sum(
                [
                    entry_to_difficulty_description.get(v) == target
                    for v in connection_turn_submission.entries
                ]
            )
            if score > best_score:
                best_score = score
                best_target = target
        if best_score == game.n_entries:
            return TrueConnection(
                entries=connection_turn_submission.entries,
                difficulty=best_target[0],
                description=best_target[1],
                explanation=best_target[2],
            )
        elif best_score == game.n_entries - 1:
            return FalseConnection(
                entries=connection_turn_submission.entries, one_away=True
            )
        else:
            return FalseConnection(
                entries=connection_turn_submission.entries, one_away=False
            )

    def check_repeat(
        self,
        game_state: GameState,
        connection_turn_submission: ConnectionTurnSubmission,
    ) -> bool:
        for false_connection in game_state.false_connections:
            if set(connection_turn_submission.entries) == set(false_connection.entries):
                return True
        return False

    async def evaluate_turn(
        self,
        game: Game,
        game_state: GameState,
        connection_turn_submission: ConnectionTurnSubmission,
    ) -> ConnectionTurn:
        invalid_length = self.check_invalid_length(game, connection_turn_submission)
        invalid_entry = self.check_invalid_entry(game_state, connection_turn_submission)
        invalid_uniqueness = self.check_invalid_uniqueness(connection_turn_submission)
        repeat = self.check_repeat(game_state, connection_turn_submission)
        connection = self.check_match(game, connection_turn_submission)
        if isinstance(connection, TrueConnection):
            match = True
            difficulty = connection.difficulty
            description = connection.description
            explanation = connection.explanation
            one_away = False
        else:
            match = False
            difficulty = None
            description = None
            explanation = None
            one_away = connection.one_away
        turn = ConnectionTurn(
            player_id=game_state.player_id,
            game_id=game_state.game_id,
            entries=connection_turn_submission.entries,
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
        except Exception:
            game_state = None
        return player, game, game_state

    async def get_game_turn(
        self, game_state_id: GameStateID, turn_number: int
    ) -> ConnectionTurn:
        return await ConnectionTurn.from_db(
            self.async_db_client,
            self.async_limiter,
            game_state_id.player_id,
            game_state_id.game_id,
            turn_number,
        )

    async def load_or_start_game(self, game_state_id: GameStateID) -> GameState:
        player, game, game_state = await self.load_from_db(game_state_id)
        if game_state is None:
            game_state = await self.start_game(player, game)
        return game_state

    async def submit_turn(
        self,
        connection_turn_submission: ConnectionTurnSubmission,
    ) -> GameState:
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
                f"Ignoring turn submission for completed game {game_state.game_id} (player {game_state.player_id})"
            )
            return game_state
        turn = await self.evaluate_turn(game, game_state, connection_turn_submission)
        await self.game_turn_state_update(game_state, turn)
        await self.game_turn_player_update(player, game_state, turn)
        await self.game_player_update(player, game_state)
        return game_state
