#!/bin/bash

# This script deploys the application using a Global External HTTPS Load Balancer
# with content-based routing to the appropriate frontend and backend services.

# --- Configuration & Safety ---
set -e
set -u
set -o pipefail

# --- Color Definitions ---
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# --- Load Configuration ---
echo -e "${BLUE}INFO: Loading deployment configuration from gcp.env...${NC}"
if [ -f gcp.env ]; then
  export $(cat gcp.env | sed 's/#.*//g' | xargs)
else
  echo -e "${YELLOW}ERROR: gcp.env file not found. Please create it before running.${NC}"
  exit 1
fi

# Ensure gcloud commands use the project from gcp.env, regardless of the active config
export CLOUDSDK_CORE_PROJECT=${GCLOUD_PROJECT}

if [ -z "${IAP_OAUTH_CLIENT_ID:-}" ] || [ -z "${IAP_OAUTH_CLIENT_SECRET:-}" ]; then
  echo -e "${YELLOW}ERROR: IAP_OAUTH_CLIENT_ID and IAP_OAUTH_CLIENT_SECRET must be set in gcp.env${NC}"
  exit 1
fi

echo "--------------------------------------------------"
echo -e "🚀 ${GREEN}Starting GCP Deployment for Project: ${GCLOUD_PROJECT}${NC}"
echo "--------------------------------------------------"

# --- Step 1: Enable APIs ---
echo -e "\n${BLUE}STEP 1/10: Enabling required GCP APIs...${NC}"
gcloud services enable run.googleapis.com iap.googleapis.com compute.googleapis.com artifactregistry.googleapis.com vpcaccess.googleapis.com iam.googleapis.com aiplatform.googleapis.com

# --- Step 2: Create VPC Connector and Firewall Rule ---
echo -e "\n${BLUE}STEP 2/10: Ensuring network components exist...${NC}"
if ! gcloud compute networks vpc-access connectors describe connections-connector --region ${GCP_REGION} > /dev/null 2>&1; then
    gcloud compute networks vpc-access connectors create connections-connector --network default --region ${GCP_REGION} --range 10.8.0.0/28
fi
if ! gcloud compute firewall-rules describe allow-iap-and-health-checks > /dev/null 2>&1; then
    gcloud compute firewall-rules create allow-iap-and-health-checks --network=default --action=allow --direction=ingress --source-ranges=130.211.0.0/22,35.191.0.0/16 --rules=tcp
fi

# --- Step 2.5: Configure Docker Authentication and Artifact Registry ---
echo -e "\n${BLUE}STEP 2.5/10: Configuring Docker and Artifact Registry...${NC}"
gcloud auth configure-docker ${GCP_REGION}-docker.pkg.dev --quiet

if ! gcloud artifacts repositories describe ${ARTIFACT_REPO} --location=${GCP_REGION} > /dev/null 2>&1; then
    echo "Creating Artifact Registry repository ${ARTIFACT_REPO}..."
    gcloud artifacts repositories create ${ARTIFACT_REPO} \
        --repository-format=docker \
        --location=${GCP_REGION} \
        --description="Docker repository for Connections Game"
fi

# --- Step 2.6: Configure Backend Service Account ---
echo -e "\n${BLUE}STEP 2.6/10: Ensuring Backend Service Account exists with Vertex AI permissions...${NC}"
BACKEND_SA_NAME="${BACKEND_SA_NAME:-connections-backend-sa}"
BACKEND_SERVICE_ACCOUNT="${BACKEND_SA_NAME}@${GCLOUD_PROJECT}.iam.gserviceaccount.com"
if ! gcloud iam service-accounts describe "${BACKEND_SERVICE_ACCOUNT}" --project="${GCLOUD_PROJECT}" > /dev/null 2>&1; then
    echo "Creating backend service account ${BACKEND_SERVICE_ACCOUNT}..."
    gcloud iam service-accounts create "${BACKEND_SA_NAME}" \
        --display-name="Connections Backend Service Account" \
        --project="${GCLOUD_PROJECT}"
fi

# Grant Vertex AI User and Firestore/Datastore roles to backend service account
echo "Granting roles to backend service account..."
gcloud projects add-iam-policy-binding "${GCLOUD_PROJECT}" \
    --member="serviceAccount:${BACKEND_SERVICE_ACCOUNT}" \
    --role='roles/aiplatform.user' --condition=None --quiet > /dev/null
gcloud projects add-iam-policy-binding "${GCLOUD_PROJECT}" \
    --member="serviceAccount:${BACKEND_SERVICE_ACCOUNT}" \
    --role='roles/datastore.user' --condition=None --quiet > /dev/null

# Allow deployer to act as the backend service account
DEPLOYER_ACCOUNT=$(gcloud config get-value account 2>/dev/null)
if [ -n "${DEPLOYER_ACCOUNT}" ]; then
    gcloud iam service-accounts add-iam-policy-binding "${BACKEND_SERVICE_ACCOUNT}" \
        --member="user:${DEPLOYER_ACCOUNT}" \
        --role="roles/iam.serviceAccountUser" --project="${GCLOUD_PROJECT}" --quiet > /dev/null
fi

# --- Step 3: Build and Deploy Cloud Run Services ---
echo -e "\n${BLUE}STEP 3/10: Building and Deploying Cloud Run Services...${NC}"
# Backend Service
mvnd clean install -P gcp-build -pl docker/backend-docker -am
gcloud run deploy connections-backend --image="${GCP_REGION}-docker.pkg.dev/${GCLOUD_PROJECT}/${ARTIFACT_REPO}/connections-backend:latest" \
  --region="${GCP_REGION}" --no-allow-unauthenticated --ingress=internal-and-cloud-load-balancing \
  --service-account="${BACKEND_SERVICE_ACCOUNT}" \
  --clear-secrets \
  --set-env-vars="DEPLOYMENT_ENV=gcp,GCLOUD_PROJECT=${GCLOUD_PROJECT},GCLOUD_LOCATION=${VERTEX_LOCATION:-${GCLOUD_LOCATION:-global}},ALLOWED_ORIGINS=[\"https://www.connections-walkernr.com\"]"
# Frontend Service
export GCP_FRONTEND_API_URL="/api"
mvnd clean install -P gcp-build -pl docker/frontend-docker -am
gcloud run deploy connections-frontend --image="${GCP_REGION}-docker.pkg.dev/${GCLOUD_PROJECT}/${ARTIFACT_REPO}/connections-frontend:latest" \
  --region="${GCP_REGION}" --no-allow-unauthenticated --ingress=internal-and-cloud-load-balancing

# --- Step 4: Create Static IP Address ---
echo -e "\n${BLUE}STEP 4/10: Provisioning Static IP...${NC}"
if ! gcloud compute addresses describe connections-ip --global > /dev/null 2>&1; then
    gcloud compute addresses create connections-ip --global
fi
IP_ADDRESS=$(gcloud compute addresses describe connections-ip --global --format='value(address)')

# --- Step 5: Create Serverless NEGs for Frontend and Backend ---
echo -e "\n${BLUE}STEP 5/10: Creating Serverless NEGs...${NC}"
if ! gcloud compute network-endpoint-groups describe connections-frontend-neg --region=${GCP_REGION} > /dev/null 2>&1; then
    gcloud compute network-endpoint-groups create connections-frontend-neg --region=${GCP_REGION} --network-endpoint-type=serverless --cloud-run-service=connections-frontend
fi
if ! gcloud compute network-endpoint-groups describe connections-backend-neg --region=${GCP_REGION} > /dev/null 2>&1; then
    gcloud compute network-endpoint-groups create connections-backend-neg --region=${GCP_REGION} --network-endpoint-type=serverless --cloud-run-service=connections-backend
fi

# --- Step 6: Create Backend Services for Frontend and Backend ---
echo -e "\n${BLUE}STEP 6/10: Creating Backend Services...${NC}"
# Frontend Backend Service
if ! gcloud compute backend-services describe connections-frontend-service --global > /dev/null 2>&1; then
    gcloud compute backend-services create connections-frontend-service --global
fi
if ! gcloud compute backend-services describe connections-frontend-service --global | grep -q "connections-frontend-neg"; then
    gcloud compute backend-services add-backend connections-frontend-service --global --network-endpoint-group=connections-frontend-neg --network-endpoint-group-region=${GCP_REGION}
fi
gcloud compute backend-services update connections-frontend-service --global --iap=enabled,oauth2-client-id=${IAP_OAUTH_CLIENT_ID},oauth2-client-secret=${IAP_OAUTH_CLIENT_SECRET}
# API Backend Service
if ! gcloud compute backend-services describe connections-api-service --global > /dev/null 2>&1; then
    gcloud compute backend-services create connections-api-service --global
fi
if ! gcloud compute backend-services describe connections-api-service --global | grep -q "connections-backend-neg"; then
    gcloud compute backend-services add-backend connections-api-service --global --network-endpoint-group=connections-backend-neg --network-endpoint-group-region=${GCP_REGION}
fi
# <<< CHANGE #1: ENABLE IAP ON THE API SERVICE AS WELL >>>
echo "Applying IAP configuration to API service..."
gcloud compute backend-services update connections-api-service --global \
  --iap=enabled,oauth2-client-id=${IAP_OAUTH_CLIENT_ID},oauth2-client-secret=${IAP_OAUTH_CLIENT_SECRET} \
  --session-affinity=GENERATED_COOKIE

# --- Step 7: Create URL Map for Content-Based Routing ---
echo -e "\n${BLUE}STEP 7/10: Creating URL Map...${NC}"
if ! gcloud compute url-maps describe connections-url-map --global > /dev/null 2>&1; then
    gcloud compute url-maps create connections-url-map --default-service connections-frontend-service
    gcloud compute url-maps add-path-matcher connections-url-map --default-service connections-frontend-service \
        --path-matcher-name=api-matcher --path-rules="/api/*=connections-api-service"
fi

# --- Step 8: Create SSL Certificate and Target Proxy ---
echo -e "\n${BLUE}STEP 8/10: Creating SSL Cert and Target Proxy...${NC}"
if ! gcloud compute ssl-certificates describe connections-ssl-cert --global > /dev/null 2>&1; then
    if [ ! -f ./key.pem ] || [ ! -f ./cert.pem ]; then
        openssl req -x509 -newkey rsa:2048 -nodes -keyout key.pem -out cert.pem -subj "/CN=connections"
    fi
    gcloud compute ssl-certificates create connections-ssl-cert --global --private-key=./key.pem --certificate=./cert.pem
fi
if ! gcloud compute target-https-proxies describe connections-target-proxy --global > /dev/null 2>&1; then
    gcloud compute target-https-proxies create connections-target-proxy --url-map=connections-url-map --ssl-certificates=connections-ssl-cert
fi

# --- Step 9: Create Forwarding Rule ---
echo -e "\n${BLUE}STEP 9/10: Creating Forwarding Rule...${NC}"
if ! gcloud compute forwarding-rules describe connections-forwarding-rule --global > /dev/null 2>&1; then
    gcloud compute forwarding-rules create connections-forwarding-rule --global --target-https-proxy=connections-target-proxy --ports=443 --address=connections-ip
fi

# --- Step 10: Grant Permissions ---
echo -e "\n${BLUE}STEP 10/10: Granting final IAM permissions...${NC}"
PROJECT_NUMBER=$(gcloud projects describe ${GCLOUD_PROJECT} --format='value(projectNumber)')
IAP_SERVICE_ACCOUNT="service-${PROJECT_NUMBER}@gcp-sa-iap.iam.gserviceaccount.com"
if ! gcloud iam service-accounts describe ${IAP_SERVICE_ACCOUNT} --project=${GCLOUD_PROJECT} > /dev/null 2>&1; then
    gcloud beta services identity create --service=iap.googleapis.com --project=${GCLOUD_PROJECT}
    sleep 30
fi
# Grant user access to the IAP-protected frontend service
gcloud iap web add-iam-policy-binding --resource-type=backend-services --service=connections-frontend-service \
  --member="user:${IAP_USER_EMAIL}" --role='roles/iap.httpsResourceAccessor'
# <<< CHANGE #2: GRANT USER ACCESS TO THE API SERVICE AS WELL >>>
gcloud iap web add-iam-policy-binding --resource-type=backend-services --service=connections-api-service \
  --member="user:${IAP_USER_EMAIL}" --role='roles/iap.httpsResourceAccessor'

# Grant IAP invoker role to both services
gcloud run services add-iam-policy-binding connections-frontend --region="${GCP_REGION}" \
  --member="serviceAccount:${IAP_SERVICE_ACCOUNT}" --role='roles/run.invoker'
gcloud run services add-iam-policy-binding connections-backend --region="${GCP_REGION}" \
  --member="serviceAccount:${IAP_SERVICE_ACCOUNT}" --role='roles/run.invoker'



# --- Done! ---
echo "--------------------------------------------------"
echo -e "✅ ${GREEN}Deployment Complete!${NC}"
echo -e "${YELLOW}Please wait for the load balancer and SSL certificate to be healthy before testing.${NC}"
echo "Access your private application at your custom domain (e.g., https://connections.your-domain.com)"
echo "--------------------------------------------------"