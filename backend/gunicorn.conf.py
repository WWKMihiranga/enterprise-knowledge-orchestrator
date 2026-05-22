"""Gunicorn config for production deployment.

Key choices:
- 1 worker: Render free tier has 512MB RAM, and a single worker is enough
  given our workload is I/O-bound (LLM API calls) not CPU-bound.
- UvicornWorker: needed because FastAPI is ASGI.
- 120s timeout: a single query through the multi-agent graph can take
  30-60s under rate limits; default 30s would kill in-flight requests.
- keep-alive 5s: matches SSE expectations.
"""
import os

# Render assigns the listening port via $PORT
bind = f"0.0.0.0:{os.getenv('PORT', '8000')}"

workers = int(os.getenv("GUNICORN_WORKERS", "1"))
worker_class = "uvicorn.workers.UvicornWorker"
timeout = int(os.getenv("GUNICORN_TIMEOUT", "120"))
graceful_timeout = 30
keepalive = 5

# Logging
accesslog = "-"   # stdout
errorlog = "-"    # stderr
loglevel = os.getenv("LOG_LEVEL", "info").lower()
