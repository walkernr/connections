# In docker/frontend-docker/src/main/resources/docker/Dockerfile

# Stage 1: Build the React application from source
FROM node:22-alpine AS builder

WORKDIR /app

# This ARG is for the Vite build process.
ARG VITE_API_BASE_URL
RUN echo "VITE_API_BASE_URL=${VITE_API_BASE_URL}" > .env

RUN corepack enable
COPY ./package.json ./pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY . .
RUN pnpm run build

# ---

# Stage 2: Serve the built assets and proxy API calls
FROM nginx:1.27-alpine

# Install the 'gettext' package for the 'envsubst' utility
RUN apk --no-cache add gettext

# This ARG is for the Nginx reverse proxy configuration
ARG BACKEND_URL
# CORRECTED: This ENV instruction saves the build-time argument as a
# runtime environment variable, making it available to the CMD script.
ENV BACKEND_URL=${BACKEND_URL}

COPY --from=builder /app/dist /usr/share/nginx/html
COPY ./nginx.conf /etc/nginx/nginx.conf.template

EXPOSE 8080

# This CMD now works because ${BACKEND_URL} is available in the environment.
# This command checks if BACKEND_URL is set. If not (for GCP), it removes the
# proxy_pass line before starting Nginx. Otherwise (for local), it keeps it.
# This command sets a default PORT for local runs, and also checks if 
# BACKEND_URL is set to determine if the proxy config is needed.
CMD ["/bin/sh", "-c", \
    "export PORT=${PORT:-5173}; \
    if [ -z \"${BACKEND_URL}\" ]; then \
        sed '/proxy_pass/d' /etc/nginx/nginx.conf.template > /tmp/nginx.conf; \
    else \
        cp /etc/nginx/nginx.conf.template /tmp/nginx.conf; \
    fi && \
    envsubst '$PORT $BACKEND_URL' < /tmp/nginx.conf > /etc/nginx/conf.d/default.conf && \
    nginx -g 'daemon off;' \
"]
