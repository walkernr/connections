# Connections

This project is an implementation of the NYT Connections game, built with a Python FastAPI backend and a React/TypeScript frontend. The entire project is containerized with Docker and orchestrated with a unified Maven build, utilizing the Habushu plugin for Python integration. The puzzles are generated using the Gemini family of flagship Large Language Models from Google.

## Project Structure

- `backend/`: FastAPI application serving the game API.
  - `schemas/`: Pydantic models for the API requests and responses.
  - `generator/`: Python module for generating new game puzzles using a Language Model.
  - `session/`: Python module for managing the state of an active game.
- `frontend/`: React + Vite + TypeScript frontend application for the user interface.
- `docker/app-docker/`: Multi-stage `Dockerfile` bundling the React frontend and FastAPI backend into a single Cloud Run container.
- `docker-compose.yaml`: Orchestrates the unified app container for local deployment.
- `deploy.sh`: Idempotent GCP deployment script (single Cloud Run service + free domain mapping + Secret Manager session key).
- `migrate_users.sh`: Idempotent migration script that copies existing IAP allowlisted users into Firestore (`config/auth`) and validates the result.
- `teardown_legacy.sh`: Idempotent cleanup script to remove legacy Load Balancer, static IP, and VPC Connector resources.
- `pom.xml`: Root Maven POM for building all modules.

## How to Run

## Local Deployment

This workflow is ideal for day-to-day development and provides the fastest feedback loop with Hot Module Replacement (HMR).

### Prerequisites

- Java (JDK 17+)
- Apache Maven (or `mvnd`)
- Docker and Docker Compose

### Running for Development

1. **Configure Environment:**
    Create a `.env` file in the project root. At a minimum, you must add your Gemini API details.

    ```env
    # .env
    DEPLOYMENT_ENV=local
    GCLOUD_PROJECT=your-gcp-project-id
    GCLOUD_LOCATION=global
    ALLOWED_HOSTS='["http://localhost:5173", "http://127.0.0.1:5173"]'
    DEV_FIREBASE_DB=connections-dev
    SAT_FIREBASE_DB=connections-sat
    DB_ASYNC_RATE=100
    DB_ASYNC_PERIOD=60
    MODEL_NAME=gemini-4-hydrogen
    MODEL_THINKING_LEVEL=LOW
    MODEL_GENERATION_TEMPERATURE=1
    MODEL_ASYNC_RATE=100
    MODEL_ASYNC_PERIOD=60
    MODEL_RETRY_ATTEMPTS=5
    MODEL_RETRY_INITIAL_DELAY=1.0
    MODEL_RETRY_MAX_DELAY=10.0
    MODEL_RETRY_EXP_BASE=2.0
    MODEL_RETRY_JITTER=0.5
    MODEL_RETRY_STATUS_CODES='[429, 500, 502, 503, 504]'
    MAX_CREATION_RETRIES=5
    N_CONNECTIONS=4
    N_ENTRIES=4
    MAX_MISTAKES=4
    ```

1. **Build Images with Maven:**
    This command builds the Docker images required by `docker-compose`. Using `mvnd` is highly recommended for speed.

    ```bash
    # Use mvnd for a much faster build
    mvnd clean install
    ```

1. **Run with Docker Compose:**
    Authenticate with Google Cloud Platform.

    ```bash
    gcloud auth application-default login
    ```

    This starts the `backend` and `frontend` services.

    ```bash
    docker-compose up
    ```

1. **Access the Application:**
   - **App & Frontend:** [http://localhost:5173](http://localhost:5173)
   - **Backend API Docs:** [http://localhost:5173/docs](http://localhost:5173/docs)

---
---

## GCP Deployment (Single Cloud Run Service + Google Sign-In)

This architecture runs at **~$0/month fixed cost** (no External Load Balancer or VPC Access Connector):

### Overview of Architecture

- A single **Cloud Run** service (`connections-app`) serving both the React SPA (`/`) and FastAPI API (`/api/*`), scaling to zero when idle.
- A dedicated **Backend Service Account** with least-privilege IAM roles for Vertex AI (`roles/aiplatform.user`), Firestore (`roles/datastore.user`), and the session signing secret (`roles/secretmanager.secretAccessor`).
- **Google Sign-In** (Google Identity Services) verified server-side with `google-auth`, gated by a **Firestore allowlist** (`config/auth.allowed_emails`), using signed `HttpOnly` cookies (`__Host-connections_session`) and double-submit CSRF tokens.
- **Cloud Run Custom Domain Mapping** with a free **Google-managed SSL certificate** (e.g., `https://www.your-domain.com`).

### Managing Authorized Users

Authorized emails are stored in Firestore (`connections-sat` → collection `config` → document `auth` → field `allowed_emails`). Add or remove emails directly in the Firestore Console—changes take effect within 60 seconds with no redeploy.

If migrating from the legacy IAP setup, run:

```bash
bash migrate_users.sh --dry-run   # preview discovered IAP users
bash migrate_users.sh             # write & verify in Firestore config/auth
```

### Deploying to GCP

1. Configure `gcp.env` with `GCLOUD_PROJECT`, `GCP_REGION`, `ARTIFACT_REPO`, `CUSTOM_DOMAIN`, `GOOGLE_OAUTH_CLIENT_ID` (or existing `IAP_OAUTH_CLIENT_ID`), and `IAP_USER_EMAIL` (bootstrap owner email).
2. Ensure your custom domain is verified in GCP (`gcloud domains verify your-domain.com`) and point your `www` DNS `CNAME` record to `ghs.googlehosted.com`.
3. Run the idempotent deployment script:

```bash
bash deploy.sh
```

4. *(If migrating from the legacy Load Balancer setup)* After verifying your custom domain works on `connections-app`, delete the legacy networking resources:

```bash
bash teardown_legacy.sh
```
