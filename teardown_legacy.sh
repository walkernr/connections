#!/bin/bash

# Idempotent teardown script for legacy networking resources (~$33/month):
#   - Global External HTTPS Load Balancer (~$18.25/mo)
#   - Unused Serverless VPC Access Connector (~$14-15/mo)
#   - Static IP, Backend Services, Serverless NEGs, SSL certs
#   - Legacy split Cloud Run services (connections-frontend, connections-backend)
#
# Run ONLY AFTER verifying https://www.your-domain.com works on `connections-app`.

set -e
set -u
set -o pipefail

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

AUTO_APPROVE="false"
if [ "${1:-}" = "--yes" ] || [ "${1:-}" = "-y" ]; then
  AUTO_APPROVE="true"
fi

if [ -f gcp.env ]; then
  set -a
  # shellcheck disable=SC1091
  source gcp.env
  set +a
else
  echo -e "${YELLOW}ERROR: gcp.env file not found.${NC}"
  exit 1
fi

export CLOUDSDK_CORE_PROJECT="${GCLOUD_PROJECT}"
GCP_REGION="${GCP_REGION:-us-central1}"
CONNECTOR_NAME="${CONNECTOR_NAME:-connections-connector}"

echo "--------------------------------------------------"
echo -e "${YELLOW}Legacy GCP Resource Teardown for Project: ${GCLOUD_PROJECT}${NC}"
echo "Resources to delete (if present):"
echo "  - Forwarding Rule:      connections-forwarding-rule"
echo "  - Target HTTPS Proxy:   connections-target-proxy"
echo "  - SSL Certificates:     connections-ssl-cert, connections-google-cert"
echo "  - URL Map:              connections-url-map"
echo "  - Backend Services:     connections-frontend-service, connections-api-service"
echo "  - Serverless NEGs:      connections-frontend-neg, connections-backend-neg"
echo "  - Global Static IP:     connections-ip"
echo "  - VPC Access Connector: ${CONNECTOR_NAME} (${GCP_REGION})"
echo "  - Firewall Rule:        allow-iap-and-health-checks"
echo "  - Legacy Cloud Run:     connections-frontend, connections-backend"
echo "--------------------------------------------------"

if [ "${AUTO_APPROVE}" != "true" ]; then
  read -r -p "Proceed with deleting these legacy resources? [y/N] " CONFIRM
  if [[ ! "${CONFIRM}" =~ ^[Yy]$ ]]; then
    echo "Aborted."
    exit 0
  fi
fi

if gcloud compute forwarding-rules describe connections-forwarding-rule --global > /dev/null 2>&1; then
  echo -e "${BLUE}Deleting forwarding rule connections-forwarding-rule...${NC}"
  gcloud compute forwarding-rules delete connections-forwarding-rule --global --quiet
else
  echo "Skipping forwarding rule connections-forwarding-rule (already absent)."
fi

if gcloud compute target-https-proxies describe connections-target-proxy --global > /dev/null 2>&1; then
  echo -e "${BLUE}Deleting target HTTPS proxy connections-target-proxy...${NC}"
  gcloud compute target-https-proxies delete connections-target-proxy --global --quiet
else
  echo "Skipping target HTTPS proxy connections-target-proxy (already absent)."
fi

for cert in connections-ssl-cert connections-google-cert; do
  if gcloud compute ssl-certificates describe "${cert}" --global > /dev/null 2>&1; then
    echo -e "${BLUE}Deleting SSL certificate ${cert}...${NC}"
    gcloud compute ssl-certificates delete "${cert}" --global --quiet
  else
    echo "Skipping SSL certificate ${cert} (already absent)."
  fi
done

if gcloud compute url-maps describe connections-url-map --global > /dev/null 2>&1; then
  echo -e "${BLUE}Deleting URL map connections-url-map...${NC}"
  gcloud compute url-maps delete connections-url-map --global --quiet
else
  echo "Skipping URL map connections-url-map (already absent)."
fi

for svc in connections-frontend-service connections-api-service; do
  if gcloud compute backend-services describe "${svc}" --global > /dev/null 2>&1; then
    echo -e "${BLUE}Deleting backend service ${svc}...${NC}"
    gcloud compute backend-services delete "${svc}" --global --quiet
  else
    echo "Skipping backend service ${svc} (already absent)."
  fi
done

for neg in connections-frontend-neg connections-backend-neg; do
  if gcloud compute network-endpoint-groups describe "${neg}" --region="${GCP_REGION}" > /dev/null 2>&1; then
    echo -e "${BLUE}Deleting serverless NEG ${neg}...${NC}"
    gcloud compute network-endpoint-groups delete "${neg}" --region="${GCP_REGION}" --quiet
  else
    echo "Skipping serverless NEG ${neg} (already absent)."
  fi
done

if gcloud compute addresses describe connections-ip --global > /dev/null 2>&1; then
  echo -e "${BLUE}Deleting global static IP connections-ip...${NC}"
  gcloud compute addresses delete connections-ip --global --quiet
else
  echo "Skipping global static IP connections-ip (already absent)."
fi

if gcloud compute networks vpc-access connectors describe "${CONNECTOR_NAME}" --region="${GCP_REGION}" > /dev/null 2>&1; then
  echo -e "${BLUE}Deleting VPC access connector ${CONNECTOR_NAME}...${NC}"
  gcloud compute networks vpc-access connectors delete "${CONNECTOR_NAME}" --region="${GCP_REGION}" --quiet
else
  echo "Skipping VPC access connector ${CONNECTOR_NAME} (already absent)."
fi

if gcloud compute firewall-rules describe allow-iap-and-health-checks > /dev/null 2>&1; then
  echo -e "${BLUE}Deleting firewall rule allow-iap-and-health-checks...${NC}"
  gcloud compute firewall-rules delete allow-iap-and-health-checks --quiet
else
  echo "Skipping firewall rule allow-iap-and-health-checks (already absent)."
fi

for run_svc in connections-frontend connections-backend; do
  if gcloud run services describe "${run_svc}" --region="${GCP_REGION}" > /dev/null 2>&1; then
    echo -e "${BLUE}Deleting legacy Cloud Run service ${run_svc}...${NC}"
    gcloud run services delete "${run_svc}" --region="${GCP_REGION}" --quiet
  else
    echo "Skipping legacy Cloud Run service ${run_svc} (already absent)."
  fi
done

echo "--------------------------------------------------"
echo -e "${GREEN}Legacy teardown complete! Fixed LB & VPC Connector charges stopped.${NC}"
echo "--------------------------------------------------"
