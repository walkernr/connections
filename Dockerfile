# Stage 1: Build the SvelteKit frontend bundle
FROM node:26.14-alpine AS frontend_builder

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

# Stage 2: Build Python backend virtualenv with uv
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
      echo "INFO: Packaging local examples override (examples.local.json) into image."; \
    fi
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable

# Stage 3: Minimal runtime image serving both FastAPI (/api/*) and SvelteKit SPA (/*)
FROM python:3.13-slim-trixie AS final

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
