import unittest
from unittest.mock import AsyncMock, patch

from schemas.connection import TrueConnection
from schemas.game import Game
from schemas.game_state import ConnectionTurnSubmission, GameState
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

    async def test_guess_history_and_completed_game_guard(self):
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
            # 1. Incorrect one-away guess
            await self.session.submit_turn(
                ConnectionTurnSubmission(
                    player_id="alice",
                    game_id="game-123",
                    entries=["HAIL", "RAIN", "SLEET", "BUCKS"],
                )
            )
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


if __name__ == "__main__":
    unittest.main()
