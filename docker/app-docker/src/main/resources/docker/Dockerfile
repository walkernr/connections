# Stage 1: Build the SvelteKit frontend bundle
FROM node:22-alpine AS frontend_builder

WORKDIR /webapp

ARG VITE_API_BASE_URL=/api
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}

RUN corepack enable
COPY target/webapp/package.json target/webapp/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY target/webapp ./
RUN pnpm run build

# Stage 2: Build Python backend virtualenv with Habushu / uv
FROM python:3.13-slim-trixie AS base

FROM base AS builder_base

RUN python -m venv /opt/venv

ENV PATH="/opt/venv/bin:$PATH"

FROM builder_base AS habushu_builder

ARG UV_DEPENDENCY_GROUP=connections_dependency_group

RUN pip install uv==0.6.2

WORKDIR /work-dir
COPY --chown=1001 target/containerize-support ./containerize-support
RUN find . -type f -name pyproject.toml -exec sed -i 's|develop[[:blank:]]*=[[:blank:]]*true|develop=false|g' {} \;

USER root
WORKDIR /work-dir/containerize-support/backend/api

ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy
ENV UV_CACHE_DIR="/.cache/uv"

RUN --mount=type=cache,target=${UV_CACHE_DIR} \
    uv sync --no-editable --no-dev --group ${UV_DEPENDENCY_GROUP}

# Stage 3: Minimal runtime image serving both FastAPI (/api/*) and SvelteKit SPA (/*)
FROM base AS final_base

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

FROM final_base AS final

COPY --from=habushu_builder --chown=10001:10001 \
    /work-dir/containerize-support/backend/api/.venv \
    /work-dir/containerize-support/backend/api/.venv
COPY --from=frontend_builder --chown=10001:10001 \
    /webapp/dist \
    /app/frontend-dist

ENV PATH="/work-dir/containerize-support/backend/api/.venv/bin:$PATH"
ENV STATIC_DIR="/app/frontend-dist"

EXPOSE 8000

USER ${APP_USERNAME}

CMD ["sh", "-c", "uvicorn api.webapp:app --host 0.0.0.0 --port ${PORT:-8000}"]
