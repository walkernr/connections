import json
from pathlib import Path

from schemas.game import Game


def load_examples(path: Path) -> list[Game]:
    with path.open("r") as f:
        examples = json.load(f)
    validated_examples = []
    for example in examples:
        game = Game.from_nyt(example)
        if game:
            validated_examples.append(game)
    return validated_examples
