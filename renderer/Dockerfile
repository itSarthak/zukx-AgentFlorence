FROM node:22.24.0-bookworm-slim@sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070
# Debian's Chromium, because Chrome for Testing has no Linux arm64 build.
RUN apt-get update && apt-get install -y --no-install-recommends \
  chromium ffmpeg ca-certificates fonts-liberation && rm -rf /var/lib/apt/lists/*
WORKDIR /app/renderer
ENV CHROME_PATH=/usr/bin/chromium PUPPETEER_SKIP_DOWNLOAD=true
COPY renderer/package.json renderer/package-lock.json ./
RUN npm ci --no-fund --no-audit --omit=dev
COPY renderer/ ./
COPY themes/ ../themes/
ENV HOST=0.0.0.0
USER node
CMD ["node", "server.mjs"]
