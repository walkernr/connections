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
from typing import Any

DIFFICULTY_MAP: dict[int, str] = {
    0: "STRAIGHTFORWARD",
    1: "CHALLENGING",
    2: "SUBTLE",
    3: "TRICKY",
}
VALID_DIFFICULTIES: frozenset[str] = frozenset(DIFFICULTY_MAP.values())


def _is_valid_converted_puzzle(connections: list[dict[str, Any]]) -> bool:
    if not connections:
        return False
    expected_len = len(connections[0].get("entries", []))
    if expected_len < 2:
        return False
    seen_entries: set[str] = set()
    for conn in connections:
        diff = conn.get("difficulty")
        desc = conn.get("description")
        entries = conn.get("entries")
        if diff not in VALID_DIFFICULTIES:
            return False
        if not isinstance(desc, str) or not desc.strip():
            return False
        if not isinstance(entries, list) or len(entries) != expected_len:
            return False
        for entry in entries:
            if not isinstance(entry, str):
                return False
            normalized = entry.strip().upper()
            if not normalized or normalized in seen_entries:
                return False
            seen_entries.add(normalized)
    return True


def convert_nyt_archive(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    converted: list[dict[str, Any]] = []
    for record in records:
        if not isinstance(record, dict):
            continue

        if "true_connections" in record:
            raw_conns = record.get("true_connections")
            if not isinstance(raw_conns, list) or not raw_conns:
                continue
            connections: list[dict[str, Any]] = []
            valid = True
            for conn in raw_conns:
                if not isinstance(conn, dict):
                    valid = False
                    break
                raw_entries = conn.get("entries")
                raw_desc = conn.get("description")
                if not isinstance(raw_entries, list) or not isinstance(raw_desc, str):
                    valid = False
                    break
                connections.append(
                    {
                        "difficulty": str(conn.get("difficulty", "")).strip().upper(),
                        "description": raw_desc.strip(),
                        "entries": [
                            e.strip() for e in raw_entries if isinstance(e, str)
                        ]
                        if all(isinstance(e, str) for e in raw_entries)
                        else [],
                    }
                )
            if valid and _is_valid_converted_puzzle(connections):
                converted.append({"true_connections": connections})
            continue

        answers = record.get("answers")
        if not isinstance(answers, list) or not answers:
            continue
        if any(
            not isinstance(ans, dict) or ans.get("level") not in DIFFICULTY_MAP
            for ans in answers
        ):
            continue

        connections = []
        valid = True
        for ans in answers:
            group = ans.get("group")
            members = ans.get("members")
            if not isinstance(group, str) or not isinstance(members, list):
                valid = False
                break
            if not all(isinstance(m, str) for m in members):
                valid = False
                break
            connections.append(
                {
                    "difficulty": DIFFICULTY_MAP[ans["level"]],
                    "description": group.strip(),
                    "entries": [m.strip() for m in members],
                }
            )
        if valid and _is_valid_converted_puzzle(connections):
            converted.append({"true_connections": connections})
    return converted


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convert NYT Connections archive JSON to Connections native examples schema."
    )
    parser.add_argument(
        "input", type=Path, help="Path to source JSON (e.g., connections.json)"
    )
    parser.add_argument(
        "output", type=Path, help="Path to write native-schema examples JSON"
    )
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

    print(
        f"Converted {len(converted)} puzzles (from {len(raw)} input records) -> {args.output}"
    )


if __name__ == "__main__":
    main()
