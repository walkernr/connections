#!/bin/bash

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

# --- Load Configuration ---
ENV_FILE="${ENV_FILE:-.env}"
if [ -f "${ENV_FILE}" ]; then
  echo -e "${BLUE}INFO: Loading deployment configuration from ${ENV_FILE}...${NC}"
  set -a
  # shellcheck disable=SC1090
  source "${ENV_FILE}"
  set +a
else
  echo -e "${YELLOW}ERROR: ${ENV_FILE} not found. Copy .env.sample to .env and fill in your values.${NC}"
  exit 1
fi

if [ -z "${GCLOUD_PROJECT:-}" ]; then
  echo -e "${YELLOW}ERROR: GCLOUD_PROJECT must be set in ${ENV_FILE}.${NC}"
  exit 1
fi

export CLOUDSDK_CORE_PROJECT="${GCLOUD_PROJECT}"
GCP_REGION="${GCP_REGION:-us-central1}"
ARTIFACT_REPO="${ARTIFACT_REPO:-connections-repo}"
CUSTOM_DOMAIN="${CUSTOM_DOMAIN:-}"
SERVICE_NAME="${SERVICE_NAME:-connections-app}"
MAX_INSTANCES="${MAX_INSTANCES:-2}"
BACKEND_SA_NAME="${BACKEND_SA_NAME:-connections-backend-sa}"
SESSION_SECRET_NAME="${SESSION_SECRET_NAME:-connections-session-secret}"
WEBHOOK_TOKEN_SECRET_NAME="${WEBHOOK_TOKEN_SECRET_NAME:-connections-webhook-token}"
SAT_FIREBASE_DB="${SAT_FIREBASE_DB:-connections-sat}"
GOOGLE_OAUTH_CLIENT_ID="${GOOGLE_OAUTH_CLIENT_ID:-}"
OWNER_EMAIL="${OWNER_EMAIL:-}"
ADMIN_EMAILS="${ADMIN_EMAILS:-}"
ACCESS_REQUEST_WEBHOOK_URL="${ACCESS_REQUEST_WEBHOOK_URL:-}"
ACCESS_REQUEST_WEBHOOK_TOKEN="${ACCESS_REQUEST_WEBHOOK_TOKEN:-}"

if [ -z "${GOOGLE_OAUTH_CLIENT_ID}" ]; then
  echo -e "${YELLOW}ERROR: GOOGLE_OAUTH_CLIENT_ID must be set in ${ENV_FILE}.${NC}"
  exit 1
fi

echo "--------------------------------------------------"
echo -e "Starting GCP Deployment for Project: ${GREEN}${GCLOUD_PROJECT}${NC}"
if [ -n "${CUSTOM_DOMAIN}" ]; then
  echo -e "Service: ${GREEN}${SERVICE_NAME}${NC} (${GCP_REGION}) -> https://${CUSTOM_DOMAIN}"
else
  echo -e "Service: ${GREEN}${SERVICE_NAME}${NC} (${GCP_REGION}) -> Cloud Run default URL"
fi
echo "--------------------------------------------------"

# --- Step 1: Enable Required APIs ---
echo -e "\n${BLUE}STEP 1/6: Enabling required GCP APIs...${NC}"
gcloud services enable \
  run.googleapis.com \
  artifactregistry.googleapis.com \
  iam.googleapis.com \
  aiplatform.googleapis.com \
  firestore.googleapis.com \
  secretmanager.googleapis.com

# --- Step 2: Configure Docker, Artifact Registry & Cleanup Policy ---
echo -e "\n${BLUE}STEP 2/6: Configuring Docker and Artifact Registry...${NC}"
gcloud auth configure-docker "${GCP_REGION}-docker.pkg.dev" --quiet

if ! gcloud artifacts repositories describe "${ARTIFACT_REPO}" --location="${GCP_REGION}" > /dev/null 2>&1; then
  echo "Creating Artifact Registry repository ${ARTIFACT_REPO}..."
  gcloud artifacts repositories create "${ARTIFACT_REPO}" \
    --repository-format=docker \
    --location="${GCP_REGION}" \
    --description="Docker repository for Connections Game"
fi

# Apply an idempotent cleanup policy to keep image storage within the free tier
CLEANUP_POLICY_FILE="$(mktemp)"
trap 'rm -f "${CLEANUP_POLICY_FILE}"' EXIT
cat <<'EOF' > "${CLEANUP_POLICY_FILE}"
[
  {
    "name": "delete-old-untagged",
    "action": { "type": "Delete" },
    "condition": { "tagState": "UNTAGGED", "olderThan": "604800s" }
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
  --policy="${CLEANUP_POLICY_FILE}" \
  --quiet > /dev/null

# --- Step 3: Ensure Session Signing Secret Exists in Secret Manager ---
echo -e "\n${BLUE}STEP 3/6: Ensuring session signing secret exists in Secret Manager...${NC}"
if ! gcloud secrets describe "${SESSION_SECRET_NAME}" --project="${GCLOUD_PROJECT}" > /dev/null 2>&1; then
  echo "Creating secret ${SESSION_SECRET_NAME}..."
  gcloud secrets create "${SESSION_SECRET_NAME}" \
    --replication-policy="automatic" \
    --project="${GCLOUD_PROJECT}"
  openssl rand -hex 32 | tr -d '\n' | gcloud secrets versions add "${SESSION_SECRET_NAME}" \
    --data-file=- \
    --project="${GCLOUD_PROJECT}"
else
  echo "Secret ${SESSION_SECRET_NAME} already exists (preserving active user sessions)."
fi

if [ -n "${ACCESS_REQUEST_WEBHOOK_TOKEN}" ]; then
  if ! gcloud secrets describe "${WEBHOOK_TOKEN_SECRET_NAME}" --project="${GCLOUD_PROJECT}" > /dev/null 2>&1; then
    echo "Creating secret ${WEBHOOK_TOKEN_SECRET_NAME}..."
    gcloud secrets create "${WEBHOOK_TOKEN_SECRET_NAME}" \
      --replication-policy="automatic" \
      --project="${GCLOUD_PROJECT}"
    printf '%s' "${ACCESS_REQUEST_WEBHOOK_TOKEN}" | gcloud secrets versions add "${WEBHOOK_TOKEN_SECRET_NAME}" \
      --data-file=- \
      --project="${GCLOUD_PROJECT}"
  else
    CURRENT_WEBHOOK_TOKEN="$(gcloud secrets versions access latest --secret="${WEBHOOK_TOKEN_SECRET_NAME}" --project="${GCLOUD_PROJECT}" 2>/dev/null || true)"
    if [ "${CURRENT_WEBHOOK_TOKEN}" != "${ACCESS_REQUEST_WEBHOOK_TOKEN}" ]; then
      echo "Updating secret ${WEBHOOK_TOKEN_SECRET_NAME}..."
      printf '%s' "${ACCESS_REQUEST_WEBHOOK_TOKEN}" | gcloud secrets versions add "${WEBHOOK_TOKEN_SECRET_NAME}" \
        --data-file=- \
        --project="${GCLOUD_PROJECT}"
    else
      echo "Secret ${WEBHOOK_TOKEN_SECRET_NAME} is already up to date."
    fi
  fi
fi

# --- Step 4: Configure Service Account & Least-Privilege IAM ---
echo -e "\n${BLUE}STEP 4/6: Ensuring Service Account and IAM roles...${NC}"
BACKEND_SERVICE_ACCOUNT="${BACKEND_SA_NAME}@${GCLOUD_PROJECT}.iam.gserviceaccount.com"
if ! gcloud iam service-accounts describe "${BACKEND_SERVICE_ACCOUNT}" --project="${GCLOUD_PROJECT}" > /dev/null 2>&1; then
  echo "Creating service account ${BACKEND_SERVICE_ACCOUNT}..."
  gcloud iam service-accounts create "${BACKEND_SA_NAME}" \
    --display-name="Connections Backend Service Account" \
    --project="${GCLOUD_PROJECT}"
fi

gcloud projects add-iam-policy-binding "${GCLOUD_PROJECT}" \
  --member="serviceAccount:${BACKEND_SERVICE_ACCOUNT}" \
  --role='roles/aiplatform.user' --condition=None --quiet > /dev/null

gcloud projects add-iam-policy-binding "${GCLOUD_PROJECT}" \
  --member="serviceAccount:${BACKEND_SERVICE_ACCOUNT}" \
  --role='roles/datastore.user' --condition=None --quiet > /dev/null

gcloud secrets add-iam-policy-binding "${SESSION_SECRET_NAME}" \
  --project="${GCLOUD_PROJECT}" \
  --member="serviceAccount:${BACKEND_SERVICE_ACCOUNT}" \
  --role='roles/secretmanager.secretAccessor' --quiet > /dev/null

if [ -n "${ACCESS_REQUEST_WEBHOOK_TOKEN}" ]; then
  gcloud secrets add-iam-policy-binding "${WEBHOOK_TOKEN_SECRET_NAME}" \
    --project="${GCLOUD_PROJECT}" \
    --member="serviceAccount:${BACKEND_SERVICE_ACCOUNT}" \
    --role='roles/secretmanager.secretAccessor' --quiet > /dev/null
fi

DEPLOYER_ACCOUNT="$(gcloud config get-value account 2>/dev/null || true)"
if [ -n "${DEPLOYER_ACCOUNT}" ]; then
  gcloud iam service-accounts add-iam-policy-binding "${BACKEND_SERVICE_ACCOUNT}" \
    --member="user:${DEPLOYER_ACCOUNT}" \
    --role="roles/iam.serviceAccountUser" --project="${GCLOUD_PROJECT}" --quiet > /dev/null
fi

# --- Step 5: Build & Deploy Single Unified Cloud Run Service ---
echo -e "\n${BLUE}STEP 5/6: Building and Deploying Unified Cloud Run Service...${NC}"
MVN_BIN="${MVN_BIN:-$(command -v mvnd || command -v mvn || true)}"
if [ -z "${MVN_BIN}" ]; then
  echo -e "${YELLOW}ERROR: Neither 'mvnd' nor 'mvn' found in PATH. Install Apache Maven or Maven Daemon (mvnd).${NC}"
  exit 1
fi
IMAGE_URI="${GCP_REGION}-docker.pkg.dev/${GCLOUD_PROJECT}/${ARTIFACT_REPO}/${SERVICE_NAME}:latest"
"${MVN_BIN}" clean install -P gcp-build -Ddocker.image.uri="${IMAGE_URI}" -pl docker/app-docker -am
docker push "${IMAGE_URI}"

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

EXISTING_SERVICE_URL="$(gcloud run services describe "${SERVICE_NAME}" --region="${GCP_REGION}" --format='value(status.url)' 2>/dev/null || true)"
if [ -n "${CUSTOM_DOMAIN}" ]; then
  DEPLOY_ALLOWED_HOSTS="[\"https://${CUSTOM_DOMAIN}\"]"
elif [ -n "${EXISTING_SERVICE_URL}" ]; then
  DEPLOY_ALLOWED_HOSTS="[\"${EXISTING_SERVICE_URL}\"]"
else
  DEPLOY_ALLOWED_HOSTS="[]"
fi

ENV_VARS="^|^DEPLOYMENT_ENV=gcp|GCLOUD_PROJECT=${GCLOUD_PROJECT}|GCLOUD_LOCATION=${VERTEX_LOCATION:-${GCLOUD_LOCATION:-global}}|SAT_FIREBASE_DB=${SAT_FIREBASE_DB}|GOOGLE_OAUTH_CLIENT_ID=${GOOGLE_OAUTH_CLIENT_ID}|ALLOWED_HOSTS=${DEPLOY_ALLOWED_HOSTS}|ALLOWED_USERS=${BOOTSTRAP_ALLOWED_USERS}|ADMIN_EMAILS=${DEPLOY_ADMIN_EMAILS}"
if [ -n "${ACCESS_REQUEST_WEBHOOK_URL}" ]; then
  ENV_VARS="${ENV_VARS}|ACCESS_REQUEST_WEBHOOK_URL=${ACCESS_REQUEST_WEBHOOK_URL}"
fi

SECRETS_ARG="SESSION_SECRET=${SESSION_SECRET_NAME}:latest"
if [ -n "${ACCESS_REQUEST_WEBHOOK_TOKEN}" ]; then
  SECRETS_ARG="${SECRETS_ARG},ACCESS_REQUEST_WEBHOOK_TOKEN=${WEBHOOK_TOKEN_SECRET_NAME}:latest"
fi

gcloud run deploy "${SERVICE_NAME}" \
  --image="${IMAGE_URI}" \
  --region="${GCP_REGION}" \
  --allow-unauthenticated \
  --ingress=all \
  --max-instances="${MAX_INSTANCES}" \
  --service-account="${BACKEND_SERVICE_ACCOUNT}" \
  --set-secrets="${SECRETS_ARG}" \
  --set-env-vars="${ENV_VARS}"

SERVICE_URL="$(gcloud run services describe "${SERVICE_NAME}" --region="${GCP_REGION}" --format='value(status.url)')"
echo -e "Cloud Run URL: ${GREEN}${SERVICE_URL}${NC}"

# If deploying without a custom domain for the first time, update ALLOWED_HOSTS with the newly assigned Cloud Run URL.
if [ -z "${CUSTOM_DOMAIN}" ] && [ "${DEPLOY_ALLOWED_HOSTS}" != "[\"${SERVICE_URL}\"]" ]; then
  echo "Updating ALLOWED_HOSTS to ${SERVICE_URL}..."
  gcloud run services update "${SERVICE_NAME}" \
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
