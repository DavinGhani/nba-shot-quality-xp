# Production Dockerfile for FastAPI Backend (Hugging Face Spaces / Render / Railway Free Tier)
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=7860 \
    NBA_HISTORICAL_CACHE_DB=/tmp/historical_cache.db

# libgomp1 is required by LightGBM on Linux slim images
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
RUN pip install --upgrade pip && pip install -r requirements.txt

# Copy production application code, frozen model artifacts, and compact datasets (<55 MB total)
COPY src/ ./src/
COPY models/production/ ./models/production/
COPY data/processed/nba_shots.db ./data/processed/nba_shots.db
COPY data/processed/historical_scored.parquet ./data/processed/historical_scored.parquet

EXPOSE 7860

CMD ["sh", "-c", "uvicorn src.api.main:app --host 0.0.0.0 --port ${PORT:-7860}"]
