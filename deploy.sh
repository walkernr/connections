#!/usr/bin/env bash

# Idempotent deployment script for Connections (Single Cloud Run Service + Google Sign-In + Optional Free Domain Mapping).
# Eliminates the paid External HTTPS Load Balancer and VPC Connector while supporting a custom HTTPS domain.

set -e
set -u
set -o pipefail

# --- Color Definitions ---
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

# --- Prerequisite Checks ---
for cmd in gcloud docker openssl; do
  if ! command -v "${cmd}" > /dev/null 2>&1; then
    echo -e "${YELLOW}ERROR: Required tool '${cmd}' is not installed or not on PATH.${NC}"
    exit 1
  fi
done

# Capture explicit CLI BACKEND override before sourcing .env (precedence: CLI > .env > python)
CLI_BACKEND="${BACKEND:-}"

# --- Load Configuration ---
ENV_FILE="${ENV_FILE:-.env}"
if [ -f "${ENV_FILE}" ]; then
  if LC_ALL=C grep -q $'\r' "${ENV_FILE}"; then
    echo -e "${YELLOW}ERROR: ${ENV_FILE} contains Windows CRLF line endings. Convert it to LF (e.g., sed -i 's/\\r$//' ${ENV_FILE}) and re-run.${NC}"
    exit 1
  fi
  echo -e "${BLUE}INFO: Loading deployment configuration from ${ENV_FILE}...${NC}"
  set -a
  # shellcheck disable=SC1090
  source "${ENV_FILE}"
  set +a
else
  echo -e "${YELLOW}ERROR: ${ENV_FILE} not found. Copy .env.sample to .env and fill in your values.${NC}"
  exit 1
fi

if [ -z "${GCLOUD_PROJECT:-}" ] || [ "${GCLOUD_PROJECT}" = "your-gcp-project-id" ]; then
  echo -e "${YELLOW}ERROR: GCLOUD_PROJECT must be set to your real GCP project ID in ${ENV_FILE}.${NC}"
  exit 1
fi

export CLOUDSDK_CORE_PROJECT="${GCLOUD_PROJECT}"
GCP_REGION="${GCP_REGION:-us-central1}"
ARTIFACT_REPO="${ARTIFACT_REPO:-connections-repo}"
CUSTOM_DOMAIN="${CUSTOM_DOMAIN:-}"
SERVICE_NAME="${SERVICE_NAME:-connections-app}"
BACKEND="$(echo "${CLI_BACKEND:-${BACKEND:-python}}" | tr '[:upper:]' '[:lower:]' | xargs)"
if [ "${BACKEND}" != "python" ] && [ "${BACKEND}" != "go" ]; then
  echo -e "${YELLOW}ERROR: BACKEND must be 'python' or 'go' (got '${BACKEND}').${NC}"
  exit 1
fi
DEFAULT_CLOUD_RUN_MEMORY="1Gi"
if [ "${BACKEND}" = "go" ]; then
  DEFAULT_CLOUD_RUN_MEMORY="512Mi"
fi
MAX_INSTANCES="${MAX_INSTANCES:-2}"
CLOUD_RUN_MEMORY="${CLOUD_RUN_MEMORY:-${DEFAULT_CLOUD_RUN_MEMORY}}"
CLOUD_RUN_CPU="${CLOUD_RUN_CPU:-1}"
CLOUD_RUN_CONCURRENCY="${CLOUD_RUN_CONCURRENCY:-40}"
CLOUD_RUN_TIMEOUT="${CLOUD_RUN_TIMEOUT:-600}"
BACKEND_SA_NAME="${BACKEND_SA_NAME:-connections-backend-sa}"
SESSION_SECRET_NAME="${SESSION_SECRET_NAME:-connections-session-secret}"
WEBHOOK_URL_SECRET_NAME="${WEBHOOK_URL_SECRET_NAME:-connections-webhook-url}"
WEBHOOK_TOKEN_SECRET_NAME="${WEBHOOK_TOKEN_SECRET_NAME:-connections-webhook-token}"
SAT_FIREBASE_DB="${SAT_FIREBASE_DB:-connections-sat}"
GOOGLE_OAUTH_CLIENT_ID="${GOOGLE_OAUTH_CLIENT_ID:-}"
OWNER_EMAIL="${OWNER_EMAIL:-}"
ADMIN_EMAILS="${ADMIN_EMAILS:-}"
ACCESS_REQUEST_WEBHOOK_URL="${ACCESS_REQUEST_WEBHOOK_URL:-}"
ACCESS_REQUEST_WEBHOOK_TOKEN="${ACCESS_REQUEST_WEBHOOK_TOKEN:-}"

if [ -z "${GOOGLE_OAUTH_CLIENT_ID}" ] || [[ "${GOOGLE_OAUTH_CLIENT_ID}" == your-oauth-client-id* ]]; then
  echo -e "${YELLOW}ERROR: GOOGLE_OAUTH_CLIENT_ID must be set to a real OAuth Web Client ID in ${ENV_FILE}.${NC}"
  exit 1
fi
if [ "${CUSTOM_DOMAIN}" = "www.your-domain.com" ]; then
  echo -e "${YELLOW}ERROR: CUSTOM_DOMAIN is still set to the sample placeholder 'www.your-domain.com'. Set your real domain or leave it blank.${NC}"
  exit 1
fi
if [ "${OWNER_EMAIL}" = "you@example.com" ]; then
  echo -e "${YELLOW}ERROR: OWNER_EMAIL is still set to the sample placeholder 'you@example.com'.${NC}"
  exit 1
fi

# --- Temp File Cleanup ---
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "${TMP_DIR}"' EXIT

ensure_secret_value() {
  local secret_name="$1"
  local secret_value="$2"

  if ! gcloud secrets describe "${secret_name}" --project="${GCLOUD_PROJECT}" > /dev/null 2>&1; then
    echo "Creating secret ${secret_name}..."
    gcloud secrets create "${secret_name}" \
      --replication-policy="automatic" \
      --project="${GCLOUD_PROJECT}" > /dev/null
  fi

  if ! gcloud secrets versions describe latest --secret="${secret_name}" --project="${GCLOUD_PROJECT}" > /dev/null 2>&1; then
    echo "Adding initial version to secret ${secret_name}..."
    printf '%s' "${secret_value}" | gcloud secrets versions add "${secret_name}" \
      --data-file=- \
      --project="${GCLOUD_PROJECT}" > /dev/null
    return
  fi

  local current_value
  current_value="$(gcloud secrets versions access latest --secret="${secret_name}" --project="${GCLOUD_PROJECT}")"
  if [ "${current_value}" != "${secret_value}" ]; then
    local prev_version
    prev_version="$(gcloud secrets versions describe latest --secret="${secret_name}" --project="${GCLOUD_PROJECT}" --format='value(name.basename())' 2>/dev/null || true)"
    echo "Updating secret ${secret_name}..."
    printf '%s' "${secret_value}" | gcloud secrets versions add "${secret_name}" \
      --data-file=- \
      --project="${GCLOUD_PROJECT}" > /dev/null
    if [ -n "${prev_version}" ]; then
      gcloud secrets versions destroy "${prev_version}" \
        --secret="${secret_name}" \
        --project="${GCLOUD_PROJECT}" \
        --quiet > /dev/null 2>&1 || true
    fi
  else
    echo "Secret ${secret_name} is already up to date."
  fi
}

echo "--------------------------------------------------"
echo -e "Starting GCP Deployment for Project: ${GREEN}${GCLOUD_PROJECT}${NC} (backend: ${GREEN}${BACKEND}${NC})"
if [ -n "${CUSTOM_DOMAIN}" ]; then
  echo -e "Service: ${GREEN}${SERVICE_NAME}${NC} (${GCP_REGION}) -> https://${CUSTOM_DOMAIN}"
else
  echo -e "Service: ${GREEN}${SERVICE_NAME}${NC} (${GCP_REGION}) -> Cloud Run default URL"
fi
echo "--------------------------------------------------"

# --- Step 1: Enable Required APIs & Verify Firestore DB ---
echo -e "\n${BLUE}STEP 1/6: Enabling required GCP APIs...${NC}"
gcloud services enable \
  run.googleapis.com \
  artifactregistry.googleapis.com \
  iam.googleapis.com \
  aiplatform.googleapis.com \
  firestore.googleapis.com \
  secretmanager.googleapis.com \
  --project="${GCLOUD_PROJECT}"

if ! gcloud firestore databases describe --database="${SAT_FIREBASE_DB}" --project="${GCLOUD_PROJECT}" > /dev/null 2>&1; then
  echo -e "${YELLOW}ERROR: Firestore database '${SAT_FIREBASE_DB}' does not exist in project '${GCLOUD_PROJECT}'.${NC}"
  echo "Create it once with:"
  echo "  gcloud firestore databases create --database=${SAT_FIREBASE_DB} --location=nam5 --type=firestore-native --project=${GCLOUD_PROJECT}"
  exit 1
fi

# --- Step 2: Configure Docker, Artifact Registry & Cleanup Policy ---
echo -e "\n${BLUE}STEP 2/6: Configuring Docker and Artifact Registry...${NC}"
gcloud auth configure-docker "${GCP_REGION}-docker.pkg.dev" --quiet

if ! gcloud artifacts repositories describe "${ARTIFACT_REPO}" --location="${GCP_REGION}" --project="${GCLOUD_PROJECT}" > /dev/null 2>&1; then
  echo "Creating Artifact Registry repository ${ARTIFACT_REPO}..."
  gcloud artifacts repositories create "${ARTIFACT_REPO}" \
    --repository-format=docker \
    --location="${GCP_REGION}" \
    --project="${GCLOUD_PROJECT}" \
    --description="Docker repository for Connections Game"
fi

# Keep recent tagged images and prune older versions to stay within Artifact Registry free tier
CLEANUP_POLICY_FILE="${TMP_DIR}/cleanup-policy.json"
cat <<'EOF' > "${CLEANUP_POLICY_FILE}"
[
  {
    "name": "delete-old-versions",
    "action": { "type": "Delete" },
    "condition": { "tagState": "ANY", "olderThan": "604800s" }
  },
  {
    "name": "keep-recent-versions",
    "action": { "type": "Keep" },
    "mostRecentVersions": { "keepCount": 3 }
  }
]
EOF
gcloud artifacts repositories set-cleanup-policies "${ARTIFACT_REPO}" \
  --location="${GCP_REGION}" \
  --project="${GCLOUD_PROJECT}" \
  --policy="${CLEANUP_POLICY_FILE}" \
  --quiet > /dev/null

# --- Step 3: Ensure Secrets Exist in Secret Manager ---
echo -e "\n${BLUE}STEP 3/6: Ensuring secrets exist in Secret Manager...${NC}"
if ! gcloud secrets describe "${SESSION_SECRET_NAME}" --project="${GCLOUD_PROJECT}" > /dev/null 2>&1; then
  echo "Creating secret ${SESSION_SECRET_NAME}..."
  gcloud secrets create "${SESSION_SECRET_NAME}" \
    --replication-policy="automatic" \
    --project="${GCLOUD_PROJECT}" > /dev/null
fi
if ! gcloud secrets versions describe latest --secret="${SESSION_SECRET_NAME}" --project="${GCLOUD_PROJECT}" > /dev/null 2>&1; then
  echo "Generating initial session signing secret..."
  openssl rand -hex 32 | tr -d '\n' | gcloud secrets versions add "${SESSION_SECRET_NAME}" \
    --data-file=- \
    --project="${GCLOUD_PROJECT}" > /dev/null
else
  echo "Secret ${SESSION_SECRET_NAME} already exists (preserving active user sessions)."
fi

if [ -n "${ACCESS_REQUEST_WEBHOOK_URL}" ]; then
  ensure_secret_value "${WEBHOOK_URL_SECRET_NAME}" "${ACCESS_REQUEST_WEBHOOK_URL}"
fi
if [ -n "${ACCESS_REQUEST_WEBHOOK_TOKEN}" ]; then
  ensure_secret_value "${WEBHOOK_TOKEN_SECRET_NAME}" "${ACCESS_REQUEST_WEBHOOK_TOKEN}"
fi

# --- Step 4: Configure Service Account & Least-Privilege IAM ---
echo -e "\n${BLUE}STEP 4/6: Ensuring Service Account and IAM roles...${NC}"
BACKEND_SERVICE_ACCOUNT="${BACKEND_SA_NAME}@${GCLOUD_PROJECT}.iam.gserviceaccount.com"
SA_CREATED=false
if ! gcloud iam service-accounts describe "${BACKEND_SERVICE_ACCOUNT}" --project="${GCLOUD_PROJECT}" > /dev/null 2>&1; then
  echo "Creating service account ${BACKEND_SERVICE_ACCOUNT}..."
  gcloud iam service-accounts create "${BACKEND_SA_NAME}" \
    --display-name="Connections Backend Service Account" \
    --project="${GCLOUD_PROJECT}"
  SA_CREATED=true
fi

# Wait briefly for newly created service account IAM propagation
if [ "${SA_CREATED}" = "true" ]; then
  echo "Waiting briefly for new service account propagation..."
  sleep 5
fi

bind_project_role() {
  local role="$1"
  local attempt
  for attempt in 1 2 3; do
    if gcloud projects add-iam-policy-binding "${GCLOUD_PROJECT}" \
      --member="serviceAccount:${BACKEND_SERVICE_ACCOUNT}" \
      --role="${role}" --condition=None --quiet > /dev/null 2>&1; then
      return 0
    fi
    sleep 3
  done
  gcloud projects add-iam-policy-binding "${GCLOUD_PROJECT}" \
    --member="serviceAccount:${BACKEND_SERVICE_ACCOUNT}" \
    --role="${role}" --condition=None --quiet > /dev/null
}

bind_project_role "roles/aiplatform.user"
bind_project_role "roles/datastore.user"

gcloud secrets add-iam-policy-binding "${SESSION_SECRET_NAME}" \
  --project="${GCLOUD_PROJECT}" \
  --member="serviceAccount:${BACKEND_SERVICE_ACCOUNT}" \
  --role='roles/secretmanager.secretAccessor' --quiet > /dev/null

if [ -n "${ACCESS_REQUEST_WEBHOOK_URL}" ]; then
  gcloud secrets add-iam-policy-binding "${WEBHOOK_URL_SECRET_NAME}" \
    --project="${GCLOUD_PROJECT}" \
    --member="serviceAccount:${BACKEND_SERVICE_ACCOUNT}" \
    --role='roles/secretmanager.secretAccessor' --quiet > /dev/null
fi

if [ -n "${ACCESS_REQUEST_WEBHOOK_TOKEN}" ]; then
  gcloud secrets add-iam-policy-binding "${WEBHOOK_TOKEN_SECRET_NAME}" \
    --project="${GCLOUD_PROJECT}" \
    --member="serviceAccount:${BACKEND_SERVICE_ACCOUNT}" \
    --role='roles/secretmanager.secretAccessor' --quiet > /dev/null
fi

DEPLOYER_ACCOUNT="$(gcloud config get-value account 2>/dev/null || true)"
if [ -n "${DEPLOYER_ACCOUNT}" ]; then
  if [[ "${DEPLOYER_ACCOUNT}" == *.gserviceaccount.com ]]; then
    DEPLOYER_MEMBER="serviceAccount:${DEPLOYER_ACCOUNT}"
  else
    DEPLOYER_MEMBER="user:${DEPLOYER_ACCOUNT}"
  fi
  gcloud iam service-accounts add-iam-policy-binding "${BACKEND_SERVICE_ACCOUNT}" \
    --member="${DEPLOYER_MEMBER}" \
    --role="roles/iam.serviceAccountUser" --project="${GCLOUD_PROJECT}" --quiet > /dev/null
fi

# --- Step 5: Build & Deploy Single Unified Cloud Run Service ---
echo -e "\n${BLUE}STEP 5/6: Building and Deploying Unified Cloud Run Service...${NC}"
GIT_SHA="$(git rev-parse --short HEAD 2>/dev/null || echo local)"
IMAGE_TAG="${GIT_SHA}-${BACKEND}-$(date -u +%Y%m%d%H%M%S)"
IMAGE_REPO="${GCP_REGION}-docker.pkg.dev/${GCLOUD_PROJECT}/${ARTIFACT_REPO}/${SERVICE_NAME}"
IMAGE_URI="${IMAGE_REPO}:${IMAGE_TAG}"

BUILD_ARGS=(--build-arg "BACKEND=${BACKEND}")
if [ -f "backend/api/src/api/resources/examples.local.json" ]; then
  echo -e "${BLUE}INFO: Local examples.local.json detected — opting in via INCLUDE_LOCAL_EXAMPLES=true.${NC}"
  BUILD_ARGS+=(--build-arg "INCLUDE_LOCAL_EXAMPLES=true")
fi
if [ -n "${VITE_SOURCE_URL:-}" ]; then
  BUILD_ARGS+=(--build-arg "VITE_SOURCE_URL=${VITE_SOURCE_URL}")
fi

docker buildx build \
  --platform linux/amd64 \
  "${BUILD_ARGS[@]}" \
  --tag "${IMAGE_URI}" \
  --tag "${IMAGE_REPO}:latest" \
  --load .
docker push "${IMAGE_URI}"
docker push "${IMAGE_REPO}:latest"

IMAGE_DIGEST="$(gcloud artifacts docker images describe "${IMAGE_URI}" --project="${GCLOUD_PROJECT}" --format='value(image_summary.digest)' 2>/dev/null || true)"
if [ -n "${IMAGE_DIGEST}" ]; then
  DEPLOY_IMAGE="${IMAGE_REPO}@${IMAGE_DIGEST}"
else
  DEPLOY_IMAGE="${IMAGE_URI}"
fi

BOOTSTRAP_ALLOWED_USERS="[]"
if [ -n "${OWNER_EMAIL}" ]; then
  BOOTSTRAP_ALLOWED_USERS="[\"${OWNER_EMAIL}\"]"
fi

if [ -n "${ADMIN_EMAILS}" ]; then
  DEPLOY_ADMIN_EMAILS="${ADMIN_EMAILS}"
elif [ -n "${OWNER_EMAIL}" ]; then
  DEPLOY_ADMIN_EMAILS="[\"${OWNER_EMAIL}\"]"
else
  DEPLOY_ADMIN_EMAILS="[]"
fi

EXISTING_SERVICE_URL="$(gcloud run services describe "${SERVICE_NAME}" --region="${GCP_REGION}" --project="${GCLOUD_PROJECT}" --format='value(status.url)' 2>/dev/null || true)"
if [ -n "${CUSTOM_DOMAIN}" ]; then
  DEPLOY_ALLOWED_HOSTS="[\"https://${CUSTOM_DOMAIN}\"]"
elif [ -n "${EXISTING_SERVICE_URL}" ]; then
  DEPLOY_ALLOWED_HOSTS="[\"${EXISTING_SERVICE_URL}\"]"
else
  DEPLOY_ALLOWED_HOSTS="[]"
fi

# Write env vars to a temporary YAML file (avoids delimiter/escaping bugs completely)
ENV_VARS_FILE="${TMP_DIR}/cloudrun-env.yaml"
python3 - "${ENV_VARS_FILE}" <<PY
import json, os, sys

env_map = {
    "DEPLOYMENT_ENV": "gcp",
    "FORWARDED_ALLOW_IPS": "*",
    "GCLOUD_PROJECT": os.environ["GCLOUD_PROJECT"],
    "GCLOUD_LOCATION": os.environ.get("GCLOUD_LOCATION") or "global",
    "SAT_FIREBASE_DB": os.environ["SAT_FIREBASE_DB"],
    "GOOGLE_OAUTH_CLIENT_ID": os.environ["GOOGLE_OAUTH_CLIENT_ID"],
    "ALLOWED_HOSTS": """${DEPLOY_ALLOWED_HOSTS}""",
    "ALLOWED_USERS": """${BOOTSTRAP_ALLOWED_USERS}""",
    "ADMIN_EMAILS": """${DEPLOY_ADMIN_EMAILS}""",
}

# Forward optional runtime model/tuning overrides from .env when set
optional_keys = [
    "MODEL_NAME",
    "MODEL_THINKING_LEVEL",
    "MODEL_GENERATION_TEMPERATURE",
    "MAX_CREATION_RETRIES",
    "SESSION_TTL_DAYS",
    "ALLOWLIST_CACHE_TTL_SECONDS",
]
for key in optional_keys:
    val = os.environ.get(key, "").strip()
    if val:
        env_map[key] = val

with open(sys.argv[1], "w", encoding="utf-8") as f:
    for k, v in env_map.items():
        f.write(f"{k}: {json.dumps(str(v))}\n")
PY

SECRETS_ARG="SESSION_SECRET=${SESSION_SECRET_NAME}:latest"
if [ -n "${ACCESS_REQUEST_WEBHOOK_URL}" ]; then
  SECRETS_ARG="${SECRETS_ARG},ACCESS_REQUEST_WEBHOOK_URL=${WEBHOOK_URL_SECRET_NAME}:latest"
fi
if [ -n "${ACCESS_REQUEST_WEBHOOK_TOKEN}" ]; then
  SECRETS_ARG="${SECRETS_ARG},ACCESS_REQUEST_WEBHOOK_TOKEN=${WEBHOOK_TOKEN_SECRET_NAME}:latest"
fi

gcloud run deploy "${SERVICE_NAME}" \
  --project="${GCLOUD_PROJECT}" \
  --image="${DEPLOY_IMAGE}" \
  --region="${GCP_REGION}" \
  --allow-unauthenticated \
  --ingress=all \
  --min-instances=0 \
  --max-instances="${MAX_INSTANCES}" \
  --memory="${CLOUD_RUN_MEMORY}" \
  --cpu="${CLOUD_RUN_CPU}" \
  --cpu-boost \
  --concurrency="${CLOUD_RUN_CONCURRENCY}" \
  --timeout="${CLOUD_RUN_TIMEOUT}" \
  --service-account="${BACKEND_SERVICE_ACCOUNT}" \
  --set-secrets="${SECRETS_ARG}" \
  --env-vars-file="${ENV_VARS_FILE}"

SERVICE_URL="$(gcloud run services describe "${SERVICE_NAME}" --region="${GCP_REGION}" --project="${GCLOUD_PROJECT}" --format='value(status.url)')"
echo -e "Cloud Run URL: ${GREEN}${SERVICE_URL}${NC}"

# If deploying without a custom domain for the first time, update ALLOWED_HOSTS with the newly assigned Cloud Run URL.
if [ -z "${CUSTOM_DOMAIN}" ] && [ "${DEPLOY_ALLOWED_HOSTS}" != "[\"${SERVICE_URL}\"]" ]; then
  echo "Updating ALLOWED_HOSTS to ${SERVICE_URL}..."
  gcloud run services update "${SERVICE_NAME}" \
    --project="${GCLOUD_PROJECT}" \
    --region="${GCP_REGION}" \
    --update-env-vars="^|^ALLOWED_HOSTS=[\"${SERVICE_URL}\"]" > /dev/null
fi

# --- Step 6: Map Custom Domain (Optional, Idempotent, Free Google-Managed SSL) ---
if [ -n "${CUSTOM_DOMAIN}" ]; then
  echo -e "\n${BLUE}STEP 6/6: Checking Cloud Run custom domain mapping for ${CUSTOM_DOMAIN}...${NC}"
  if gcloud beta run domain-mappings describe --domain="${CUSTOM_DOMAIN}" --region="${GCP_REGION}" --project="${GCLOUD_PROJECT}" > /dev/null 2>&1; then
    echo "Domain mapping for ${CUSTOM_DOMAIN} already exists."
    gcloud beta run domain-mappings describe --domain="${CUSTOM_DOMAIN}" --region="${GCP_REGION}" --project="${GCLOUD_PROJECT}" \
      --format='table(status.conditions[].type,status.conditions[].status,status.conditions[].message)'
  else
    BASE_DOMAIN="${CUSTOM_DOMAIN#www.}"
    echo "Creating Cloud Run domain mapping for ${CUSTOM_DOMAIN}..."
    if gcloud beta run domain-mappings create \
      --service="${SERVICE_NAME}" \
      --domain="${CUSTOM_DOMAIN}" \
      --region="${GCP_REGION}" \
      --project="${GCLOUD_PROJECT}"; then
      echo -e "${YELLOW}Action required (one-time): Update your DNS for ${CUSTOM_DOMAIN} to a CNAME pointing to ghs.googlehosted.com.${NC}"
    else
      echo -e "${YELLOW}NOTICE: Could not create domain mapping yet (usually means ${BASE_DOMAIN} needs domain ownership verification).${NC}"
      echo "Verify ownership in Google Search Console (https://search.google.com/search-console) or run:"
      echo "  gcloud domains verify ${BASE_DOMAIN} --project=${GCLOUD_PROJECT}"
      echo "Then re-run 'bash deploy.sh'."
    fi
  fi
else
  echo -e "\n${BLUE}STEP 6/6: CUSTOM_DOMAIN not set — skipping custom domain mapping.${NC}"
fi

echo "--------------------------------------------------"
echo -e "${GREEN}Deployment Complete!${NC}"
if [ -n "${CUSTOM_DOMAIN}" ]; then
  echo "App URL (custom domain): https://${CUSTOM_DOMAIN}"
fi
echo "App URL (Cloud Run):     ${SERVICE_URL}"
echo "--------------------------------------------------"
