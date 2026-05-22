# Production Dockerfile for the backend.
#
# Multi-stage build to keep the runtime image small. We don't actually need
# the multi-stage for this project (no compilation), but it's good practice
# and shaves ~100MB off the final image.

# ---------- Stage 1: builder ----------
FROM python:3.11-slim AS builder

WORKDIR /build

# System deps for psycopg2 and chromadb's ONNX
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt .
RUN pip install --user --no-cache-dir -r requirements.txt

# ---------- Stage 2: runtime ----------
FROM python:3.11-slim

WORKDIR /app

# Postgres client lib for psycopg2 at runtime
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    && rm -rf /var/lib/apt/lists/*

# Copy installed Python packages from builder
COPY --from=builder /root/.local /root/.local
ENV PATH=/root/.local/bin:$PATH

# Copy application code. We copy the whole project so paths in config.py
# (PROJECT_ROOT) resolve as expected: backend/app/config.py thinks the
# project root is two levels up.
COPY backend/ ./backend/
COPY sample_data/ ./sample_data/

# Pre-generate the sample PDFs at build time so the container doesn't need
# write access to sample_data/pdfs at runtime
RUN cd /app && python -m backend.app.scripts.make_sample_pdfs 2>/dev/null || \
    (cd /app/backend && python -m app.scripts.make_sample_pdfs)

# Pre-warm the ChromaDB ONNX embedding model so the first request after deploy
# is fast (the model is ~80MB and otherwise downloads on first use).
RUN cd /app/backend && python -c "from chromadb.utils.embedding_functions import DefaultEmbeddingFunction; DefaultEmbeddingFunction()"

ENV PRODUCTION=true
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

# Render assigns $PORT; default to 8000 for local docker-run testing
EXPOSE 8000

WORKDIR /app/backend

# Startup: bootstrap (seed DB + ingest PDFs) then start gunicorn
CMD python -m app.scripts.bootstrap && \
    gunicorn -c gunicorn.conf.py app.main:app
