# Stage 1: Build the SvelteKit frontend bundle
FROM node:22-alpine AS frontend_builder

WORKDIR /webapp

ARG VITE_API_BASE_URL=/api
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}

RUN corepack enable
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend ./
RUN pnpm run build

# Stage 2: Build Python backend virtualenv with uv
FROM python:3.13-slim-trixie AS backend_builder

COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /uvx /bin/

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy

# Copy lockfile and workspace manifests first for optimal layer caching
COPY pyproject.toml uv.lock ./
COPY backend/settings/pyproject.toml backend/settings/pyproject.toml
COPY backend/schemas/pyproject.toml backend/schemas/pyproject.toml
COPY backend/generator/pyproject.toml backend/generator/pyproject.toml
COPY backend/session/pyproject.toml backend/session/pyproject.toml
COPY backend/api/pyproject.toml backend/api/pyproject.toml

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-workspace

# Copy backend source (including optional gitignored examples.local.json) and install workspace packages
COPY backend ./backend
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable

# Stage 3: Minimal runtime image serving both FastAPI (/api/*) and SvelteKit SPA (/*)
FROM python:3.13-slim-trixie AS final

ARG APP_USERNAME=appuser
ARG APP_DIR=/app
ARG USER_UID=10001
ARG USER_GID=10001

RUN apt-get update && \
    apt-get install -y --no-install-recommends ca-certificates && \
    apt-get clean && \
    apt-get autoremove -y && \
    rm -rf /var/lib/apt/lists/*

RUN addgroup --system --gid ${USER_GID} ${APP_USERNAME} && \
    adduser --system --uid ${USER_UID} --gid ${USER_GID} --no-create-home ${APP_USERNAME}

RUN mkdir -p ${APP_DIR}/frontend-dist && chown -R ${APP_USERNAME}:${APP_USERNAME} ${APP_DIR}

COPY --from=backend_builder --chown=10001:10001 /app/.venv /app/.venv
COPY --from=frontend_builder --chown=10001:10001 /webapp/dist /app/frontend-dist

ENV PATH="/app/.venv/bin:$PATH"
ENV STATIC_DIR="/app/frontend-dist"

EXPOSE 8000

USER ${APP_USERNAME}

CMD ["sh", "-c", "uvicorn api.webapp:app --host 0.0.0.0 --port ${PORT:-8000}"]
