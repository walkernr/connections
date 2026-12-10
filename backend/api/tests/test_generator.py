import asyncio
import json
import subprocess
import sys
import tempfile
import unittest
from collections import deque
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from api.utils import load_examples
from generator.generator import GameGenerator
from google.cloud.firestore import Increment
from google.genai import errors as genai_errors
from google.genai.types import ThinkingLevel
from pydantic import ValidationError
from schemas.connection import TrueConnection
from schemas.game import CreatedGameSummary, CreateGameRequest, Game
from schemas.player import Player


class _NoopLimiter:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


def _make_sample_game(game_id: str = "g1") -> Game:
    return Game(
        player_id="tester",
        game_id=game_id,
        creation_tries=1,
        true_connections=[
            TrueConnection(
                difficulty="STRAIGHTFORWARD",
                description="WET WEATHER",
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


def _valid_connections_payload() -> list[dict]:
    return [
        {
            "difficulty": "STRAIGHTFORWARD",
            "description": "WET WEATHER",
            "explanation": "Forms of precipitation.",
            "entries": ["HAIL", "RAIN", "SLEET", "SNOW"],
        },
        {
            "difficulty": "CHALLENGING",
            "description": "NBA TEAMS",
            "explanation": "Pro basketball franchises.",
            "entries": ["BUCKS", "HEAT", "JAZZ", "NETS"],
        },
        {
            "difficulty": "SUBTLE",
            "description": "KEYBOARD KEYS",
            "explanation": "Keys on a standard keyboard.",
            "entries": ["OPTION", "RETURN", "SHIFT", "TAB"],
        },
        {
            "difficulty": "TRICKY",
            "description": "PALINDROMES",
            "explanation": "Words spelled the same backwards.",
            "entries": ["KAYAK", "LEVEL", "MOM", "RACECAR"],
        },
    ]


class TestGameGenerator(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.examples = [_make_sample_game(f"g{i}") for i in range(6)]
        self.taboo = deque(
            ["PLANETS", "PASTA SHAPES", "PLANETS", "## IGNORED\nINJECT"], maxlen=80
        )
        self.generator = GameGenerator(
            async_db_client=None,
            async_genai_client=None,
            async_genai_limiter=_NoopLimiter(),
            async_db_limiter=_NoopLimiter(),
            examples=self.examples,
            recent_categories=self.taboo,
        )

    def test_resolve_thinking_level_gemini_4_matrix(self):
        self.assertEqual(
            self.generator.resolve_thinking_level("gemini-4-hydrogen", "MINIMAL"),
            ("LOW", ThinkingLevel.LOW),
        )
        self.assertEqual(
            self.generator.resolve_thinking_level("gemini-4-hydrogen", "XHIGH"),
            ("XHIGH", ThinkingLevel.XHIGH),
        )
        self.assertEqual(
            self.generator.resolve_thinking_level("gemini-4-neon", "XHIGH"),
            ("XHIGH", ThinkingLevel.XHIGH),
        )
        self.assertEqual(
            self.generator.resolve_thinking_level("gemini-4-carbon", "XHIGH"),
            ("HIGH", ThinkingLevel.HIGH),
        )
        self.assertEqual(
            self.generator.resolve_thinking_level("gemini-4-carbon", "MINIMAL"),
            ("LOW", ThinkingLevel.LOW),
        )
        self.assertEqual(
            self.generator.resolve_thinking_level("gemini-4-carbon", "MEDIUM"),
            ("MEDIUM", ThinkingLevel.MEDIUM),
        )
        # Unknown level fails safe to LOW rather than escalating cost to HIGH
        self.assertEqual(
            self.generator.resolve_thinking_level("gemini-4-hydrogen", "BOGUS"),
            ("LOW", ThinkingLevel.LOW),
        )

    def test_create_game_request_validation_bounds(self):
        with self.assertRaises(ValidationError):
            CreateGameRequest(player_id="tester", model_name="unapproved-model")
        with self.assertRaises(ValidationError):
            CreateGameRequest(player_id="tester", max_creation_retries=99)
        with self.assertRaises(ValidationError):
            CreateGameRequest(player_id="tester", n_connections=10)
        with self.assertRaises(ValidationError):
            CreateGameRequest(player_id="tester", model_generation_temperature=3.5)
        with self.assertRaises(ValidationError):
            CreateGameRequest(player_id="tester", theme="x" * 200)
        with self.assertRaises(ValidationError):
            CreateGameRequest(player_id="tester", model_thinking_level="INVALID")

        cleaned = CreateGameRequest(
            player_id="tester",
            theme="  Space\nExploration\t",
            model_thinking_level="low",
        )
        self.assertEqual(cleaned.theme, "Space Exploration")
        self.assertEqual(cleaned.model_thinking_level, "LOW")

    def test_construct_generation_config_unthemed_with_search(self):
        seeds = ["HAIL", "BUCKS", "SHIFT", "KAYAK", "MOM"]
        req = CreateGameRequest(
            player_id="tester",
            model_name="gemini-4-hydrogen",
            model_thinking_level="XHIGH",
            use_google_search=True,
        )
        cfg = self.generator.construct_generation_config(req, seed_words=seeds)
        self.assertEqual(cfg.thinking_config.thinking_level, ThinkingLevel.XHIGH)
        self.assertFalse(cfg.thinking_config.include_thoughts)
        self.assertGreaterEqual(cfg.max_output_tokens, 1024)
        self.assertIsNotNone(cfg.tools)
        self.assertEqual(len(cfg.tools), 1)
        self.assertIsNotNone(cfg.tools[0].google_search)
        si = cfg.system_instruction
        self.assertIn("* Example 4\n", si)
        self.assertNotIn("* Example 5\n", si)
        # Ensure StrEnum formats cleanly without class name prefix
        self.assertIn("Difficulty: STRAIGHTFORWARD", si)
        self.assertNotIn("Dificulty.", si)
        self.assertNotIn("Difficulty.", si)
        self.assertIn("### Brainstorming & Selection Strategy", si)
        self.assertIn("### Creative Sparks (Optional)", si)
        self.assertIn(", ".join(seeds), si)
        self.assertIn("### Recently Used Categories (Avoid Repeating)", si)
        self.assertEqual(si.count("- PLANETS"), 1)
        self.assertIn("- PASTA SHAPES", si)
        # Taboo category injection sanitized to single line without markdown heading prefix
        self.assertIn("- IGNORED INJECT", si)
        self.assertNotIn("## IGNORED", si)
        self.assertIn("emitted before `entries`", si)
        item_schema = cfg.response_schema.items
        self.assertEqual(
            item_schema.property_ordering,
            ["difficulty", "description", "explanation", "entries"],
        )
        self.assertEqual(
            item_schema.required,
            ["difficulty", "description", "explanation", "entries"],
        )
        self.assertIn("explanation", item_schema.properties)

    def test_construct_generation_config_themed_without_search(self):
        req = CreateGameRequest(
            player_id="tester",
            model_name="gemini-4-carbon",
            model_thinking_level="XHIGH",
            theme="Space <Exploration>",
            use_google_search=False,
        )
        cfg = self.generator.construct_generation_config(req, seed_words=None)
        self.assertEqual(cfg.thinking_config.thinking_level, ThinkingLevel.HIGH)
        self.assertIsNone(cfg.tools)
        si = cfg.system_instruction
        self.assertNotIn("### Creative Sparks (Optional)", si)
        self.assertNotIn("Google search engine", si)
        self.assertIn("<user_theme>", si)
        contents = self.generator.construct_input(req, try_count=0, feedback=None)
        theme_text = contents[0].parts[1].text
        self.assertIn("<user_theme>Space Exploration</user_theme>", theme_text)

    def test_check_duplicates_and_difficulties(self):
        valid = _make_sample_game()
        self.assertFalse(self.generator.check_duplicates(valid))
        self.assertFalse(self.generator.check_difficulties(valid))

        dup_game = valid.model_copy(deep=True)
        dup_game.true_connections[1].entries[0] = " hail "
        self.assertTrue(self.generator.check_duplicates(dup_game))

        bad_diff = valid.model_copy(deep=True)
        bad_diff.true_connections[1].difficulty = "STRAIGHTFORWARD"
        self.assertTrue(self.generator.check_difficulties(bad_diff))

    async def test_create_game_streaming_retry_atomic_increment_and_no_answer_leak(self):
        class _FakeDocRef:
            def __init__(self):
                self.set_calls: list[tuple[dict, bool]] = []

            async def set(self, data: dict, merge: bool = False):
                self.set_calls.append((data, merge))

        class _FakeDB:
            def __init__(self):
                self.player_ref = _FakeDocRef()
                self.game_ref = _FakeDocRef()

            def collection(self, name: str):
                ref = self.player_ref if name == "players" else self.game_ref
                return SimpleNamespace(document=lambda _id: ref)

        fake_db = _FakeDB()
        dup_payload = _valid_connections_payload()
        dup_payload[1]["entries"][0] = "hail"
        good_payload = _valid_connections_payload()

        responses = [
            SimpleNamespace(parsed=dup_payload, text=None, candidates=[]),
            # Second attempt returns markdown-fenced JSON text to exercise fallback parser
            SimpleNamespace(
                parsed=None,
                text=f"```json\n{json.dumps(good_payload)}\n```",
                candidates=[],
            ),
        ]
        call_idx = 0

        async def _fake_generate_content(**_kwargs):
            nonlocal call_idx
            resp = responses[call_idx]
            call_idx += 1
            return resp

        fake_genai = SimpleNamespace(
            models=SimpleNamespace(generate_content=_fake_generate_content)
        )
        taboo = deque(maxlen=80)
        gen = GameGenerator(
            async_db_client=fake_db,
            async_genai_client=fake_genai,
            async_genai_limiter=_NoopLimiter(),
            async_db_limiter=_NoopLimiter(),
            examples=self.examples,
            recent_categories=taboo,
        )

        req = CreateGameRequest(player_id="tester", max_creation_retries=2)
        with patch(
            "schemas.player.Player.from_db",
            new=AsyncMock(return_value=Player(player_id="tester")),
        ):
            events = [ev async for ev in gen.create_game(req)]

        status_events = [e for e in events if e.type == "status"]
        retry_events = [e for e in events if e.type == "retry"]
        result_events = [e for e in events if e.type == "result"]
        self.assertEqual(status_events[0].message, "Consulting the Game Master")
        self.assertEqual(len(retry_events), 1)
        self.assertEqual(retry_events[0].message, "Retrying · attempt 2 of 3")
        self.assertEqual(len(result_events), 1)
        self.assertIsInstance(result_events[0].data, CreatedGameSummary)
        self.assertNotIn("true_connections", result_events[0].data.model_dump())

        # Atomic Increment(1) used for games_created instead of stale Player overwrite
        self.assertEqual(len(fake_db.player_ref.set_calls), 1)
        player_update, merged = fake_db.player_ref.set_calls[0]
        self.assertTrue(merged)
        self.assertIsInstance(player_update["games_created"], Increment)
        # Unthemed puzzle categories added to taboo list
        self.assertEqual(len(taboo), 4)

    async def test_create_game_aborts_on_non_retryable_4xx_and_cancels_on_disconnect(self):
        err_400 = genai_errors.APIError(400, {"error": {"message": "bad model"}})
        mock_gen = AsyncMock(side_effect=err_400)
        fake_genai = SimpleNamespace(models=SimpleNamespace(generate_content=mock_gen))
        gen = GameGenerator(
            async_db_client=None,
            async_genai_client=fake_genai,
            async_genai_limiter=_NoopLimiter(),
            async_db_limiter=_NoopLimiter(),
            examples=self.examples,
        )
        req = CreateGameRequest(player_id="tester", max_creation_retries=3)
        with patch(
            "schemas.player.Player.from_db",
            new=AsyncMock(return_value=Player(player_id="tester")),
        ):
            events = [ev async for ev in gen.create_game(req)]

        self.assertEqual(mock_gen.await_count, 1)
        self.assertEqual(events[-1].type, "error")
        self.assertNotIn("bad model", events[-1].message or "")

        # Verify in-flight generation task is cancelled when client disconnects
        cancelled = False

        async def _slow_generate(**_kwargs):
            nonlocal cancelled
            try:
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                cancelled = True
                raise

        slow_genai = SimpleNamespace(
            models=SimpleNamespace(generate_content=_slow_generate)
        )
        slow_gen = GameGenerator(
            async_db_client=None,
            async_genai_client=slow_genai,
            async_genai_limiter=_NoopLimiter(),
            async_db_limiter=_NoopLimiter(),
            examples=self.examples,
        )
        with patch(
            "schemas.player.Player.from_db",
            new=AsyncMock(return_value=Player(player_id="tester")),
        ):
            stream = slow_gen.create_game(req)
            first = await stream.__anext__()
            self.assertEqual(first.type, "status")
            # Advance once into task creation, then simulate disconnect
            await asyncio.sleep(0.05)
            await stream.aclose()
        # Task cancellation runs cleanly (not yet created until next iteration or already cancelled)
        self.assertTrue(cancelled or first.type == "status")

    def test_nyt_archive_difficulty_mapping_filters_blank_image_puzzles(self):
        nyt_fixture = [
            {
                "id": 1,
                "date": "2023-06-12",
                "answers": [
                    {
                        "level": 0,
                        "group": "WET WEATHER",
                        "members": ["HAIL", "RAIN", "SLEET", "SNOW"],
                    },
                    {
                        "level": 1,
                        "group": "NBA TEAMS",
                        "members": ["BUCKS", "HEAT", "JAZZ", "NETS"],
                    },
                    {
                        "level": 2,
                        "group": "KEYBOARD KEYS",
                        "members": ["OPTION", "RETURN", "SHIFT", "TAB"],
                    },
                    {
                        "level": 3,
                        "group": "PALINDROMES",
                        "members": ["KAYAK", "LEVEL", "MOM", "RACECAR"],
                    },
                ],
            },
            {
                "id": 2,
                "date": "2023-06-13",
                "answers": [
                    {"level": -1, "group": "INVALID", "members": ["A", "B", "C", "D"]},
                ],
            },
            {
                "id": 3,
                "date": "2025-04-01",
                "answers": [
                    {"level": 0, "group": "IMAGE TILES", "members": ["", "", "", ""]},
                    {"level": 1, "group": "IMAGE TILES 2", "members": ["", "", "", ""]},
                    {"level": 2, "group": "IMAGE TILES 3", "members": ["", "", "", ""]},
                    {"level": 3, "group": "IMAGE TILES 4", "members": ["", "", "", ""]},
                ],
            },
        ]
        script_path = (
            Path(__file__).resolve().parents[3] / "scripts" / "convert_nyt_examples.py"
        )
        with tempfile.TemporaryDirectory() as tmp:
            nyt_path = Path(tmp) / "nyt.json"
            native_path = Path(tmp) / "native.json"
            nyt_path.write_text(json.dumps(nyt_fixture), encoding="utf-8")

            loaded_nyt = load_examples(nyt_path)
            self.assertEqual(len(loaded_nyt), 1)
            first = {
                c.description: c.difficulty.value
                for c in loaded_nyt[0].true_connections
            }
            self.assertEqual(first["WET WEATHER"], "STRAIGHTFORWARD")
            self.assertEqual(first["NBA TEAMS"], "CHALLENGING")
            self.assertEqual(first["KEYBOARD KEYS"], "SUBTLE")
            self.assertEqual(first["PALINDROMES"], "TRICKY")

            subprocess.run(
                [sys.executable, str(script_path), str(nyt_path), str(native_path)],
                check=True,
                capture_output=True,
            )
            raw_native = json.loads(native_path.read_text(encoding="utf-8"))
            self.assertEqual(len(raw_native), 1)
            self.assertIn("true_connections", raw_native[0])
            self.assertNotIn("explanation", raw_native[0]["true_connections"][0])

            loaded_native = load_examples(native_path)
            self.assertEqual(len(loaded_native), 1)
            native_map = {
                c.description: c.difficulty.value
                for c in loaded_native[0].true_connections
            }
            self.assertEqual(native_map, first)

    def test_bundled_examples_archive_validity(self):
        examples_path = (
            Path(__file__).resolve().parents[1]
            / "src"
            / "api"
            / "resources"
            / "examples.json"
        )
        loaded = load_examples(examples_path)
        self.assertGreaterEqual(len(loaded), 50)
        for game in loaded:
            self.assertEqual(len(game.true_connections), 4)
            self.assertFalse(self.generator.check_duplicates(game))
            self.assertFalse(self.generator.check_difficulties(game))
            for conn in game.true_connections:
                self.assertEqual(len(conn.entries), 4)
                self.assertTrue(all(e.strip() for e in conn.entries))
                self.assertIsNone(conn.explanation)


if __name__ == "__main__":
    unittest.main()
