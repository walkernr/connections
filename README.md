# Connections

An AI-powered word-grouping puzzle game inspired by NYT Connections, built with a **Python 3.13 / FastAPI** backend (`uv` workspace), a **SvelteKit 3 + Tailwind CSS v4 + Material 3 (Material You)** frontend (`pnpm`), **Firestore** persistence, and **Google Gemini 4** on Vertex AI — packaged into a single multi-stage Docker image for Cloud Run.

> **Disclaimer:** This is an independent open-source project and is not affiliated with or endorsed by The New York Times.

## Features

- **Gemini 4 Puzzle Generation:** Choose between Gemini 4 Hydrogen, Neon, and Carbon with configurable thinking levels (`LOW` / `MEDIUM` / `HIGH` / `XHIGH`), temperature, optional custom themes, and optional **Google Search grounding** for niche or current-event topics.
- **Built-in Variety & Quality Controls:** Few-shot example sampling, soft creative seed-word sparks, a rolling Firestore taboo list of recent unthemed categories, and an `explanation`-before-`entries` structured output schema that doubles as tap-to-expand category explanations.
- **Material 3 (Material You) UI:** Four tonal palettes (Garnet, Terracotta, Indigo, Sage) in Light and Dark modes, palette-harmonized difficulty colors, shareable spoiler-free emoji results with direct puzzle links, player stats, and a paginated puzzle archive.
- **Low-Cost GCP Architecture (~$0/mo fixed):** Single scale-to-zero Cloud Run service serving both the static SvelteKit SPA and FastAPI API, authenticated via Google Sign-In (`google-auth`) and a Firestore email allowlist, with in-app access requests, one-click admin approval, optional Discord / Slack / `ntfy` push alerts, and optional free custom domain mapping.

## Project Structure

- `backend/`: Python `uv` workspace (`pyproject.toml` + `uv.lock` at repo root; default build target).
  - `schemas/`: Pydantic models, domain exceptions, and Firestore persistence helpers.
  - `generator/`: Gemini 4 puzzle generator, system prompt, and structured response schema.
  - `session/`: Transactional game engine, guess history, and player stats tracking.
  - `settings/`: Frozen Pydantic settings loaded from `.env` / environment variables.
  - `api/`: FastAPI app serving `/api/*`, `/healthz`, and the compiled SvelteKit static bundle.
- `backend-go/`: Alternative Go backend (`go.mod` + `go.sum`) mirroring the same `settings`, `schemas`, `generator`, `session`, and `api`/`routers` layout with full API/Firestore/session-cookie parity (packaged into a minimal `distroless` static image).
- `frontend/`: SvelteKit 3 + Svelte 5 + Tailwind CSS v4 + TypeScript frontend (`pnpm`).
- `Dockerfile`: Multi-stage build bundling the SvelteKit frontend with either the Python (`BACKEND=python`, default) or Go (`BACKEND=go`) backend.
- `docker-compose.yaml`: Single-command local build & run (bound to `127.0.0.1:5173`).
- `Makefile`: Convenience shortcuts (`make help`, `make up`, `make dev-backend`, `make dev-frontend`, `make test`, `make lint`, `make deploy`).
- `scripts/convert_nyt_examples.py`: Utility to convert external NYT Connections JSON archives into the native examples schema (filtering out image-tile / blank-entry puzzles).
- `deploy.sh`: Idempotent GCP deployment script.

## Prerequisites

- **Docker** (with Docker Compose & BuildKit)
- **Google Cloud CLI (`gcloud`)**
- A **Google Cloud project** with billing enabled (required for Vertex AI, Cloud Run, and Artifact Registry)
- *(Optional, for running tests/lint/hot-reload outside Docker)* **[`uv`](https://docs.astral.sh/uv/)** (Python 3.13) and **Node 22 + `pnpm`**

## Local Development

### Option A: Docker Compose (Unified Container)

1. **Configure Environment:**

   Copy `.env.sample` to `.env` and set `GCLOUD_PROJECT` (and `DEV_FIREBASE_DB` — use `(default)` if you want to share your project's default free-tier Firestore database):

   ```bash
   cp .env.sample .env
   ```

2. **Authenticate & Create a Local Firestore Database (one-time):**

   ```bash
   gcloud auth application-default login
   gcloud services enable aiplatform.googleapis.com firestore.googleapis.com --project=<your-gcp-project-id>
   gcloud firestore databases create \
     --database=connections-dev \
     --location=nam5 \
     --type=firestore-native \
     --project=<your-gcp-project-id>
   ```

   *(Skip the `databases create` step if you already have a `(default)` Firestore Native database and set `DEV_FIREBASE_DB=(default)` in `.env`.)*

   `docker-compose.yaml` mounts `${HOME}/.config/gcloud/application_default_credentials.json` automatically as UID/GID `1000:1000` by default (override via `GOOGLE_ADC_PATH`, `LOCAL_UID`, and `LOCAL_GID` if your host UID differs, or run `make up` which passes your current `id -u`/`id -g` automatically).

3. **Build and Run:**

   ```bash
   docker compose up --build
   # Or build with the alternative Go backend:
   BACKEND=go docker compose up --build
   ```

   *(You can also set `BACKEND=go` persistently in `.env` — it controls `Dockerfile`, `docker-compose.yaml`, `Makefile`, and `deploy.sh`, with CLI `BACKEND=...` taking precedence over `.env`.)*

4. **Open the App:**
   - **Web App:** [http://127.0.0.1:5173](http://127.0.0.1:5173)
   - **API Docs (local dev only):** [http://127.0.0.1:5173/docs](http://127.0.0.1:5173/docs)

   In local mode (`DEPLOYMENT_ENV=local`), Google Sign-In is bypassed so you play immediately as `local-player`, and the in-app **Access Management** shield modal is enabled against your dev Firestore database for testing.

### Option B: Native Hot-Reload Dev Servers (`uv` + `pnpm`)

Run the FastAPI backend and SvelteKit Vite dev server (which proxies `/api/*` to `127.0.0.1:8000`) in two terminals:

```bash
# Terminal 1
uv sync
make dev-backend

# Terminal 2
pnpm --dir frontend install --frozen-lockfile
make dev-frontend
```

## Running Tests & Checks

- **Backend tests & lint (via `uv`):**
  ```bash
  uv sync
  uv run pytest -v
  uv run ruff check backend/ scripts/
  ```
- **Backend tests & lint (Go):**
  ```bash
  make lint-go
  make test-go
  ```
- **Frontend type-check & production build:**
  ```bash
  pnpm --dir frontend install --frozen-lockfile
  pnpm --dir frontend run check
  pnpm --dir frontend run build
  ```

## Example Puzzles & Seed Vocabulary

The repo bundles 100 original, AGPL-3.0-or-later synthetic puzzles in `backend/api/src/api/resources/examples.json` using the native schema:

```json
[
  {
    "true_connections": [
      {
        "difficulty": "STRAIGHTFORWARD",
        "description": "CATEGORY TITLE",
        "entries": ["WORD1", "WORD2", "WORD3", "WORD4"]
      }
    ]
  }
]
```

If you'd like to use a larger external archive (such as [Eyefyre/NYT-Connections-Answers](https://github.com/Eyefyre/NYT-Connections-Answers)) for private local builds or Cloud Run deployments without committing it to git:

- **Drop-in gitignored override (explicit opt-in):**
  ```bash
  python3 scripts/convert_nyt_examples.py connections.json backend/api/src/api/resources/examples.local.json
  ```
  Docker builds exclude `examples.local.json` by default (`INCLUDE_LOCAL_EXAMPLES=false`) so public container images stay reproducible and clean. `deploy.sh` automatically opts in (`--build-arg INCLUDE_LOCAL_EXAMPLES=true`) when `examples.local.json` is present locally.
- **Or point `EXAMPLES_PATH` directly at a file in `.env`** — the loader auto-detects both the native schema and Eyefyre's JSON format.

## Self-Hosting on GCP (Cloud Run + Google Sign-In)

### Architecture & Cost Notes

- **Fixed infrastructure (~$0/mo):** Single scale-to-zero **Cloud Run** service (`--min-instances=0`, `--memory=1Gi`, `--cpu-boost`, `--timeout=600`) serving both the SvelteKit SPA (`/`) and FastAPI API (`/api/*`), Artifact Registry with an automated 3-version cleanup policy, Secret Manager for secrets, and optional free Cloud Run custom domain mapping with Google-managed SSL.
- **Pay-as-you-go usage:** Vertex AI Gemini 4 tokens (plus optional Google Search grounding calls when enabled per puzzle). `MAX_INSTANCES` (default `2`) caps concurrent Cloud Run scaling.
- **Security:** Dedicated backend Service Account with least-privilege IAM roles (`roles/aiplatform.user`, `roles/datastore.user`, `roles/secretmanager.secretAccessor`), fail-closed Google Sign-In verified server-side via `google-auth`, signed `HttpOnly`/`Secure` `__Host-` session & CSRF cookies, server-side session revocation on sign-out/removal, per-IP and per-user rate limits, strict SHA-256 CSP + HSTS, OpenAPI docs disabled in production, SSRF-hardened webhooks (no redirects, pinned IP TLS), and a Firestore allowlist.

### One-Time GCP Setup

1. **Authenticate `gcloud` (with Owner/Editor access to your project):**
   ```bash
   gcloud auth login
   gcloud config set project <your-gcp-project-id>
   ```

2. **Create a Production Firestore Database:**
   ```bash
   gcloud services enable firestore.googleapis.com --project=<your-gcp-project-id>
   gcloud firestore databases create \
     --database=connections-sat \
     --location=nam5 \
     --type=firestore-native \
     --project=<your-gcp-project-id>
   ```
   *(Tip: to stay inside GCP's Always Free Firestore tier, you can create/use the `(default)` database and set `SAT_FIREBASE_DB=(default)` in `.env`.)*

3. **Create a Google OAuth 2.0 Web Client (for Sign-In):**
   - In **GCP Console → Google Auth Platform** (or *APIs & Services → OAuth consent screen*):
     - Configure **Audience** as **External** and set Publishing status to **In production** (because the app only requests basic `openid`, `email`, and `profile` scopes, no Google app verification review is required).
   - Under **Clients → Create client → Web application**:
     - Under **Authorized JavaScript origins**, add your app origin (`https://connections.your-domain.com`). Leave **Authorized redirect URIs** empty.
     - *(If deploying without a custom domain, leave `CUSTOM_DOMAIN` commented out in `.env`, run `bash deploy.sh` once to get your assigned `https://<service>-<hash>-uc.a.run.app` URL, then paste that origin here.)*
   - Copy the generated **Client ID** (`...apps.googleusercontent.com`) into `GOOGLE_OAUTH_CLIENT_ID` in `.env` — **no Client Secret is needed**.

4. **Configure `.env`:**
   Fill in the **GCP Cloud Run Deployment** section of `.env` (`GCLOUD_PROJECT`, `GCP_REGION`, `ARTIFACT_REPO`, `SERVICE_NAME`, `SAT_FIREBASE_DB`, `GOOGLE_OAUTH_CLIENT_ID`, `OWNER_EMAIL`, and optionally `CUSTOM_DOMAIN`, `ADMIN_EMAILS`, `ACCESS_REQUEST_WEBHOOK_URL`, `ACCESS_REQUEST_WEBHOOK_TOKEN`, and `VITE_SOURCE_URL`).

5. **Optional Custom Domain:**
   *(Note: Cloud Run managed domain mappings are available in supported regions such as `us-central1`, `us-east1`, `europe-west1`, and `asia-northeast1`.)*
   If `CUSTOM_DOMAIN` is set in `.env`, verify domain ownership once in [Google Search Console](https://search.google.com/search-console) (or `gcloud domains verify your-domain.com --project=<your-gcp-project-id>`) and point your DNS `CNAME` record (e.g., `connections`) to `ghs.googlehosted.com.`.

6. **Deploy (Idempotent):**
   ```bash
   bash deploy.sh
   ```

### Managing Authorized Users & Access Requests

- **Request Access Flow:** Non-allowlisted visitors who sign in with Google see a verified **Request Access** card where they can submit an optional note. Requests are stored atomically in Firestore (`access_requests/{email}`), preventing unauthenticated spam and duplicate notifications.
- **In-App Admin Approval:** Admins (`ADMIN_EMAILS`, defaulting to `OWNER_EMAIL`) see a shield icon in the header with a pending-request badge to approve/deny requests or directly add/remove allowlisted emails without opening GCP Console.
- **Instant Push Notifications (Discord / Slack / `ntfy`):** Set `ACCESS_REQUEST_WEBHOOK_URL` in `.env` to a Discord webhook, Slack Incoming Webhook, or `ntfy` topic URL (plus optional `ACCESS_REQUEST_WEBHOOK_TOKEN`). Both values are stored automatically in GCP Secret Manager by `deploy.sh`. For Cloud Run, **Discord/Slack webhooks** or a **self-hosted `ntfy` instance** are the most reliable free options — free-tier `ntfy.sh` accounts are still IP-rate-limited on shared Cloud Run egress IPs even with a token.
- **Firestore Console (optional):** Authorized emails live in `$SAT_FIREBASE_DB` → collection `config` → document `auth` → field `allowed_emails`.

## Security & Contributing

- Security policy & vulnerability reporting: see [SECURITY.md](SECURITY.md).
- Contributions & local workflow guidelines: see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

This project is licensed under the **GNU Affero General Public License v3.0 or later (`AGPL-3.0-or-later`)** — see [LICENSE](LICENSE) for details. If you run a modified version over a network, set `VITE_SOURCE_URL` in `.env` so the app footer links users to your Corresponding Source (AGPLv3 §13).
