FROM node:22.24.0-bookworm-slim@sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070
RUN apt-get update && apt-get install -y --no-install-recommends \
  ffmpeg ca-certificates fonts-liberation libasound2 libatk-bridge2.0-0 libatk1.0-0 libcairo2 \
  libcups2 libdbus-1-3 libdrm2 libgbm1 libglib2.0-0 libnss3 libpango-1.0-0 libx11-6 libxcb1 \
  libxcomposite1 libxdamage1 libxext6 libxfixes3 libxkbcommon0 libxrandr2 && rm -rf /var/lib/apt/lists/*
WORKDIR /app/renderer
ENV PUPPETEER_CACHE_DIR=/opt/chrome
COPY renderer/package.json renderer/package-lock.json ./
RUN npm ci --no-fund --no-audit --omit=dev
COPY renderer/ ./
COPY themes/ ../themes/
ENV HOST=0.0.0.0
USER node
CMD ["node", "server.mjs"]
