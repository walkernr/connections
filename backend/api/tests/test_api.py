import json
import tempfile
import unittest
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from api.access_requests import AccessRequestManager
from api.auth import (
    CSRF_HEADER_NAME,
    PROD_CSRF_COOKIE_NAME,
    PROD_SESSION_COOKIE_NAME,
    AllowlistManager,
    GoogleIdentity,
    create_access_request_token,
    create_session_token,
    is_auth_required,
    is_secure_cookie_env,
    verify_access_request_token,
    verify_session_token,
)
from api.dependencies import get_current_player_id, require_admin, verify_csrf
from api.notifications import (
    _NoRedirectHandler,
    _send_webhook_sync,
    validate_webhook_url,
)
from api.rate_limit import ConcurrentUserGuard, SlidingWindowRateLimiter
from api.routers.admin import (
    AdminEmailAction,
    approve_access,
    deny_access,
    get_access_overview,
    remove_access,
)
from api.routers.auth import (
    AccessRequestPayload,
    GoogleLoginRequest,
    login_with_google,
    request_access,
)
from api.routers.game import browse_games, fetch_game
from api.routers.session import start, submit_turn
from api.webapp import build_csp_header, create_app
from fastapi import HTTPException, Response
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from google.api_core.exceptions import AlreadyExists
from google.cloud.firestore import ArrayRemove, ArrayUnion
from pydantic import ValidationError
from schemas.connection import TrueConnection
from schemas.exceptions import DocumentNotFoundError
from schemas.game import Game
from schemas.game_state import ConnectionTurnSubmission, GameState, GameStateID
from schemas.id import GameID
from schemas.timestamp import TimeStamp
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


class TestSessionTokensAndSecurityPrimitives(unittest.TestCase):
    def test_create_and_verify_session_token(self):
        token = create_session_token("Alice@Example.com ", TEST_SECRET, ttl_seconds=300)
        self.assertEqual(verify_session_token(token, TEST_SECRET), "alice@example.com")

    def test_tampered_expired_and_non_ascii_tokens_rejected_cleanly(self):
        token = create_session_token("alice@example.com", TEST_SECRET, ttl_seconds=300)
        self.assertIsNone(verify_session_token(token + "x", TEST_SECRET))
        self.assertIsNone(verify_session_token(token, "b" * 64))
        self.assertIsNone(verify_session_token("héllo.wörld", TEST_SECRET))
        self.assertIsNone(verify_access_request_token("req.héllo.wörld", TEST_SECRET))

        expired = create_session_token("alice@example.com", TEST_SECRET, ttl_seconds=-1)
        self.assertIsNone(verify_session_token(expired, TEST_SECRET))

    def test_access_request_token_cannot_be_used_as_session_token(self):
        req_tok = create_access_request_token(
            "NewUser@Example.com", "New User", TEST_SECRET, ttl_seconds=300
        )
        identity = verify_access_request_token(req_tok, TEST_SECRET)
        self.assertEqual(identity, GoogleIdentity("newuser@example.com", "New User"))
        self.assertIsNone(verify_session_token(req_tok, TEST_SECRET))

        sess_tok = create_session_token("alice@example.com", TEST_SECRET, ttl_seconds=300)
        self.assertIsNone(verify_access_request_token(sess_tok, TEST_SECRET))

    def test_fail_closed_auth_and_cookie_defaults(self):
        for env in ("gcp", "GCP", "production", "staging", "custom"):
            s = Settings(_env_file=None, DEPLOYMENT_ENV=env, GCLOUD_PROJECT="p")
            self.assertTrue(is_auth_required(s))
            self.assertTrue(is_secure_cookie_env(s))

        local = Settings(_env_file=None, DEPLOYMENT_ENV="local", GCLOUD_PROJECT="p")
        self.assertFalse(is_auth_required(local))
        self.assertFalse(is_secure_cookie_env(local))

    def test_game_id_blocks_path_traversal_and_fixed_width_timestamps(self):
        for bad in ("", "a/b", "../secret", "__name__", "has space", "bad\\id"):
            with self.assertRaises(ValidationError):
                GameID(game_id=bad)

        ts_zero = TimeStamp(timestamp=datetime(2026, 12, 10, 10, 0, 0, 0, tzinfo=UTC))
        ts_micro = TimeStamp(
            timestamp=datetime(2026, 12, 10, 10, 0, 0, 123456, tzinfo=UTC)
        )
        s_zero = ts_zero.model_dump(mode="json")["timestamp"]
        s_micro = ts_micro.model_dump(mode="json")["timestamp"]
        self.assertEqual(s_zero, "2026-12-10T10:00:00.000000Z")
        self.assertLess(s_zero, s_micro)


class TestApiAuth(unittest.IsolatedAsyncioTestCase):
    def _prod_settings(self) -> Settings:
        return Settings(
            _env_file=None,
            DEPLOYMENT_ENV="gcp",
            GCLOUD_PROJECT="test-project",
            GOOGLE_OAUTH_CLIENT_ID="test-client.apps.googleusercontent.com",
            SESSION_SECRET=TEST_SECRET,
            ALLOWED_HOSTS=["https://connections.example.com"],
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

    async def test_prod_mode_requires_valid_cookie_allowlist_and_unrevoked_session(self):
        settings = self._prod_settings()
        db = _InMemoryFirestore(["alice@example.com"])
        allowlist = AllowlistManager(db, async_db_limiter=None)
        valid_token = create_session_token(
            "alice@example.com", TEST_SECRET, ttl_seconds=300
        )
        blocked_token = create_session_token(
            "stranger@example.com", TEST_SECRET, ttl_seconds=300
        )

        with patch("api.dependencies.get_settings", return_value=settings):
            with self.assertRaises(HTTPException) as ctx:
                await get_current_player_id(
                    SimpleNamespace(cookies={}), allowlist_manager=allowlist
                )
            self.assertEqual(ctx.exception.status_code, 401)

            email = await get_current_player_id(
                SimpleNamespace(cookies={PROD_SESSION_COOKIE_NAME: valid_token}),
                allowlist_manager=allowlist,
            )
            self.assertEqual(email, "alice@example.com")

            # Revoking sessions immediately invalidates previously issued tokens
            await allowlist.revoke_user_sessions("alice@example.com")
            with self.assertRaises(HTTPException) as ctx:
                await get_current_player_id(
                    SimpleNamespace(cookies={PROD_SESSION_COOKIE_NAME: valid_token}),
                    allowlist_manager=allowlist,
                )
            self.assertEqual(ctx.exception.status_code, 401)

            with self.assertRaises(HTTPException) as ctx:
                await get_current_player_id(
                    SimpleNamespace(cookies={PROD_SESSION_COOKIE_NAME: blocked_token}),
                    allowlist_manager=allowlist,
                )
            self.assertEqual(ctx.exception.status_code, 403)

    def test_verify_csrf_in_prod_mode_uses_host_cookie_and_handles_non_ascii(self):
        settings = self._prod_settings()
        with patch("api.dependencies.get_settings", return_value=settings):
            verify_csrf(
                SimpleNamespace(
                    method="POST",
                    cookies={PROD_CSRF_COOKIE_NAME: "tok123"},
                    headers={CSRF_HEADER_NAME: "tok123"},
                )
            )
            for bad_headers in (
                {CSRF_HEADER_NAME: "wrong"},
                {CSRF_HEADER_NAME: "tök123"},
            ):
                with self.assertRaises(HTTPException) as ctx:
                    verify_csrf(
                        SimpleNamespace(
                            method="POST",
                            cookies={PROD_CSRF_COOKIE_NAME: "tok123"},
                            headers=bad_headers,
                        )
                    )
                self.assertEqual(ctx.exception.status_code, 403)

    async def test_google_login_sets_hardened_cookies_and_blocks_unauthorized(self):
        settings = self._prod_settings()
        allowlist = AllowlistManager(
            _FakeFirestore(["alice@example.com"]),
            async_db_limiter=None,
        )
        req_manager = AccessRequestManager(None, None)

        with (
            patch("api.routers.auth.get_settings", return_value=settings),
            patch(
                "api.routers.auth.verify_google_id_token",
                new=AsyncMock(
                    return_value=GoogleIdentity("alice@example.com", "Alice")
                ),
            ),
        ):
            resp = Response()
            result = await login_with_google(
                GoogleLoginRequest(credential="a.b.c"),
                response=resp,
                allowlist_manager=allowlist,
                access_request_manager=req_manager,
            )
            self.assertEqual(result.email, "alice@example.com")
            set_cookies = resp.headers.getlist("set-cookie")
            self.assertTrue(
                any(
                    PROD_SESSION_COOKIE_NAME in c and "HttpOnly" in c and "Secure" in c
                    for c in set_cookies
                )
            )
            self.assertTrue(
                any(
                    PROD_CSRF_COOKIE_NAME in c and "Secure" in c
                    for c in set_cookies
                )
            )

        with (
            patch("api.routers.auth.get_settings", return_value=settings),
            patch(
                "api.routers.auth.verify_google_id_token",
                new=AsyncMock(
                    return_value=GoogleIdentity("outsider@example.com", "Outsider")
                ),
            ),
        ):
            denied = await login_with_google(
                GoogleLoginRequest(credential="a.b.c"),
                response=Response(),
                allowlist_manager=allowlist,
                access_request_manager=req_manager,
            )
            self.assertIsInstance(denied, JSONResponse)
            self.assertEqual(denied.status_code, 403)
            body = json.loads(denied.body.decode("utf-8"))
            self.assertEqual(body["code"], "not_allowlisted")
            self.assertEqual(body["email"], "outsider@example.com")
            self.assertTrue(body["request_token"].startswith("req."))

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

    async def test_fetch_game_blocks_premature_solution_and_masks_creator(self):
        in_progress = GameState(
            player_id="alice@example.com",
            game_id="g1",
            remaining_entries=["A", "B", "C", "D"],
            won=False,
            lost=False,
        )
        finished = GameState(
            player_id="alice@example.com",
            game_id="g1",
            remaining_entries=[],
            won=True,
            lost=False,
        )
        sample_game = Game(
            player_id="creator@example.com",
            game_id="g1",
            true_connections=[
                TrueConnection(
                    difficulty="STRAIGHTFORWARD",
                    description="D1",
                    entries=["A", "B", "C", "D"],
                )
            ],
        )

        # Unstarted -> 403
        with (
            patch(
                "schemas.game_state.GameState.from_db",
                new=AsyncMock(side_effect=DocumentNotFoundError("not started")),
            ),
            self.assertRaises(HTTPException) as ctx,
        ):
            await fetch_game(
                GameID(game_id="g1"),
                player_id="alice@example.com",
                async_db_client=None,
                async_db_limiter=None,
            )
        self.assertEqual(ctx.exception.status_code, 403)

        # In progress -> 403
        with (
            patch(
                "schemas.game_state.GameState.from_db",
                new=AsyncMock(return_value=in_progress),
            ),
            self.assertRaises(HTTPException) as ctx,
        ):
            await fetch_game(
                GameID(game_id="g1"),
                player_id="alice@example.com",
                async_db_client=None,
                async_db_limiter=None,
            )
        self.assertEqual(ctx.exception.status_code, 403)

        # Completed -> 200 with masked creator email
        with (
            patch(
                "schemas.game_state.GameState.from_db",
                new=AsyncMock(return_value=finished),
            ),
            patch(
                "schemas.game.Game.from_db",
                new=AsyncMock(return_value=sample_game),
            ),
        ):
            result = await fetch_game(
                GameID(game_id="g1"),
                player_id="alice@example.com",
                async_db_client=None,
                async_db_limiter=None,
            )
        self.assertEqual(result.player_id, "creator")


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

    async def test_browse_games_cursor_pagination_masked_creator_and_invalid_cursor(self):
        games = [
            self._sample_game_dict("g1", "2026-12-01T10:00:00.000000Z"),
            self._sample_game_dict("g2", "2026-12-02T10:00:00.000000Z"),
            self._sample_game_dict("g3", "2026-12-03T10:00:00.000000Z"),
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
        self.assertEqual(page1.games[0].player_id, "alice")
        self.assertTrue(page1.has_more)
        self.assertEqual(page1.next_cursor, "2026-12-02T10:00:00.000000Z")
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

        with self.assertRaises(HTTPException) as ctx:
            await browse_games(
                limit=2,
                cursor="not-a-timestamp",
                player_id="alice@example.com",
                async_db_client=db,
                async_db_limiter=limiter,
            )
        self.assertEqual(ctx.exception.status_code, 400)


class TestCspBuilderAndHttpIntegration(unittest.TestCase):
    def test_build_csp_header_hashes_inline_scripts_and_enforces_directives(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            html_path = Path(tmpdir) / "index.html"
            html_path.write_text(
                "<!doctype html><html><body>"
                '<script src="/_app/entry.js"></script>'
                '<script>{__sveltekit_abc = {base: ""};}</script>'
                "</body></html>",
                encoding="utf-8",
            )
            csp = build_csp_header(html_path, secure=True)
            script_src = next(
                part.strip()
                for part in csp.split(";")
                if part.strip().startswith("script-src")
            )
            self.assertIn("'sha256-", script_src)
            self.assertNotIn("'unsafe-inline'", script_src)
            self.assertIn("https://accounts.google.com/gsi/client", script_src)
            self.assertIn("form-action 'self'", csp)
            self.assertIn("upgrade-insecure-requests", csp)

    def test_fastapi_middleware_healthz_prod_docs_body_limit_and_spa_404(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            static_dir = Path(tmpdir)
            (static_dir / "index.html").write_text(
                "<!doctype html><html><body>SPA</body></html>", encoding="utf-8"
            )
            immutable_dir = static_dir / "_app" / "immutable"
            immutable_dir.mkdir(parents=True)
            (immutable_dir / "chunk.js").write_text("console.log(1);", encoding="utf-8")

            prod_settings = Settings(
                _env_file=None,
                DEPLOYMENT_ENV="gcp",
                GCLOUD_PROJECT="test-project",
                GOOGLE_OAUTH_CLIENT_ID="test-client.apps.googleusercontent.com",
                SESSION_SECRET=TEST_SECRET,
                ALLOWED_HOSTS=["https://connections.example.com"],
                STATIC_DIR=str(static_dir),
                MAX_REQUEST_BODY_BYTES=4096,
            )

            with patch("api.webapp.get_settings", return_value=prod_settings):
                test_app = create_app()

            # Test HTTP endpoints without invoking GCP startup lifespan
            client = TestClient(test_app, raise_server_exceptions=False)

            health = client.get("/healthz")
            self.assertEqual(health.status_code, 200)
            self.assertEqual(health.json(), {"status": "ok"})
            self.assertEqual(health.headers.get("x-frame-options"), "DENY")
            self.assertIn(
                "max-age=31536000",
                health.headers.get("strict-transport-security", ""),
            )
            self.assertEqual(
                health.headers.get("cross-origin-opener-policy"),
                "same-origin-allow-popups",
            )

            # OpenAPI/docs disabled in production (SPA fallback serves HTML, never OpenAPI JSON)
            self.assertNotEqual(
                client.get("/openapi.json").headers.get("content-type", ""),
                "application/json",
            )

            # Missing immutable chunk returns 404 (not 200 HTML)
            self.assertEqual(client.get("/_app/immutable/missing.js").status_code, 404)

            # Present immutable chunk gets long-lived immutable caching
            chunk = client.get("/_app/immutable/chunk.js")
            self.assertEqual(chunk.status_code, 200)
            self.assertIn("immutable", chunk.headers.get("cache-control", ""))

            # Direct /index.html gets no-cache
            idx = client.get("/index.html")
            self.assertEqual(idx.status_code, 200)
            self.assertEqual(idx.headers.get("cache-control"), "no-cache")

            # Oversized /api/* POST returns 413 with security headers
            big = client.post(
                "/api/auth/google",
                content="x" * 5000,
                headers={"Content-Type": "application/json"},
            )
            self.assertEqual(big.status_code, 413)
            self.assertEqual(big.headers.get("x-content-type-options"), "nosniff")


class _InMemoryDocRef:
    def __init__(self, store: dict[str, dict], doc_id: str):
        self._store = store
        self._doc_id = doc_id

    async def get(self):
        if self._doc_id in self._store:
            return _FakeDoc(True, self._store[self._doc_id])
        return _FakeDoc(False, None)

    async def create(self, data: dict):
        if self._doc_id in self._store:
            raise AlreadyExists("Document already exists")
        self._store[self._doc_id] = dict(data)

    async def set(self, data: dict, merge: bool = False):
        current = dict(self._store.get(self._doc_id, {})) if merge else {}
        for k, v in data.items():
            if isinstance(v, ArrayUnion):
                existing = list(current.get(k, []))
                for item in v.values:
                    if item not in existing:
                        existing.append(item)
                current[k] = existing
            elif isinstance(v, ArrayRemove):
                existing = list(current.get(k, []))
                current[k] = [item for item in existing if item not in v.values]
            elif isinstance(v, dict) and isinstance(current.get(k), dict) and merge:
                merged = dict(current[k])
                merged.update(v)
                current[k] = merged
            else:
                current[k] = v
        self._store[self._doc_id] = current


class _InMemoryCollection:
    def __init__(self, store: dict[str, dict]):
        self._store = store
        self._filter_status: str | None = None
        self._limit: int | None = None

    def document(self, doc_id: str):
        return _InMemoryDocRef(self._store, doc_id)

    def where(self, *, filter=None):
        clone = _InMemoryCollection(self._store)
        if filter is not None and getattr(filter, "field_path", None) == "status":
            clone._filter_status = filter.value
        return clone

    def limit(self, count: int):
        self._limit = count
        return self

    async def stream(self):
        items = list(self._store.values())
        if self._filter_status is not None:
            items = [i for i in items if i.get("status") == self._filter_status]
        if self._limit is not None:
            items = items[: self._limit]
        for item in items:
            yield _FakeDoc(True, item)


class _InMemoryFirestore:
    def __init__(self, allowed_emails: list[str] | None = None):
        self.collections: dict[str, dict[str, dict]] = {
            "config": {"auth": {"allowed_emails": list(allowed_emails or [])}},
            "access_requests": {},
        }

    def collection(self, name: str):
        self.collections.setdefault(name, {})
        return _InMemoryCollection(self.collections[name])


class TestAccessRequestsAndAdmin(unittest.IsolatedAsyncioTestCase):
    def _prod_settings(self) -> Settings:
        return Settings(
            _env_file=None,
            DEPLOYMENT_ENV="gcp",
            GCLOUD_PROJECT="test-project",
            GOOGLE_OAUTH_CLIENT_ID="test-client.apps.googleusercontent.com",
            SESSION_SECRET=TEST_SECRET,
            ALLOWED_HOSTS=["https://connections.example.com"],
            ALLOWED_USERS=["owner@example.com"],
            ADMIN_EMAILS=["owner@example.com"],
            ACCESS_REQUEST_WEBHOOK_URL="https://ntfy.example.com/test-connections-topic",
        )

    async def test_request_access_idempotency_and_admin_lifecycle(self):
        settings = self._prod_settings()
        db = _InMemoryFirestore(allowed_emails=["owner@example.com", "friend@example.com"])
        allowlist = AllowlistManager(
            db, async_db_limiter=None, bootstrap_emails=["owner@example.com"]
        )
        req_manager = AccessRequestManager(db, async_db_limiter=None)

        with patch("api.routers.auth.get_settings", return_value=settings):
            with self.assertRaises(HTTPException) as ctx:
                await request_access(
                    AccessRequestPayload(request_token="req.forged.token", note="hi"),
                    allowlist_manager=allowlist,
                    access_request_manager=req_manager,
                )
            self.assertEqual(ctx.exception.status_code, 401)

        req_tok = create_access_request_token(
            "alex@example.com", "Alex", TEST_SECRET, ttl_seconds=300
        )
        mock_notify = AsyncMock(return_value=True)
        with (
            patch("api.routers.auth.get_settings", return_value=settings),
            patch("api.routers.auth.send_access_request_notification", new=mock_notify),
        ):
            res1 = await request_access(
                AccessRequestPayload(request_token=req_tok, note="Hey, it's Alex!\n"),
                allowlist_manager=allowlist,
                access_request_manager=req_manager,
            )
            self.assertEqual(res1.status, "pending")
            self.assertFalse(res1.already_requested)

            res2 = await request_access(
                AccessRequestPayload(request_token=req_tok, note="Spam retry"),
                allowlist_manager=allowlist,
                access_request_manager=req_manager,
            )
            self.assertEqual(res2.status, "pending")
            self.assertTrue(res2.already_requested)
            self.assertEqual(mock_notify.await_count, 1)

        with patch("api.dependencies.get_settings", return_value=settings):
            with self.assertRaises(HTTPException) as ctx:
                await require_admin(player_id="friend@example.com")
            self.assertEqual(ctx.exception.status_code, 403)

            admin = await require_admin(player_id="owner@example.com")
            self.assertEqual(admin, "owner@example.com")

        with patch("api.routers.admin.get_settings", return_value=settings):
            overview = await get_access_overview(
                _="owner@example.com",
                allowlist_manager=allowlist,
                access_request_manager=req_manager,
            )
            self.assertEqual([r.email for r in overview.pending_requests], ["alex@example.com"])
            self.assertEqual(overview.pending_requests[0].note, "Hey, it's Alex!")

            await approve_access(
                AdminEmailAction(email="alex@example.com"),
                admin_email="owner@example.com",
                _=None,
                allowlist_manager=allowlist,
                access_request_manager=req_manager,
            )
            self.assertTrue(await allowlist.is_allowed("alex@example.com"))

            with self.assertRaises(HTTPException) as ctx:
                await remove_access(
                    AdminEmailAction(email="owner@example.com"),
                    admin_email="owner@example.com",
                    _=None,
                    allowlist_manager=allowlist,
                )
            self.assertEqual(ctx.exception.status_code, 400)

            await remove_access(
                AdminEmailAction(email="alex@example.com"),
                admin_email="owner@example.com",
                _=None,
                allowlist_manager=allowlist,
            )
            self.assertFalse(await allowlist.is_allowed("alex@example.com"))

            bob_tok = create_access_request_token("bob@example.com", "Bob", TEST_SECRET)
            with patch("api.routers.auth.get_settings", return_value=settings):
                await request_access(
                    AccessRequestPayload(request_token=bob_tok, note=""),
                    allowlist_manager=allowlist,
                    access_request_manager=req_manager,
                )
            await deny_access(
                AdminEmailAction(email="bob@example.com"),
                admin_email="owner@example.com",
                _=None,
                access_request_manager=req_manager,
            )
            bob_doc = await req_manager.get_request("bob@example.com")
            self.assertEqual(bob_doc["status"], "denied")


class TestWebhookSafetyAndRateLimiting(unittest.IsolatedAsyncioTestCase):
    def test_validate_webhook_url_blocks_ssrf_cgnat_creds_ports_and_redirects(self):
        self.assertIsNone(validate_webhook_url(""))
        self.assertIsNone(validate_webhook_url("http://ntfy.sh/topic"))
        self.assertIsNone(validate_webhook_url("https://localhost/topic"))
        self.assertIsNone(validate_webhook_url("https://127.0.0.1/topic"))
        self.assertIsNone(validate_webhook_url("https://169.254.169.254/latest/meta-data"))
        self.assertIsNone(validate_webhook_url("https://10.0.0.1/topic"))
        self.assertIsNone(validate_webhook_url("https://100.64.0.1/topic"))
        self.assertIsNone(validate_webhook_url("https://metadata.google.internal/computeMetadata"))
        self.assertIsNone(validate_webhook_url("https://localhost./topic"))
        self.assertIsNone(validate_webhook_url("https://metadata.google.internal./computeMetadata"))
        self.assertIsNone(validate_webhook_url("https://[::127.0.0.1]/topic"))
        self.assertIsNone(validate_webhook_url("https://[::ffff:0:127.0.0.1]/topic"))
        self.assertIsNone(validate_webhook_url("https://[::ffff:0:0:127.0.0.1]/topic"))
        self.assertIsNone(validate_webhook_url("https://[fec0::1]/topic"))
        self.assertIsNone(validate_webhook_url("https://192.88.99.1/topic"))
        self.assertIsNone(validate_webhook_url("https://[64:ff9b::1]/topic"))
        self.assertIsNone(validate_webhook_url("https://[2606::1%25eth0]/topic"))
        self.assertIsNone(validate_webhook_url("https://user:pass@ntfy.sh/topic"))
        self.assertIsNone(validate_webhook_url("https://ntfy.sh:8443/topic"))

        with patch(
            "api.notifications.socket.getaddrinfo",
            return_value=[(2, 1, 6, "", ("93.184.216.34", 443))],
        ):
            self.assertEqual(
                validate_webhook_url("https://ntfy.sh/my-secret-topic"),
                ("https://ntfy.sh/my-secret-topic", "ntfy.sh"),
            )

        with patch(
            "api.notifications.socket.getaddrinfo",
            return_value=[(2, 1, 6, "", ("169.254.169.254", 443))],
        ):
            self.assertIsNone(validate_webhook_url("https://evil.example.com/hook"))

        # Verify redirect handler refuses 302 redirects
        handler = _NoRedirectHandler()
        req = urllib.request.Request("https://ntfy.sh/topic", method="POST")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            handler.redirect_request(req, None, 302, "Found", {}, "http://169.254.169.254/")
        self.assertEqual(ctx.exception.code, 302)

    def test_discord_payload_disables_mentions_and_never_sends_bearer_token(self):
        captured: dict = {}

        class _FakeResp:
            status = 204

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def _fake_open(req, pinned_ip: str, timeout: float = 5.0):
            captured["headers"] = dict(req.header_items())
            captured["body"] = json.loads(req.data.decode("utf-8"))
            captured["pinned_ip"] = pinned_ip
            return _FakeResp()

        with (
            patch(
                "api.notifications.socket.getaddrinfo",
                return_value=[(2, 1, 6, "", ("162.159.135.232", 443))],
            ),
            patch("api.notifications._open_webhook_request", side_effect=_fake_open),
        ):
            ok = _send_webhook_sync(
                "https://discord.com/api/webhooks/123/secret",
                "tk_should_not_be_sent",
                email="user@example.com",
                name="@everyone",
                note="hi",
                app_url="https://connections.example.com",
            )
        self.assertTrue(ok)
        self.assertEqual(captured["body"]["allowed_mentions"], {"parse": []})
        self.assertNotIn("Authorization", captured["headers"])
        self.assertEqual(captured["pinned_ip"], "162.159.135.232")

    async def test_rate_limiter_and_concurrent_user_guard(self):
        rl = SlidingWindowRateLimiter(max_requests=2, window_seconds=60.0)
        self.assertEqual(rl.check("1.2.3.4")[0], True)
        self.assertEqual(rl.check("1.2.3.4")[0], True)
        allowed, retry_after = rl.check("1.2.3.4")
        self.assertFalse(allowed)
        self.assertGreaterEqual(retry_after, 1)

        guard = ConcurrentUserGuard(max_concurrent=1)
        self.assertTrue(await guard.try_acquire("alice"))
        self.assertFalse(await guard.try_acquire("alice"))
        await guard.release("alice")
        self.assertTrue(await guard.try_acquire("alice"))


if __name__ == "__main__":
    unittest.main()
