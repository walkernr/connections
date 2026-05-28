# Connections

This project is an implementation of the NYT Connections game, built with a Python FastAPI backend and a React/TypeScript frontend. The entire project is containerized with Docker and orchestrated with a unified Maven build, utilizing the Habushu plugin for Python integration. The puzzles are generated using the Gemini family of flagship Large Language Models from Google.

## Project Structure

- `backend/`: FastAPI application serving the game API.
  - `schemas/`: Pydantic models for the API requests and responses.
  - `generator/`: Python module for generating new game puzzles using a Language Model.
  - `session/`: Python module for managing the state of an active game.
- `frontend/`: React + Vite + TypeScript frontend application for the user interface.
- `docker/`: Contains the `Dockerfile` for each service.
- `docker-compose.yaml`: Orchestrates the services for local deployment and development.
- `deploy.sh`: Orchestrates the GCP deployment.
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
    GCLOUD_PROJECT=connections-game
    ALLOWED_HOSTS='["http://localhost:5173", "http://127.0.0.1:5173", "http://10.0.0.119:5173"]'
    DEV_FIREBASE_DB=connections-dev
    SAT_FIREBASE_DB=connections-sat
    DB_ASYNC_RATE=100
    DB_ASYNC_PERIOD=60
    GEMINI_API_KEY=<your-api-key>
    MODEL_NAME=gemini-3.5-flash
    MODEL_THINKING_LEVEL=MINIMAL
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
   - **Frontend:** [http://localhost:5173](http://localhost:5173)
   - **Backend API Docs:** [http://localhost:8000/docs](http://localhost:8000/docs)

---
---

## GCP Deployment (with IAP)

This guide details how to deploy the application to Google Cloud Platform using a secure, production-grade architecture.

### Overview of Architecture

The final deployment consists of:

- Two private **Cloud Run** services (frontend and backend).
- A **VPC Connector** to allow the services to communicate.
- A Global External HTTPS **Load Balancer** to provide a single, secure point of entry.
- **Identity-Aware Proxy (IAP)** enabled on the load balancer to protect the application with Google-account-based login.
- A **Google-managed SSL certificate** for secure `https://` traffic on a custom domain.

---

### Step 1: GCP Prerequisites

1. **Install `gcloud` CLI:** Make sure you have the [Google Cloud SDK](https://cloud.google.com/sdk/docs/install) installed and authenticated (`gcloud auth login`).
2. **Create a GCP Project:** [Create a new project](https://console.cloud.google.com/projectcreate) in the Google Cloud Console and ensure [billing is enabled](https://console.cloud.google.com/billing). Note your **Project ID**.
3. **Create a Gemini API Secret:** Store your Gemini API key in Google Secret Manager for secure access by the backend service.

    ```bash
    # Replace "your-gemini-api-key" with your actual key
    echo -n "your-gemini-api-key" | gcloud secrets create gemini-api-key --data-file=-
    ```

### Step 2: One-Time Project Initialization in GCP Console

The following steps **must be performed manually in the UI** one time for your project. This initializes the identity components required for IAP.

#### A. Create the OAuth Consent Screen

This defines your application's identity for the Google login screen.

1. Navigate to the [**OAuth consent screen** page](https://console.cloud.google.com/apis/credentials/consent) in the Cloud Console.
2. Choose User Type **"External"** and click **Create**.
3. Fill in the required app information:
    - **App name:** `Connections Game`
    - **User support email:** (Your email address)
    - **Developer contact information:** (Your email address again)
4. Click **SAVE AND CONTINUE** through the "Scopes" and "Test users" pages. No changes are needed there.
5. Click **BACK TO DASHBOARD** on the summary page.

#### B. Create and Find Your OAuth Credentials

1. Navigate to the [**Credentials** page](https://console.cloud.google.com/apis/credentials).
2. Click **"+ CREATE CREDENTIALS"** at the top and select **"OAuth client ID"**.
3. For "Application type," choose **"Web application"** and give it a name (e.g., `Connections Web Client`). Click **CREATE**.
4. A dialog will appear showing your credentials. **Copy the Client ID and Client secret**.

### Step 3: Configure Your Deployment Environment

1. **Create `gcp.env` File:**
    In the root of the project, create a file named `gcp.env`. Paste the configuration below and fill in the values.

    ```env
    # gcp.env
    
    # Your GCP Project ID
    GCLOUD_PROJECT="your-gcp-project-id"
    
    # The region for your Cloud Run services
    GCP_REGION="us-central1"
    
    # The name for your Artifact Registry repo
    ARTIFACT_REPO="connections-repo"

    # The name for your connector
    CONNECTOR_NAME="connections-connector"
    
    # The email address of the user who should have access
    IAP_USER_EMAIL="your-email@gmail.com"
    
    # Paste the credentials you copied from the GCP Console in the previous step
    IAP_OAUTH_CLIENT_ID="paste-your-client-id-here"
    IAP_OAUTH_CLIENT_SECRET="paste-your-client-secret-here"
    ```

2. **Create Artifact Registry Repository:**
    Run the following `gcloud` command, replacing the variables with the values from your `gcp.env` file. This is where your Docker images will be stored.

    ```bash
    gcloud artifacts repositories create connections-repo \
      --repository-format=docker \
      --location=us-central1 \
      --description="Docker repository for Connections Game"
    ```

3. **Create a Placeholder SSL Certificate:**
    The load balancer requires an SSL certificate to handle HTTPS traffic. This command creates a self-signed one for testing purposes. Run it once in your project root.

    ```bash
    openssl req -x509 -newkey rsa:2048 -nodes -keyout key.pem -out cert.pem -subj "/CN=connections"
    ```

### Step 4: Run the Deployment Script

Now that the manual setup and configuration are complete, you can run the deployment script.

```bash
bash deploy.sh
```

The script is idempotent and will create all the necessary GCP resources: Cloud Run services, VPC Connector, Load Balancer, IAP configuration, and IAM permissions.

### Step 5: Post-Deployment & Final Access

#### A. Point Your Domain to the Load Balancer

1. Get a domain: Register a domain using [Cloud Domains](https://console.cloud.google.com/net-services/domains) or any other registrar.
2. Get your Load Balancer's IP: At the end of the deploy.sh script, the static IP address for your load balancer is printed.
3. Create a DNS 'A' Record: In your domain's DNS settings (either in [Cloud DNS](https://console.cloud.google.com/net-services/dns/zones) or your third-party provider), create an A record that points your desired subdomain (e.g., <www.your-domain.com>) to the load balancer's IP address.

#### B. Authorize Your Domain for IAP

1. Go back to the [Credentials](https://console.cloud.google.com/apis/credentials) page and click on your OAuth client.
2. Under "Authorized JavaScript origins", add your full domain URI (e.g., <https://www.your-domain.com>).
3. Under "Authorized redirect URIs", add the IAP handler URI (e.g., <https://www.your-domain.com/_gcp_iap/handler>).
4. Click Save.

#### C. Create a Google-Managed SSL Certificate

1. Run the following commands to create a free, auto-renewing SSL certificate and attach it to your load balancer. Replace <www.your-domain.com> with your actual domain.

    ```bash
    # Create the certificate
    gcloud compute ssl-certificates create connections-google-cert --domains=www.your-domain.com --global

    # Attach it to the load balancer proxy
    gcloud compute target-https-proxies update connections-target-proxy --ssl-certificates=connections-google-cert --global
    ```

2. Wait: It can take 15-60 minutes for the new SSL certificate to become ACTIVE. You can check its status on the Certificates page.

Once the certificate is active, your deployment is complete and can be accessed at <https://www.your-domain.com>.
