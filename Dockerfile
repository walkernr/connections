# syntax=docker/dockerfile:1

# Select backend runtime via --build-arg BACKEND=python (default) or BACKEND=go
ARG BACKEND=python

# Stage 1: Build the SvelteKit frontend bundle
FROM node:22.14-alpine AS frontend_builder

WORKDIR /webapp

ARG VITE_API_BASE_URL=/api
ARG VITE_SOURCE_URL=https://github.com/walkernr/connections
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}
ENV VITE_SOURCE_URL=${VITE_SOURCE_URL}

RUN npm install -g pnpm@12.10.1
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend ./
RUN pnpm run build

# Stage 2a: Build Python backend virtualenv with uv
FROM python:3.13-slim-trixie AS backend_builder

COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /uvx /bin/

WORKDIR /app

ARG INCLUDE_LOCAL_EXAMPLES=false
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

# Copy backend source and install workspace packages.
# Local gitignored examples.local.json is only packaged when explicitly opted in via build arg.
COPY backend ./backend
RUN if [ "${INCLUDE_LOCAL_EXAMPLES}" != "true" ]; then \
      rm -f backend/api/src/api/resources/examples.local.json; \
    elif [ -f backend/api/src/api/resources/examples.local.json ]; then \
      echo "INFO: Packaging local examples override (examples.local.json) into Python image."; \
    fi
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable

# Stage 2b: Build static Go backend binary
FROM golang:1.27.5-trixie AS go_builder

WORKDIR /src/backend-go

ARG INCLUDE_LOCAL_EXAMPLES=false
ARG TARGETOS=linux
ARG TARGETARCH=amd64

COPY backend-go/go.mod backend-go/go.sum ./
RUN --mount=type=cache,target=/go/pkg/mod \
    go mod download

COPY backend-go ./
RUN --mount=type=cache,target=/go/pkg/mod \
    --mount=type=cache,target=/root/.cache/go-build \
    CGO_ENABLED=0 GOOS=${TARGETOS} GOARCH=${TARGETARCH} \
    go build -trimpath -ldflags="-s -w" -o /out/connections ./cmd/server

# Reuse backend/api/src/api/resources/ as the single source of truth for bundled examples.
COPY backend/api/src/api/resources/examples*.json /out/resources/
RUN if [ "${INCLUDE_LOCAL_EXAMPLES}" != "true" ]; then \
      rm -f /out/resources/examples.local.json; \
    elif [ -f /out/resources/examples.local.json ]; then \
      echo "INFO: Packaging local examples override (examples.local.json) into Go image."; \
    fi

# Stage 3a: Minimal Python runtime image serving both FastAPI (/api/*) and SvelteKit SPA (/*)
FROM python:3.13-slim-trixie AS final-python

ARG APP_USERNAME=appuser
ARG APP_DIR=/app
ARG USER_UID=10001
ARG USER_GID=10001

WORKDIR ${APP_DIR}

RUN apt-get update && \
    apt-get install -y --no-install-recommends ca-certificates && \
    apt-get clean && \
    apt-get autoremove -y && \
    rm -rf /var/lib/apt/lists/*

RUN addgroup --system --gid ${USER_GID} ${APP_USERNAME} && \
    adduser --system --uid ${USER_UID} --gid ${USER_GID} --no-create-home ${APP_USERNAME}

# Keep runtime code and static assets root-owned (read/execute only for appuser)
COPY --from=backend_builder /app/.venv ${APP_DIR}/.venv
COPY --from=frontend_builder /webapp/dist ${APP_DIR}/frontend-dist
COPY LICENSE ${APP_DIR}/LICENSE

ENV PATH="${APP_DIR}/.venv/bin:$PATH"
ENV STATIC_DIR="${APP_DIR}/frontend-dist"
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/healthz', timeout=3)" || exit 1

USER ${APP_USERNAME}

CMD ["sh", "-c", "exec uvicorn api.webapp:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips=\"${FORWARDED_ALLOW_IPS:-127.0.0.1}\" --timeout-graceful-shutdown 9"]

# Stage 3b: Minimal distroless Go runtime image serving both /api/* and SvelteKit SPA (/*)
FROM gcr.io/distroless/static-debian12:nonroot AS final-go

ARG APP_DIR=/app
WORKDIR ${APP_DIR}

# Keep runtime binary, static assets, and examples root-owned (read/execute only for nonroot UID 65532)
COPY --from=go_builder /out/connections ${APP_DIR}/connections
COPY --from=go_builder /out/resources ${APP_DIR}/resources
COPY --from=frontend_builder /webapp/dist ${APP_DIR}/frontend-dist
COPY LICENSE ${APP_DIR}/LICENSE

ENV STATIC_DIR="${APP_DIR}/frontend-dist"
ENV EXAMPLES_DIR="${APP_DIR}/resources"

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["/app/connections", "-healthcheck"]

USER nonroot:nonroot

ENTRYPOINT ["/app/connections"]

# Select final image based on BACKEND build arg
FROM final-${BACKEND} AS final
