# Contributing to Connections

Contributions, bug reports, and ideas are welcome!

## Development Setup

1. Install [`uv`](https://docs.astral.sh/uv/) (Python 3.13) and **Node 22 + `pnpm`**.
2. Copy `.env.sample` to `.env` and set `GCLOUD_PROJECT` and `DEV_FIREBASE_DB`.
3. Sync dependencies:
   ```bash
   uv sync
   pnpm --dir frontend install --frozen-lockfile
   ```

## Running Checks Before Opening a PR

```bash
# Backend lint & tests
uv run ruff check backend/ scripts/
uv run pytest -v

# Frontend type-check & production build
pnpm --dir frontend run check
pnpm --dir frontend run build
```

## Guidelines

- Keep all user-specific config, project IDs, domains, and secrets strictly in `.env` (never committed).
- Never commit copyrighted puzzle archives (use `backend/api/src/api/resources/examples.local.json`, which is gitignored).
- Add unit or integration tests for new endpoints, gameplay logic, and security fixes.
- All contributions are licensed under **AGPL-3.0-or-later** (see [LICENSE](LICENSE)).
