"""Centralized configuration.

All environment access lives here so the rest of the code doesn't
sprinkle os.getenv() calls everywhere. If a setting is missing we
fail loudly at import time, not deep inside an agent at runtime.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# Resolve project root (two levels up from this file: app/ -> backend/ -> root)
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Load .env from project root if present
load_dotenv(PROJECT_ROOT / ".env")


def _require(name: str) -> str:
    val = os.getenv(name)
    if not val or val.startswith("paste_"):
        raise RuntimeError(
            f"Environment variable {name} is not set. "
            f"Copy .env.example to .env at the project root and fill it in."
        )
    return val


# --- Required ---
GROQ_API_KEY: str = _require("GROQ_API_KEY")
DATABASE_URL: str = _require("DATABASE_URL")

# --- Optional with sensible defaults ---
CHROMA_PERSIST_DIR: str = os.getenv(
    "CHROMA_PERSIST_DIR", str(PROJECT_ROOT / "backend" / "data" / "chroma")
)
CHROMA_COLLECTION: str = os.getenv("CHROMA_COLLECTION", "supply_chain_docs")

PDF_DIR: Path = PROJECT_ROOT / "sample_data" / "pdfs"

# Models — Groq free tier (as of May 2026).
# Llama 3.3 70B is the strong workhorse for reasoning agents (sql_agent,
# synthesizer, evaluator). Llama 3.1 8B Instant is the cheap/fast model
# for routing and classification.
LLM_MODEL_DEFAULT: str = os.getenv("LLM_MODEL_DEFAULT", "llama-3.3-70b-versatile")
LLM_MODEL_LITE: str = os.getenv("LLM_MODEL_LITE", "llama-3.1-8b-instant")

# Embeddings are computed locally via ChromaDB's bundled ONNX MiniLM model.
# No embedding API or key is required.

# Graph behavior
DEFAULT_MAX_ITERATIONS: int = int(os.getenv("DEFAULT_MAX_ITERATIONS", "3"))
CONFIDENCE_THRESHOLD: float = float(os.getenv("CONFIDENCE_THRESHOLD", "0.75"))
RAG_TOP_K: int = int(os.getenv("RAG_TOP_K", "4"))

# Logging
LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")

# CORS — comma-separated list of allowed origins. In dev this is localhost;
# in production it should be the frontend's deployed URL(s).
_default_cors = "http://localhost:3000,http://127.0.0.1:3000"
CORS_ORIGINS: list[str] = [
    o.strip() for o in os.getenv("CORS_ORIGINS", _default_cors).split(",") if o.strip()
]

# Production mode toggles startup behavior (PDF re-ingest on boot, etc.)
PRODUCTION: bool = os.getenv("PRODUCTION", "").lower() in ("true", "1", "yes")
