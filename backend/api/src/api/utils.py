import json
from pathlib import Path

from schemas.game import Game


def load_examples(path: Path) -> list[Game]:
    with path.open("r", encoding="utf-8") as f:
        examples = json.load(f)
    validated_examples = []
    for idx, example in enumerate(examples):
        game = Game.from_example(example, index=idx)
        if game:
            validated_examples.append(game)
    return validated_examples
