#!/bin/bash
find . \( \
  -name ".ruff_cache" -o \
  -name ".pytest_cache" -o \
  -name ".venv" -o \
  -name "dist" -o \
  -name ".svelte-kit" -o \
  -name "*.egg-info" -o \
  -name "__pycache__" -o \
  -name "*.pyc" -o \
  -name "*.pyo" \
\) -exec rm -rf {} +
