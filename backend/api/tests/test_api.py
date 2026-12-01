import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from api.dependencies import get_current_player_id
from api.routers.session import start, submit_turn
from schemas.game_state import ConnectionTurnSubmission, GameStateID


class TestApiAuth(unittest.IsolatedAsyncioTestCase):
    def test_get_current_player_id_with_iap_header(self):
        req = SimpleNamespace(
            headers={
                "x-goog-authenticated-user-email": "accounts.google.com:alice@example.com"
            }
        )
        self.assertEqual(get_current_player_id(req), "alice@example.com")

    def test_get_current_player_id_fallback(self):
        req = SimpleNamespace(headers={})
        self.assertEqual(get_current_player_id(req), "local-player")

    async def test_session_routes_override_payload_player_id(self):
        mock_session = SimpleNamespace(
            load_or_start_game=AsyncMock(return_value="ok"),
            submit_turn=AsyncMock(return_value="ok"),
        )
        spoofed_start = GameStateID(player_id="victim@example.com", game_id="g1")
        await start(
            payload=spoofed_start,
            player_id="alice@example.com",
            session=mock_session,
        )
        called_payload = mock_session.load_or_start_game.call_args.args[0]
        self.assertEqual(called_payload.player_id, "alice@example.com")

        spoofed_submit = ConnectionTurnSubmission(
            player_id="victim@example.com",
            game_id="g1",
            entries=["A", "B", "C", "D"],
        )
        await submit_turn(
            payload=spoofed_submit,
            player_id="alice@example.com",
            session=mock_session,
        )
        called_submit = mock_session.submit_turn.call_args.args[0]
        self.assertEqual(called_submit.player_id, "alice@example.com")


if __name__ == "__main__":
    unittest.main()
