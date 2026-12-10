#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"

find . \( -path './.git' -o -path './frontend/node_modules' \) -prune -o \( \
  -name ".ruff_cache" -o \
  -name ".pytest_cache" -o \
  -name ".venv" -o \
  -name "dist" -o \
  -name ".svelte-kit" -o \
  -name ".vite" -o \
  -name "*.egg-info" -o \
  -name "__pycache__" -o \
  -name "*.pyc" -o \
  -name "*.pyo" \
\) -prune -exec rm -rf {} +
