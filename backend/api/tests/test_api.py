import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from api.access_requests import AccessRequestManager
from api.auth import (
    CSRF_COOKIE_NAME,
    CSRF_HEADER_NAME,
    PROD_SESSION_COOKIE_NAME,
    AllowlistManager,
    GoogleIdentity,
    create_access_request_token,
    create_session_token,
    verify_access_request_token,
    verify_session_token,
)
from api.dependencies import get_current_player_id, require_admin, verify_csrf
from api.notifications import validate_webhook_url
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
from api.routers.game import browse_games
from api.routers.session import start, submit_turn
from api.webapp import build_csp_header
from fastapi import HTTPException, Response
from fastapi.responses import JSONResponse
from google.cloud.firestore import ArrayRemove, ArrayUnion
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

    def test_access_request_token_cannot_be_used_as_session_token(self):
        req_tok = create_access_request_token(
            "NewUser@Example.com", "New User", TEST_SECRET, ttl_seconds=300
        )
        # Valid as an access-request token
        identity = verify_access_request_token(req_tok, TEST_SECRET)
        self.assertEqual(identity, GoogleIdentity("newuser@example.com", "New User"))
        # Strictly rejected as a session token
        self.assertIsNone(verify_session_token(req_tok, TEST_SECRET))

        # Session token strictly rejected as an access-request token
        sess_tok = create_session_token("alice@example.com", TEST_SECRET, ttl_seconds=300)
        self.assertIsNone(verify_access_request_token(sess_tok, TEST_SECRET))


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
                GoogleLoginRequest(credential="fake-jwt"),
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
            self.assertTrue(any(CSRF_COOKIE_NAME in c for c in set_cookies))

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
                GoogleLoginRequest(credential="fake-jwt"),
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


class _InMemoryDocRef:
    def __init__(self, store: dict[str, dict], doc_id: str):
        self._store = store
        self._doc_id = doc_id

    async def get(self):
        if self._doc_id in self._store:
            return _FakeDoc(True, self._store[self._doc_id])
        return _FakeDoc(False, None)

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
            ALLOWED_USERS=["owner@example.com"],
            ADMIN_EMAILS=["owner@example.com"],
            ACCESS_REQUEST_WEBHOOK_URL="https://ntfy.sh/test-connections-topic",
        )

    async def test_request_access_idempotency_and_admin_lifecycle(self):
        settings = self._prod_settings()
        db = _InMemoryFirestore(allowed_emails=["owner@example.com", "friend@example.com"])
        allowlist = AllowlistManager(
            db, async_db_limiter=None, bootstrap_emails=["owner@example.com"]
        )
        req_manager = AccessRequestManager(db, async_db_limiter=None)

        # 1. Forged request token rejected with 401
        with patch("api.routers.auth.get_settings", return_value=settings):
            with self.assertRaises(HTTPException) as ctx:
                await request_access(
                    AccessRequestPayload(request_token="req.forged.token", note="hi"),
                    allowlist_manager=allowlist,
                    access_request_manager=req_manager,
                )
            self.assertEqual(ctx.exception.status_code, 401)

        # 2. Valid request token creates request and sends ntfy notification once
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

            # Duplicate request must be idempotent and NOT re-trigger webhook
            res2 = await request_access(
                AccessRequestPayload(request_token=req_tok, note="Spam retry"),
                allowlist_manager=allowlist,
                access_request_manager=req_manager,
            )
            self.assertEqual(res2.status, "pending")
            self.assertTrue(res2.already_requested)
            self.assertEqual(mock_notify.await_count, 1)

        # 3. Non-admin allowlisted user is blocked from admin endpoints
        with patch("api.dependencies.get_settings", return_value=settings):
            with self.assertRaises(HTTPException) as ctx:
                await require_admin(player_id="friend@example.com")
            self.assertEqual(ctx.exception.status_code, 403)

            admin = await require_admin(player_id="owner@example.com")
            self.assertEqual(admin, "owner@example.com")

        # 4. Admin lists pending requests and approves Alex -> allowlist immediately updated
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

            # 5. Admin cannot remove owner/admin account (self-lockout guard)
            with self.assertRaises(HTTPException) as ctx:
                await remove_access(
                    AdminEmailAction(email="owner@example.com"),
                    admin_email="owner@example.com",
                    _=None,
                    allowlist_manager=allowlist,
                )
            self.assertEqual(ctx.exception.status_code, 400)

            # 6. Admin can remove a regular user and access is revoked immediately
            await remove_access(
                AdminEmailAction(email="alex@example.com"),
                admin_email="owner@example.com",
                _=None,
                allowlist_manager=allowlist,
            )
            self.assertFalse(await allowlist.is_allowed("alex@example.com"))

            # 7. Admin can deny a pending request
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


class TestWebhookSafety(unittest.TestCase):
    def test_validate_webhook_url_blocks_ssrf_and_non_https(self):
        self.assertIsNone(validate_webhook_url(""))
        self.assertIsNone(validate_webhook_url("http://ntfy.sh/topic"))
        self.assertIsNone(validate_webhook_url("https://localhost/topic"))
        self.assertIsNone(validate_webhook_url("https://127.0.0.1/topic"))
        self.assertIsNone(validate_webhook_url("https://169.254.169.254/latest/meta-data"))
        self.assertIsNone(validate_webhook_url("https://10.0.0.1/topic"))
        self.assertIsNone(validate_webhook_url("https://metadata.google.internal/computeMetadata"))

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


if __name__ == "__main__":
    unittest.main()
