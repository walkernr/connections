#!/bin/bash
set -euo pipefail

# Wrapper to run the IAP -> Firestore user migration using the backend/api virtualenv.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_BIN="${SCRIPT_DIR}/backend/api/.venv/bin/python"

if [ ! -x "${PYTHON_BIN}" ]; then
    echo "INFO: Backend virtualenv not found; syncing backend/api with uv..."
    uv --directory "${SCRIPT_DIR}/backend/api" sync
fi

"${PYTHON_BIN}" "${SCRIPT_DIR}/scripts/migrate_iap_users.py" "$@"
