
# ---- build stage ------------------------------------------------------
FROM node:20-alpine AS build
WORKDIR /app

# Install deps first so this layer is cached unless package*.json changes.
COPY package.json package-lock.json ./
RUN npm ci

COPY . .

# Vite inlines VITE_* variables into the JS bundle at BUILD time, not at
# container runtime — so this has to be a build ARG, and the frontend
# image must be rebuilt (not just restarted) if this value changes.
# Default is a same-origin relative path: nginx below proxies /api/ to the
# backend container, so the browser never needs a cross-origin request
# and CORS_ORIGINS on the backend only ever needs your one public domain.
ARG VITE_API_URL=/api/v1
ENV VITE_API_URL=${VITE_API_URL}

RUN npm run build

# ---- serve stage -------------------------------------------------------
FROM nginx:1.27-alpine

COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=5 \
    CMD wget -q -O- http://127.0.0.1:80/ >/dev/null || exit 1
