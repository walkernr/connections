#!/usr/bin/env python3
"""Convert NYT Connections archive JSON (e.g. Eyefyre/NYT-Connections-Answers) into native schema.

Usage:
    python scripts/convert_nyt_examples.py input.json output.json

Native schema output (compatible with backend/api/src/api/resources/examples.json):
    [
      {
        "true_connections": [
          {
            "difficulty": "STRAIGHTFORWARD",
            "description": "...",
            "entries": ["...", "...", "...", "..."]
          }
        ]
      }
    ]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

DIFFICULTY_MAP: dict[int, str] = {
    0: "STRAIGHTFORWARD",
    1: "CHALLENGING",
    2: "SUBTLE",
    3: "TRICKY",
}


def convert_nyt_archive(records: list[dict]) -> list[dict]:
    converted: list[dict] = []
    for record in records:
        if "true_connections" in record:
            connections = [
                {
                    "difficulty": str(conn["difficulty"]).upper(),
                    "description": conn["description"],
                    "entries": list(conn["entries"]),
                }
                for conn in record["true_connections"]
            ]
            if connections:
                converted.append({"true_connections": connections})
            continue

        answers = record.get("answers")
        if not answers:
            continue
        if any(ans.get("level") not in DIFFICULTY_MAP for ans in answers):
            continue

        converted.append(
            {
                "true_connections": [
                    {
                        "difficulty": DIFFICULTY_MAP[ans["level"]],
                        "description": ans["group"],
                        "entries": list(ans["members"]),
                    }
                    for ans in answers
                ]
            }
        )
    return converted


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convert NYT Connections archive JSON to Connections native examples schema."
    )
    parser.add_argument("input", type=Path, help="Path to source JSON (e.g., connections.json)")
    parser.add_argument("output", type=Path, help="Path to write native-schema examples JSON")
    args = parser.parse_args()

    with args.input.open("r", encoding="utf-8") as f:
        raw = json.load(f)

    if not isinstance(raw, list):
        raise SystemExit("Expected top-level JSON array of puzzles.")

    converted = convert_nyt_archive(raw)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as f:
        json.dump(converted, f, indent=2, ensure_ascii=False)
        f.write("\n")

    print(f"Converted {len(converted)} puzzles (from {len(raw)} input records) -> {args.output}")


if __name__ == "__main__":
    main()
