# Production Dockerfile for FastAPI Backend (Hugging Face Spaces / Render / Railway Free Tier)
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=7860 \
    NBA_HISTORICAL_CACHE_DB=/tmp/historical_cache.db \
    MPLCONFIGDIR=/tmp/matplotlib

# libgomp1 is required by LightGBM on Linux slim images
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Create standard non-root user (UID 1000) required by Hugging Face Spaces Docker runtime
RUN useradd -m -u 1000 user

WORKDIR /app

COPY requirements.txt ./
RUN pip install --upgrade pip && pip install -r requirements.txt

# Copy production application code, frozen model artifacts, and compact datasets (<55 MB total)
# Owned by UID 1000 so SQLite WAL/SHM handles read-only opens cleanly in non-root containers
COPY --chown=user:user src/ ./src/
COPY --chown=user:user models/production/ ./models/production/
COPY --chown=user:user data/processed/nba_shots.db ./data/processed/nba_shots.db
COPY --chown=user:user data/processed/historical_scored.parquet ./data/processed/historical_scored.parquet

USER user

EXPOSE 7860

CMD ["sh", "-c", "uvicorn src.api.main:app --host 0.0.0.0 --port ${PORT:-7860}"]
