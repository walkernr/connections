.PHONY: help sync test lint test-go lint-go check-frontend build build-amd64 up dev-backend dev-backend-go dev-frontend deploy clean

PLATFORM ?=
BACKEND ?=

RESOLVE_BACKEND = backend="$(BACKEND)"; \
	if [ -z "$$backend" ] && [ -f .env ]; then \
		backend="$$(grep -E '^[[:space:]]*(export[[:space:]]+)?BACKEND[[:space:]]*=' .env | tail -n 1 | sed -E 's/^[^=]*=//; s/[[:space:]]+\#.*$$//' | tr -d "\r\"'[:space:]")"; \
	fi; \
	backend="$${backend:-python}"

help:
	@echo "Available targets (set BACKEND=python|go for build/up/deploy; default: python):"
	@echo "  sync            Sync Python workspace dependencies with uv"
	@echo "  test            Run Python backend pytest suite"
	@echo "  lint            Run ruff linter on backend/ and scripts/"
	@echo "  test-go         Run Go backend unit tests with race detector"
	@echo "  lint-go         Run go vet on backend-go/"
	@echo "  check-frontend  Install, type-check, and build the SvelteKit frontend"
	@echo "  build           Build Docker image (set BACKEND=python|go, PLATFORM=linux/amd64)"
	@echo "  build-amd64     Build linux/amd64 Docker image for Cloud Run (set BACKEND=python|go)"
	@echo "  up              Run the unified app locally via Docker Compose (127.0.0.1:5173)"
	@echo "  dev-backend     Run FastAPI backend with hot reload on 127.0.0.1:8000"
	@echo "  dev-backend-go  Run Go backend locally on 127.0.0.1:8000"
	@echo "  dev-frontend    Run SvelteKit dev server with hot reload on 127.0.0.1:5173"
	@echo "  deploy          Deploy to Google Cloud Run (idempotent, set BACKEND=python|go)"
	@echo "  clean           Remove local build/cache artifacts (preserves node_modules)"

sync:
	uv sync

test:
	uv run pytest -v

lint:
	uv run ruff check backend/ scripts/

test-go:
	cd backend-go && go test -race -v ./...

lint-go:
	cd backend-go && go vet ./...

check-frontend:
	pnpm --dir frontend install --frozen-lockfile
	pnpm --dir frontend run check
	pnpm --dir frontend run build

build:
	@$(RESOLVE_BACKEND); \
	echo "Building Docker image (BACKEND=$$backend)..."; \
	docker buildx build $(if $(PLATFORM),--platform $(PLATFORM),) --build-arg "BACKEND=$$backend" --tag connections-app:latest --load .

build-amd64:
	@$(RESOLVE_BACKEND); \
	echo "Building linux/amd64 Docker image (BACKEND=$$backend)..."; \
	docker buildx build --platform linux/amd64 --build-arg "BACKEND=$$backend" --tag connections-app:latest --load .

up:
	$(if $(BACKEND),BACKEND=$(BACKEND),) LOCAL_UID=$$(id -u) LOCAL_GID=$$(id -g) docker compose up --build

dev-backend:
	uv run uvicorn api.webapp:app --host 127.0.0.1 --port 8000 --reload

dev-backend-go:
	cd backend-go && ENV_FILE=../.env go run ./cmd/server -host 127.0.0.1

dev-frontend:
	pnpm --dir frontend run dev

deploy:
	$(if $(BACKEND),BACKEND=$(BACKEND),) bash deploy.sh

clean:
	bash clean.sh
