# syntax=docker/dockerfile:1.7

# ---------------------------------------------------------------- build
FROM node:26-alpine AS build

WORKDIR /web
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund

COPY . .
# Demo tools are compiled in only for local demos (see docker-compose.yml).
ARG VITE_DEMO_TOOLS=false
ENV VITE_DEMO_TOOLS=$VITE_DEMO_TOOLS
RUN npm run build && find dist -name '*.map' -delete

# ---------------------------------------------------------------- runtime
FROM nginxinc/nginx-unprivileged:1.30-alpine AS runtime

COPY nginx/default.conf /etc/nginx/conf.d/default.conf
COPY nginx/security-headers.conf /etc/nginx/snippets/security-headers.conf
COPY --from=build /web/dist /usr/share/nginx/html

# The base image already runs as the unprivileged nginx user (uid 101).
USER 101
EXPOSE 8080

HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/healthz"]
