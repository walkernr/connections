import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from api.auth import (
    CSRF_COOKIE_NAME,
    CSRF_HEADER_NAME,
    PROD_SESSION_COOKIE_NAME,
    AllowlistManager,
    create_session_token,
    verify_session_token,
)
from api.dependencies import get_current_player_id, verify_csrf
from api.routers.auth import GoogleLoginRequest, login_with_google
from api.routers.game import browse_games
from api.routers.session import start, submit_turn
from api.webapp import build_csp_header
from fastapi import HTTPException, Response
from schemas.connection import TrueConnection
from schemas.game import Game
from schemas.game_state import ConnectionTurnSubmission, GameState, GameStateID
from settings.settings import Settings

TEST_SECRET = "a" * 64


class _FakeDoc:
    def __init__(self, exists: bool, data: dict | None = None):
        self.exists = exists
        self._data = data or {}

    def to_dict(self) -> dict:
        return dict(self._data)


class _FakeFirestore:
    def __init__(self, allowed_emails: list[str] | None = None, exists: bool = True):
        self._allowed = allowed_emails or []
        self._exists = exists

    def collection(self, _name: str):
        return self

    def document(self, _name: str):
        return self

    async def get(self):
        return _FakeDoc(self._exists, {"allowed_emails": self._allowed})


class TestSessionTokens(unittest.TestCase):
    def test_create_and_verify_session_token(self):
        token = create_session_token("Alice@Example.com ", TEST_SECRET, ttl_seconds=300)
        self.assertEqual(verify_session_token(token, TEST_SECRET), "alice@example.com")

    def test_tampered_or_expired_token_rejected(self):
        token = create_session_token("alice@example.com", TEST_SECRET, ttl_seconds=300)
        self.assertIsNone(verify_session_token(token + "x", TEST_SECRET))
        self.assertIsNone(verify_session_token(token, "b" * 64))

        expired = create_session_token("alice@example.com", TEST_SECRET, ttl_seconds=-1)
        self.assertIsNone(verify_session_token(expired, TEST_SECRET))


class TestApiAuth(unittest.IsolatedAsyncioTestCase):
    def _prod_settings(self) -> Settings:
        return Settings(
            _env_file=None,
            DEPLOYMENT_ENV="gcp",
            GCLOUD_PROJECT="test-project",
            GOOGLE_OAUTH_CLIENT_ID="test-client.apps.googleusercontent.com",
            SESSION_SECRET=TEST_SECRET,
        )

    def _local_settings(self) -> Settings:
        return Settings(
            _env_file=None,
            DEPLOYMENT_ENV="local",
            GCLOUD_PROJECT="test-project",
        )

    async def test_local_mode_falls_back_to_local_player(self):
        req = SimpleNamespace(cookies={})
        allowlist = AllowlistManager(None, None)
        with patch(
            "api.dependencies.get_settings", return_value=self._local_settings()
        ):
            player_id = await get_current_player_id(req, allowlist_manager=allowlist)
        self.assertEqual(player_id, "local-player")

    async def test_prod_mode_requires_valid_cookie_and_allowlist(self):
        settings = self._prod_settings()
        allowlist = AllowlistManager(
            _FakeFirestore(["alice@example.com"]),
            async_db_limiter=None,
        )
        valid_token = create_session_token(
            "alice@example.com", TEST_SECRET, ttl_seconds=300
        )
        blocked_token = create_session_token(
            "stranger@example.com", TEST_SECRET, ttl_seconds=300
        )

        with patch("api.dependencies.get_settings", return_value=settings):
            # Missing cookie -> 401
            with self.assertRaises(HTTPException) as ctx:
                await get_current_player_id(
                    SimpleNamespace(cookies={}), allowlist_manager=allowlist
                )
            self.assertEqual(ctx.exception.status_code, 401)

            # Valid cookie + allowlisted -> succeeds
            email = await get_current_player_id(
                SimpleNamespace(cookies={PROD_SESSION_COOKIE_NAME: valid_token}),
                allowlist_manager=allowlist,
            )
            self.assertEqual(email, "alice@example.com")

            # Valid cookie + NOT allowlisted -> 403 fail closed
            with self.assertRaises(HTTPException) as ctx:
                await get_current_player_id(
                    SimpleNamespace(cookies={PROD_SESSION_COOKIE_NAME: blocked_token}),
                    allowlist_manager=allowlist,
                )
            self.assertEqual(ctx.exception.status_code, 403)

    def test_verify_csrf_in_prod_mode(self):
        settings = self._prod_settings()
        with patch("api.dependencies.get_settings", return_value=settings):
            # Valid double-submit token passes
            verify_csrf(
                SimpleNamespace(
                    method="POST",
                    cookies={CSRF_COOKIE_NAME: "tok123"},
                    headers={CSRF_HEADER_NAME: "tok123"},
                )
            )
            # Mismatched header fails with 403
            with self.assertRaises(HTTPException) as ctx:
                verify_csrf(
                    SimpleNamespace(
                        method="POST",
                        cookies={CSRF_COOKIE_NAME: "tok123"},
                        headers={CSRF_HEADER_NAME: "wrong"},
                    )
                )
            self.assertEqual(ctx.exception.status_code, 403)

    async def test_google_login_sets_hardened_cookies_and_blocks_unauthorized(self):
        settings = self._prod_settings()
        allowlist = AllowlistManager(
            _FakeFirestore(["alice@example.com"]),
            async_db_limiter=None,
        )

        with (
            patch("api.routers.auth.get_settings", return_value=settings),
            patch(
                "api.routers.auth.verify_google_id_token",
                new=AsyncMock(return_value="alice@example.com"),
            ),
        ):
            resp = Response()
            result = await login_with_google(
                GoogleLoginRequest(credential="fake-jwt"),
                response=resp,
                allowlist_manager=allowlist,
            )
            self.assertEqual(result.email, "alice@example.com")
            set_cookies = resp.headers.getlist("set-cookie")
            self.assertTrue(
                any(
                    PROD_SESSION_COOKIE_NAME in c and "HttpOnly" in c and "Secure" in c
                    for c in set_cookies
                )
            )
            self.assertTrue(any(CSRF_COOKIE_NAME in c for c in set_cookies))

        with (
            patch("api.routers.auth.get_settings", return_value=settings),
            patch(
                "api.routers.auth.verify_google_id_token",
                new=AsyncMock(return_value="outsider@example.com"),
            ),
        ):
            with self.assertRaises(HTTPException) as ctx:
                await login_with_google(
                    GoogleLoginRequest(credential="fake-jwt"),
                    response=Response(),
                    allowlist_manager=allowlist,
                )
            self.assertEqual(ctx.exception.status_code, 403)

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


class _NoopLimiter:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


class _FakeDocRef:
    def __init__(self, doc_id: str):
        self.id = doc_id


class _FakePaginatedFirestore:
    def __init__(self, games: list[dict], states: dict[str, dict]):
        self._games = games
        self._states = states
        self._cursor: str | None = None
        self._limit: int | None = None
        self.get_all_requested_ids: list[list[str]] = []

    def collection(self, name: str):
        if name == "games":
            return _FakeGamesQuery(self)
        return self

    def document(self, doc_id: str):
        if doc_id in ("alice@example.com",):
            return self
        return _FakeDocRef(doc_id)

    async def get_all(self, refs):
        self.get_all_requested_ids.append([r.id for r in refs])
        for ref in refs:
            if ref.id in self._states:
                yield _FakeDoc(True, self._states[ref.id])
            else:
                yield _FakeDoc(False, None)


class _FakeGamesQuery:
    def __init__(self, db: _FakePaginatedFirestore):
        self._db = db
        self._cursor: str | None = None
        self._limit: int | None = None

    def document(self, doc_id: str):
        return _FakeDocRef(doc_id)

    def order_by(self, _field: str, direction=None):
        return self

    def start_after(self, doc_fields: dict):
        self._cursor = doc_fields["timestamp"]
        return self

    def limit(self, count: int):
        self._limit = count
        return self

    async def stream(self):
        ordered = sorted(self._db._games, key=lambda g: g["timestamp"], reverse=True)
        if self._cursor is not None:
            ordered = [g for g in ordered if g["timestamp"] < self._cursor]
        if self._limit is not None:
            ordered = ordered[: self._limit]
        for g in ordered:
            yield _FakeDoc(True, g)


class TestBrowsePagination(unittest.IsolatedAsyncioTestCase):
    def _sample_game_dict(self, game_id: str, ts: str) -> dict:
        g = Game(
            player_id="alice@example.com",
            game_id=game_id,
            creation_tries=1,
            true_connections=[
                TrueConnection(
                    difficulty="STRAIGHTFORWARD",
                    description="D1",
                    entries=["A", "B", "C", "D"],
                )
            ],
        ).model_dump(mode="json")
        g["timestamp"] = ts
        return g

    async def test_browse_games_cursor_pagination_and_batched_states(self):
        games = [
            self._sample_game_dict("g1", "2026-12-01T10:00:00+00:00"),
            self._sample_game_dict("g2", "2026-12-02T10:00:00+00:00"),
            self._sample_game_dict("g3", "2026-12-03T10:00:00+00:00"),
        ]
        state_g3 = GameState(
            player_id="alice@example.com",
            game_id="g3",
            creation_tries=1,
            remaining_entries=[],
            won=True,
        ).model_dump(mode="json")

        db = _FakePaginatedFirestore(games=games, states={"g3": state_g3})
        limiter = _NoopLimiter()

        page1 = await browse_games(
            limit=2,
            cursor=None,
            player_id="alice@example.com",
            async_db_client=db,
            async_db_limiter=limiter,
        )
        self.assertEqual([g.game_id for g in page1.games], ["g3", "g2"])
        self.assertTrue(page1.has_more)
        self.assertEqual(page1.next_cursor, "2026-12-02T10:00:00+00:00")
        self.assertTrue(page1.games[0].progress.won)
        self.assertFalse(page1.games[1].progress.started)
        self.assertEqual(db.get_all_requested_ids[0], ["g3", "g2"])

        page2 = await browse_games(
            limit=2,
            cursor=page1.next_cursor,
            player_id="alice@example.com",
            async_db_client=db,
            async_db_limiter=limiter,
        )
        self.assertEqual([g.game_id for g in page2.games], ["g1"])
        self.assertFalse(page2.has_more)
        self.assertIsNone(page2.next_cursor)
        self.assertEqual(db.get_all_requested_ids[1], ["g1"])


class TestCspBuilder(unittest.TestCase):
    def test_build_csp_header_hashes_inline_scripts_without_unsafe_inline(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            html_path = Path(tmpdir) / "index.html"
            html_path.write_text(
                "<!doctype html><html><body>"
                '<script src="/_app/entry.js"></script>'
                '<script>{__sveltekit_abc = {base: ""};}</script>'
                "</body></html>",
                encoding="utf-8",
            )
            csp = build_csp_header(html_path)
            script_src = next(
                part.strip()
                for part in csp.split(";")
                if part.strip().startswith("script-src")
            )
            self.assertIn("'sha256-", script_src)
            self.assertNotIn("'unsafe-inline'", script_src)
            self.assertIn("https://accounts.google.com/gsi/client", script_src)


if __name__ == "__main__":
    unittest.main()
