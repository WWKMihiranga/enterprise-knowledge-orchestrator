"""SQLite-backed query response cache.

Why SQLite: zero dependencies (stdlib), single file, queryable, supports
TTL via timestamp column, easy to inspect with any SQLite browser.

Cache key strategy:
    SHA-256 of normalized query text (lowercased, whitespace-collapsed).
    Different formulations of the same question -> different cache slots.
    That's intentional: paraphrase implies user wants a fresh take.

Stored payload: the final JSON response (as a string), not the graph state.
Smaller, and avoids cache-poisoning scenarios where state internals change
shape between code versions.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from pathlib import Path
from typing import Any

from app.config import PROJECT_ROOT
from app.logging_setup import get_logger

log = get_logger("cache")

CACHE_DB_PATH = PROJECT_ROOT / "backend" / "data" / "cache.sqlite"
DEFAULT_TTL_SECONDS = 3600  # 1 hour


def _normalize(query: str) -> str:
    """Lowercase + collapse internal whitespace."""
    return re.sub(r"\s+", " ", query.strip().lower())


def _key(query: str) -> str:
    return hashlib.sha256(_normalize(query).encode("utf-8")).hexdigest()


def _get_conn() -> sqlite3.Connection:
    """Open a connection. SQLite handles concurrent reads; we keep it simple."""
    CACHE_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(CACHE_DB_PATH), timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def _init() -> None:
    with _get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS response_cache (
                key            TEXT PRIMARY KEY,
                query          TEXT NOT NULL,
                response_json  TEXT NOT NULL,
                confidence     REAL,
                created_at     REAL NOT NULL,
                hits           INTEGER DEFAULT 0
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_created_at ON response_cache(created_at)"
        )


# Initialize on import — table creation is idempotent
_init()


def get(query: str, ttl_seconds: int = DEFAULT_TTL_SECONDS) -> dict[str, Any] | None:
    """Return cached response if present and not expired, else None."""
    key = _key(query)
    cutoff = time.time() - ttl_seconds
    with _get_conn() as conn:
        row = conn.execute(
            "SELECT response_json, created_at FROM response_cache "
            "WHERE key = ? AND created_at > ?",
            (key, cutoff),
        ).fetchone()
        if not row:
            return None
        # Bump hit counter (best-effort; concurrent writes won't corrupt)
        conn.execute(
            "UPDATE response_cache SET hits = hits + 1 WHERE key = ?", (key,)
        )
    try:
        log.info("Cache HIT for query: %s", query[:80])
        return json.loads(row["response_json"])
    except json.JSONDecodeError as e:
        log.warning("Cache row corrupt for key %s: %s", key, e)
        return None


def put(query: str, response: dict[str, Any]) -> None:
    """Store response. Overwrites existing row for same key."""
    key = _key(query)
    confidence = None
    meta = response.get("metadata") if isinstance(response, dict) else None
    if isinstance(meta, dict):
        confidence = meta.get("confidence_score")

    payload = json.dumps(response, default=str)
    with _get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO response_cache "
            "(key, query, response_json, confidence, created_at, hits) "
            "VALUES (?, ?, ?, ?, ?, 0)",
            (key, query, payload, confidence, time.time()),
        )
    log.info("Cache PUT for query: %s", query[:80])


def clear_all() -> int:
    """Delete every cached row. Returns number deleted."""
    with _get_conn() as conn:
        cur = conn.execute("DELETE FROM response_cache")
        return cur.rowcount


def clear_expired(ttl_seconds: int = DEFAULT_TTL_SECONDS) -> int:
    cutoff = time.time() - ttl_seconds
    with _get_conn() as conn:
        cur = conn.execute(
            "DELETE FROM response_cache WHERE created_at <= ?", (cutoff,)
        )
        return cur.rowcount


def stats() -> dict[str, Any]:
    """Summary statistics for the /api/cache/stats endpoint."""
    with _get_conn() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS n, COALESCE(SUM(hits), 0) AS total_hits, "
            "MIN(created_at) AS oldest, MAX(created_at) AS newest "
            "FROM response_cache"
        ).fetchone()
    return {
        "entries": row["n"],
        "total_hits": row["total_hits"],
        "oldest_at": row["oldest"],
        "newest_at": row["newest"],
    }
