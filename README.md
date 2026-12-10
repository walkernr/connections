# Connections

An AI-powered word-grouping puzzle game inspired by NYT Connections, built with a **Python 3.13 / FastAPI** backend, a **SvelteKit 3 + Tailwind CSS v4 + Material 3 (Material You)** frontend, **Firestore** persistence, and **Google Gemini 4** on Vertex AI. The entire project is built via a unified Maven + Habushu pipeline into a single Cloud Run container.

> **Disclaimer:** This is an independent open-source project and is not affiliated with or endorsed by The New York Times.

## Features

- **Gemini 4 Puzzle Generation:** Choose between Gemini 4 Hydrogen, Neon, and Carbon with configurable thinking levels (`LOW` / `MEDIUM` / `HIGH` / `XHIGH`), temperature, optional custom themes, and optional **Google Search grounding** for niche or current-event topics.
- **Built-in Variety & Quality Controls:** Few-shot example sampling, soft creative seed-word sparks, a rolling Firestore taboo list of recent categories, and an `explanation`-before-`entries` structured output schema that doubles as tap-to-expand category explanations.
- **Material 3 (Material You) UI:** Four tonal palettes (Garnet, Terracotta, Indigo, Sage) in Light and Dark modes, palette-harmonized difficulty colors, shareable spoiler-free emoji results with direct puzzle links, player stats, and a paginated puzzle archive.
- **Low-Cost GCP Architecture (~$0/mo fixed):** Single scale-to-zero Cloud Run service serving both the static SvelteKit SPA and FastAPI API, authenticated via Google Sign-In (`google-auth`) and a Firestore email allowlist, with optional free Cloud Run custom domain mapping.

## Project Structure

- `backend/`: Python workspace managed by Maven + Habushu (`uv`).
  - `schemas/`: Pydantic models for puzzles, sessions, players, and archive pagination.
  - `generator/`: Gemini 4 puzzle generator, system prompt, and structured response schema.
  - `session/`: Stateful game engine, guess history, and player stats tracking.
  - `settings/`: Pydantic settings loaded from `.env` / environment variables.
  - `api/`: FastAPI app serving `/api/*` and the compiled SvelteKit static bundle.
- `frontend/`: SvelteKit 3 + Svelte 5 + Tailwind CSS v4 + TypeScript frontend.
- `docker/app-docker/`: Multi-stage `Dockerfile` bundling the frontend and backend into one container.
- `scripts/convert_nyt_examples.py`: Utility to convert external NYT Connections JSON archives into the native examples schema.
- `docker-compose.yaml`: Local container orchestration.
- `deploy.sh`: Idempotent GCP deployment script.

## Local Development

### Prerequisites

- Java (JDK 17+) and Apache Maven (or `mvnd`)
- Docker and Docker Compose
- Google Cloud CLI (`gcloud`) with Vertex AI and Firestore enabled in your GCP project

### Setup & Run

1. **Configure Environment:**

   Copy `.env.sample` to `.env` and set your `GCLOUD_PROJECT` (and Firestore database name if different from `connections-dev`):

   ```bash
   cp .env.sample .env
   ```

2. **Authenticate with Google Cloud:**

   ```bash
   gcloud auth application-default login
   ```

   `docker-compose.yaml` mounts `${HOME}/.config/gcloud/application_default_credentials.json` automatically (override via `GOOGLE_ADC_PATH` in `.env` if needed).

3. **Build and Run:**

   ```bash
   mvnd clean install -pl docker/app-docker -am
   docker-compose up
   ```

4. **Open the App:**
   - **Web App:** [http://localhost:5173](http://localhost:5173)
   - **API Docs:** [http://localhost:5173/docs](http://localhost:5173/docs)

## Example Puzzles & Seed Vocabulary

The repo bundles 100 original, AGPLv3-licensed synthetic puzzles in `backend/api/src/api/resources/examples.json` using the native schema:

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

If you'd like to use a larger external archive (such as [Eyefyre/NYT-Connections-Answers](https://github.com/Eyefyre/NYT-Connections-Answers)) for local builds and Cloud Run deployments without committing it to git:

- **Drop-in gitignored override (recommended for Cloud Run & Docker):**
  ```bash
  python3 scripts/convert_nyt_examples.py connections.json backend/api/src/api/resources/examples.local.json
  ```
  If `backend/api/src/api/resources/examples.local.json` exists, it is automatically packaged into the container and loaded ahead of the bundled `examples.json` while remaining gitignored.
- **Or point `EXAMPLES_PATH` directly at a file in `.env`** — the loader auto-detects both the native schema and Eyefyre's JSON format.

## GCP Deployment (Single Cloud Run Service + Google Sign-In)

### Architecture

- A single **Cloud Run** service serving both the SvelteKit SPA (`/`) and FastAPI API (`/api/*`), scaling to zero when idle (`--max-instances` configurable in `.env`).
- A dedicated **Backend Service Account** with least-privilege IAM roles for Vertex AI (`roles/aiplatform.user`), Firestore (`roles/datastore.user`), and the session signing secret (`roles/secretmanager.secretAccessor`).
- **Google Sign-In** (Google Identity Services) verified server-side with `google-auth`, gated by a **Firestore allowlist** (`config/auth.allowed_emails`), using signed `HttpOnly` cookies (`__Host-connections_session`) and double-submit CSRF protection.
- **Optional Custom Domain Mapping** with a free **Google-managed SSL certificate** (leave `CUSTOM_DOMAIN` blank in `.env` to use Cloud Run's default `*.run.app` URL).

### Managing Authorized Users & Access Requests

- **Request Access Flow:** Non-allowlisted visitors who sign in with Google see a verified **Request Access** card where they can submit an optional note. Requests are stored idempotently in Firestore (`access_requests/{email}`), preventing unauthenticated spam.
- **In-App Admin Approval:** Admins (`ADMIN_EMAILS`, defaulting to `OWNER_EMAIL`) see a shield icon in the header with a pending-request badge to approve/deny requests or directly add/remove allowlisted emails without opening GCP Console.
- **Instant Push Notifications (ntfy / Discord / Slack):** Set `ACCESS_REQUEST_WEBHOOK_URL` in `.env` (e.g., `https://ntfy.sh/<your-secret-topic>`, plus optional `ACCESS_REQUEST_WEBHOOK_TOKEN` for authenticated ntfy topics) to receive a push alert whenever a new request arrives.
- **Firestore Console (optional):** Authorized emails live in `$SAT_FIREBASE_DB` → collection `config` → document `auth` → field `allowed_emails`.

### Deploying

1. Fill in the **GCP Cloud Run Deployment** section of `.env` (`GCLOUD_PROJECT`, `GCP_REGION`, `ARTIFACT_REPO`, `SERVICE_NAME`, `GOOGLE_OAUTH_CLIENT_ID`, `OWNER_EMAIL`, and optionally `CUSTOM_DOMAIN`, `ADMIN_EMAILS`, and `ACCESS_REQUEST_WEBHOOK_URL`).
2. Add your app origin (`https://your-domain.com` or your `*.run.app` URL) to **Authorized JavaScript origins** on your Google OAuth 2.0 Web Client in GCP Console, and set the OAuth Consent Screen publishing status to **In production** (basic `email`/`profile` scopes require no Google review, letting your app's allowlist be the sole gatekeeper).
3. If using a custom domain, verify domain ownership in GCP (`gcloud domains verify your-domain.com`) and point your DNS `CNAME` record to `ghs.googlehosted.com`.
4. Run the idempotent deployment script:

   ```bash
   bash deploy.sh
   ```

## License

Licensed under the **GNU Affero General Public License v3.0 (AGPLv3)** — see [LICENSE](LICENSE).
