import unittest
from collections import deque
from pathlib import Path

from api.utils import load_examples
from generator.generator import GameGenerator
from google.genai.types import ThinkingLevel
from schemas.connection import TrueConnection
from schemas.game import CreateGameRequest, Game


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


class TestGameGenerator(unittest.TestCase):
    def setUp(self):
        self.examples = [_make_sample_game(f"g{i}") for i in range(6)]
        self.taboo = deque(["PLANETS", "PASTA SHAPES", "PLANETS"], maxlen=80)
        self.generator = GameGenerator(
            async_db_client=None,
            async_genai_client=None,
            async_genai_limiter=None,
            async_db_limiter=None,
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
        self.assertIsNotNone(cfg.tools)
        self.assertEqual(len(cfg.tools), 1)
        self.assertIsNotNone(cfg.tools[0].google_search)
        si = cfg.system_instruction
        self.assertIn("* Example 4\n", si)
        self.assertNotIn("* Example 5\n", si)
        self.assertIn("### Brainstorming & Selection Strategy", si)
        self.assertIn("### Creative Sparks (Optional)", si)
        self.assertIn(", ".join(seeds), si)
        self.assertIn("### Recently Used Categories (Avoid Repeating)", si)
        self.assertEqual(si.count("- PLANETS"), 1)
        self.assertIn("- PASTA SHAPES", si)
        self.assertIn("emitted before `entries`", si)
        self.assertNotIn("**Transformations:**", si)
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
            theme="Space Exploration",
            use_google_search=False,
        )
        cfg = self.generator.construct_generation_config(req, seed_words=None)
        self.assertEqual(cfg.thinking_config.thinking_level, ThinkingLevel.HIGH)
        self.assertIsNone(cfg.tools)
        si = cfg.system_instruction
        self.assertNotIn("### Creative Sparks (Optional)", si)
        self.assertNotIn("Google search engine", si)
        self.assertIn("### Recently Used Categories (Avoid Repeating)", si)

    def test_check_duplicates_and_difficulties(self):
        valid = _make_sample_game()
        self.assertFalse(self.generator.check_duplicates(valid))
        self.assertFalse(self.generator.check_difficulties(valid))

        dup_game = valid.model_copy(deep=True)
        dup_game.true_connections[1].entries[0] = "HAIL"
        self.assertTrue(self.generator.check_duplicates(dup_game))

        bad_diff = valid.model_copy(deep=True)
        bad_diff.true_connections[1].difficulty = "STRAIGHTFORWARD"
        self.assertTrue(self.generator.check_difficulties(bad_diff))

    def test_nyt_archive_difficulty_mapping(self):
        examples_path = (
            Path(__file__).resolve().parents[1]
            / "src"
            / "api"
            / "resources"
            / "examples.json"
        )
        loaded = load_examples(examples_path)
        self.assertGreater(len(loaded), 100)
        first = {c.description: c.difficulty.value for c in loaded[0].true_connections}
        self.assertEqual(first["WET WEATHER"], "STRAIGHTFORWARD")
        self.assertEqual(first["NBA TEAMS"], "CHALLENGING")
        self.assertEqual(first["KEYBOARD KEYS"], "SUBTLE")
        self.assertEqual(first["PALINDROMES"], "TRICKY")


if __name__ == "__main__":
    unittest.main()
