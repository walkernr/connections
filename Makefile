.PHONY: sync test lint check-frontend build up deploy clean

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
	docker buildx build --platform linux/amd64 --tag connections-app:latest --load .

up:
	docker compose up --build

deploy:
	bash deploy.sh

clean:
	bash clean.sh
