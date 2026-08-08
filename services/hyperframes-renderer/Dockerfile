FROM node:22-bookworm-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends chromium ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --omit=dev
COPY src ./src

ENV NODE_ENV=production \
    HOST=0.0.0.0 \
    PORT=8788 \
    CHROME_PATH=/usr/bin/chromium
EXPOSE 8788
USER node
CMD ["node", "src/server.js"]
