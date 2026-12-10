.PHONY: help sync test lint check-frontend build build-amd64 up dev-backend dev-frontend deploy clean

PLATFORM ?=

help:
	@echo "Available targets:"
	@echo "  sync            Sync Python workspace dependencies with uv"
	@echo "  test            Run backend pytest suite"
	@echo "  lint            Run ruff linter on backend/ and scripts/"
	@echo "  check-frontend  Install, type-check, and build the SvelteKit frontend"
	@echo "  build           Build Docker image (set PLATFORM=linux/amd64 to cross-build)"
	@echo "  build-amd64     Build linux/amd64 Docker image for Cloud Run"
	@echo "  up              Run the unified app locally via Docker Compose (127.0.0.1:5173)"
	@echo "  dev-backend     Run FastAPI backend with hot reload on 127.0.0.1:8000"
	@echo "  dev-frontend    Run SvelteKit dev server with hot reload on 127.0.0.1:5173"
	@echo "  deploy          Deploy to Google Cloud Run (idempotent)"
	@echo "  clean           Remove local build/cache artifacts (preserves node_modules)"

sync:
	uv sync

test:
	uv run pytest -v

lint:
	uv run ruff check backend/ scripts/

check-frontend:
	pnpm --dir frontend install --frozen-lockfile
	pnpm --dir frontend run check
	pnpm --dir frontend run build

build:
	docker buildx build $(if $(PLATFORM),--platform $(PLATFORM),) --tag connections-app:latest --load .

build-amd64:
	docker buildx build --platform linux/amd64 --tag connections-app:latest --load .

up:
	LOCAL_UID=$$(id -u) LOCAL_GID=$$(id -g) docker compose up --build

dev-backend:
	uv run uvicorn api.webapp:app --host 127.0.0.1 --port 8000 --reload

dev-frontend:
	pnpm --dir frontend run dev

deploy:
	bash deploy.sh

clean:
	bash clean.sh
