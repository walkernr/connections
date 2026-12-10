import unittest
from unittest.mock import AsyncMock, patch

from schemas.connection import TrueConnection
from schemas.exceptions import DatabaseError, DocumentNotFoundError
from schemas.game import Game
from schemas.game_state import ConnectionTurnSubmission, GameState, GameStateID
from schemas.player import Player
from session.session import Session


def _build_game() -> Game:
    return Game(
        player_id="alice",
        game_id="game-123",
        creation_tries=1,
        true_connections=[
            TrueConnection(
                difficulty="STRAIGHTFORWARD",
                description="WET WEATHER",
                explanation="All four are forms of precipitation.",
                entries=["HAIL", "RAIN", "SLEET", "SNOW"],
            ),
            TrueConnection(
                difficulty="CHALLENGING",
                description="NBA TEAMS",
                entries=["BUCKS", "HEAT", "JAZZ", "NETS"],
            ),
            TrueConnection(
                difficulty="SUBTLE",
                description="KEYBOARD KEYS",
                entries=["OPTION", "RETURN", "SHIFT", "TAB"],
            ),
            TrueConnection(
                difficulty="TRICKY",
                description="PALINDROMES",
                entries=["KAYAK", "LEVEL", "MOM", "RACECAR"],
            ),
        ],
    )


def _build_game_state(game: Game) -> GameState:
    return GameState(
        player_id="alice",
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
            entry for conn in game.true_connections for entry in conn.entries
        ],
    )


class TestSession(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = Session(async_db_client=None, async_limiter=None)
        self.game = _build_game()
        self.game_state = _build_game_state(self.game)
        self.player = Player(player_id="alice")

    def test_check_match_exact_one_away_and_miss(self):
        exact = self.session.check_match(
            self.game,
            ConnectionTurnSubmission(
                player_id="alice",
                game_id="game-123",
                entries=["HAIL", "RAIN", "SLEET", "SNOW"],
            ),
        )
        self.assertIsInstance(exact, TrueConnection)
        self.assertEqual(exact.difficulty.value, "STRAIGHTFORWARD")
        self.assertEqual(exact.explanation, "All four are forms of precipitation.")

        one_away = self.session.check_match(
            self.game,
            ConnectionTurnSubmission(
                player_id="alice",
                game_id="game-123",
                entries=["HAIL", "RAIN", "SLEET", "BUCKS"],
            ),
        )
        self.assertTrue(one_away.one_away)

        miss = self.session.check_match(
            self.game,
            ConnectionTurnSubmission(
                player_id="alice",
                game_id="game-123",
                entries=["HAIL", "BUCKS", "SHIFT", "KAYAK"],
            ),
        )
        self.assertFalse(miss.one_away)

    async def test_invalid_submissions_cannot_cheat_or_crash(self):
        mock_turn_to_db = AsyncMock()
        mock_state_to_db = AsyncMock()
        mock_player_to_db = AsyncMock()
        with (
            patch.object(
                self.session,
                "load_from_db",
                new=AsyncMock(return_value=(self.player, self.game, self.game_state)),
            ),
            patch("schemas.game_state.ConnectionTurn.to_db", new=mock_turn_to_db),
            patch("schemas.game_state.GameState.to_db", new=mock_state_to_db),
            patch("schemas.player.Player.to_db", new=mock_player_to_db),
        ):
            # 1. Duplicate-entry exploit attempt (["HAIL"] * 4) must NOT match
            await self.session.submit_turn(
                ConnectionTurnSubmission(
                    player_id="alice",
                    game_id="game-123",
                    entries=["HAIL", "HAIL", "HAIL", "HAIL"],
                )
            )
            self.assertEqual(len(self.game_state.true_connections), 0)
            self.assertEqual(len(self.game_state.remaining_entries), 16)
            self.assertEqual(self.player.invalid_submissions, 1)
            self.assertEqual(self.player.correct_submissions, 0)

            # 2. Four unknown entries must NOT crash with TypeError or match
            await self.session.submit_turn(
                ConnectionTurnSubmission(
                    player_id="alice",
                    game_id="game-123",
                    entries=["FOO", "BAR", "BAZ", "QUX"],
                )
            )
            self.assertEqual(len(self.game_state.true_connections), 0)
            self.assertEqual(self.player.invalid_submissions, 2)

            # 3. Extra-length submission (5 words) must NOT match or drop 5th word
            await self.session.submit_turn(
                ConnectionTurnSubmission(
                    player_id="alice",
                    game_id="game-123",
                    entries=["HAIL", "RAIN", "SLEET", "SNOW", "BUCKS"],
                )
            )
            self.assertEqual(len(self.game_state.true_connections), 0)
            self.assertIn("BUCKS", self.game_state.remaining_entries)
            self.assertEqual(self.player.invalid_submissions, 3)

            # 4. Short submission (3 matching words) must NOT leak one_away=True
            short_turn = self.session.build_evaluated_turn(
                self.game,
                self.game_state,
                ConnectionTurnSubmission(
                    player_id="alice",
                    game_id="game-123",
                    entries=["HAIL", "RAIN", "SLEET"],
                ),
            )
            self.assertTrue(short_turn.invalid_length)
            self.assertFalse(short_turn.one_away)
            self.assertFalse(short_turn.match)

            # Invalid turns should not spam turns/{n} writes
            self.assertEqual(mock_turn_to_db.await_count, 0)

            # 5. Solve group 1 cleanly, then re-submitting it must NOT count as a second match
            await self.session.submit_turn(
                ConnectionTurnSubmission(
                    player_id="alice",
                    game_id="game-123",
                    entries=["HAIL", "RAIN", "SLEET", "SNOW"],
                )
            )
            self.assertEqual(len(self.game_state.true_connections), 1)
            self.assertEqual(self.player.correct_submissions, 1)

            await self.session.submit_turn(
                ConnectionTurnSubmission(
                    player_id="alice",
                    game_id="game-123",
                    entries=["HAIL", "RAIN", "SLEET", "SNOW"],
                )
            )
            self.assertEqual(len(self.game_state.true_connections), 1)
            self.assertEqual(self.player.correct_submissions, 1)
            self.assertEqual(self.player.invalid_submissions, 4)

    async def test_guess_history_win_and_completed_game_guard(self):
        mock_player_to_db = AsyncMock()
        with (
            patch.object(
                self.session,
                "load_from_db",
                new=AsyncMock(return_value=(self.player, self.game, self.game_state)),
            ),
            patch("schemas.game_state.ConnectionTurn.to_db", new=AsyncMock()),
            patch("schemas.game_state.GameState.to_db", new=AsyncMock()),
            patch("schemas.player.Player.to_db", new=mock_player_to_db),
        ):
            # 1. Incorrect one-away guess -> exactly ONE player.to_db() write
            await self.session.submit_turn(
                ConnectionTurnSubmission(
                    player_id="alice",
                    game_id="game-123",
                    entries=["HAIL", "RAIN", "SLEET", "BUCKS"],
                )
            )
            self.assertEqual(mock_player_to_db.await_count, 1)
            self.assertEqual(self.game_state.mistakes, 1)
            self.assertEqual(len(self.game_state.guess_history), 1)
            self.assertEqual(self.player.one_away_submissions, 1)

            # 2. Repeat guess does not add mistake or guess_history entry
            await self.session.submit_turn(
                ConnectionTurnSubmission(
                    player_id="alice",
                    game_id="game-123",
                    entries=["BUCKS", "SLEET", "RAIN", "HAIL"],
                )
            )
            self.assertEqual(self.game_state.mistakes, 1)
            self.assertEqual(len(self.game_state.guess_history), 1)
            self.assertEqual(self.player.repeat_submissions, 1)

            # 3. Solve all 4 connections -> win
            for conn in self.game.true_connections:
                await self.session.submit_turn(
                    ConnectionTurnSubmission(
                        player_id="alice",
                        game_id="game-123",
                        entries=conn.entries,
                    )
                )

            self.assertTrue(self.game_state.won)
            self.assertFalse(self.game_state.lost)
            self.assertEqual(
                self.game_state.true_connections[0].explanation,
                "All four are forms of precipitation.",
            )
            self.assertIsNone(self.game_state.true_connections[1].explanation)
            self.assertEqual(len(self.game_state.guess_history), 5)
            self.assertEqual(self.player.games_won, 1)
            self.assertEqual(self.player.one_mistake, 1)
            self.assertEqual(self.player.straightforward_first, 1)
            submissions_after_win = self.player.submissions

            # 4. Submitting again after win must be a no-op
            await self.session.submit_turn(
                ConnectionTurnSubmission(
                    player_id="alice",
                    game_id="game-123",
                    entries=["HAIL", "RAIN", "SLEET", "SNOW"],
                )
            )
            self.assertEqual(self.player.games_won, 1)
            self.assertEqual(self.player.submissions, submissions_after_win)
            self.assertEqual(len(self.game_state.guess_history), 5)

    async def test_losing_game_updates_stats_and_blocks_further_turns(self):
        wrong_guesses = [
            ["HAIL", "BUCKS", "OPTION", "KAYAK"],
            ["RAIN", "HEAT", "RETURN", "LEVEL"],
            ["SLEET", "JAZZ", "SHIFT", "MOM"],
            ["SNOW", "NETS", "TAB", "RACECAR"],
        ]
        with (
            patch.object(
                self.session,
                "load_from_db",
                new=AsyncMock(return_value=(self.player, self.game, self.game_state)),
            ),
            patch("schemas.game_state.ConnectionTurn.to_db", new=AsyncMock()),
            patch("schemas.game_state.GameState.to_db", new=AsyncMock()),
            patch("schemas.player.Player.to_db", new=AsyncMock()),
        ):
            for guess in wrong_guesses:
                await self.session.submit_turn(
                    ConnectionTurnSubmission(
                        player_id="alice",
                        game_id="game-123",
                        entries=guess,
                    )
                )
            self.assertTrue(self.game_state.lost)
            self.assertFalse(self.game_state.won)
            self.assertEqual(self.game_state.mistakes, 4)
            self.assertEqual(self.player.games_played, 1)
            self.assertEqual(self.player.games_lost, 1)
            self.assertEqual(self.player.four_mistakes, 1)
            self.assertEqual(self.player.incorrect_submissions, 4)

            # Submitting after loss is a no-op
            await self.session.submit_turn(
                ConnectionTurnSubmission(
                    player_id="alice",
                    game_id="game-123",
                    entries=["HAIL", "RAIN", "SLEET", "SNOW"],
                )
            )
            self.assertEqual(self.player.games_lost, 1)
            self.assertEqual(self.player.submissions, 4)

    async def test_load_from_db_only_swallows_not_found_not_database_errors(self):
        with (
            patch("schemas.player.Player.from_db", new=AsyncMock(return_value=self.player)),
            patch("schemas.game.Game.from_db", new=AsyncMock(return_value=self.game)),
            patch(
                "schemas.game_state.GameState.from_db",
                new=AsyncMock(side_effect=DocumentNotFoundError("missing")),
            ),
        ):
            _, _, state = await self.session.load_from_db(
                GameStateID(player_id="alice", game_id="game-123")
            )
            self.assertIsNone(state)

        with (
            patch("schemas.player.Player.from_db", new=AsyncMock(return_value=self.player)),
            patch("schemas.game.Game.from_db", new=AsyncMock(return_value=self.game)),
            patch(
                "schemas.game_state.GameState.from_db",
                new=AsyncMock(side_effect=DatabaseError("transient rpc error")),
            ),
            self.assertRaises(DatabaseError),
        ):
            await self.session.load_from_db(
                GameStateID(player_id="alice", game_id="game-123")
            )


if __name__ == "__main__":
    unittest.main()
