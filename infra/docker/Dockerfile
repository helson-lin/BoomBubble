# BoomBubble API + Worker image (Python 3.12 + ffmpeg)
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ffmpeg \
        curl \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install package first for better layer caching when only app code changes
COPY pyproject.toml README.md ./
COPY boombuble ./boombuble
COPY alembic ./alembic
COPY alembic.ini ./

RUN pip install --upgrade pip \
    && pip install .

COPY infra/docker/api-entrypoint.sh /usr/local/bin/api-entrypoint.sh
RUN chmod +x /usr/local/bin/api-entrypoint.sh

# Runtime media root (override with STORAGE_LOCAL_ROOT)
RUN mkdir -p /data/storage
ENV STORAGE_LOCAL_ROOT=/data/storage

EXPOSE 8000

# Default = API. Compose overrides for worker.
ENTRYPOINT ["/usr/local/bin/api-entrypoint.sh"]
CMD ["api"]
