"""Observability: structured traces to a local JSONL file + LangSmith hooks.

LangSmith integration is environment-driven. If LANGCHAIN_TRACING_V2=true is
set in .env, LangChain's runtime auto-emits traces for every LLM call. We
additionally wrap our top-level request flow with our own trace entries so
the /api/traces endpoint shows complete per-request summaries.

Local traces live in backend/logs/traces.jsonl (one JSON object per line).
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

from app.config import PROJECT_ROOT
from app.logging_setup import get_logger

log = get_logger("observability")

TRACES_PATH = PROJECT_ROOT / "backend" / "logs" / "traces.jsonl"
TRACES_PATH.parent.mkdir(parents=True, exist_ok=True)

_write_lock = threading.Lock()


# ---------- LangSmith setup ----------

def configure_langsmith() -> bool:
    """Enable LangSmith tracing if user supplied credentials in .env.

    Returns True if enabled. Called once at startup.
    """
    api_key = os.getenv("LANGCHAIN_API_KEY")
    enabled = os.getenv("LANGCHAIN_TRACING_V2", "").lower() in ("true", "1", "yes")
    if not enabled or not api_key:
        log.info("LangSmith tracing disabled (set LANGCHAIN_TRACING_V2=true and LANGCHAIN_API_KEY to enable)")
        return False
    # LangChain reads these env vars automatically — we just ensure project name is set
    os.environ.setdefault("LANGCHAIN_PROJECT", "enterprise-knowledge-orchestrator")
    log.info(
        "LangSmith tracing enabled (project=%s)",
        os.environ["LANGCHAIN_PROJECT"],
    )
    return True


# ---------- Local trace records ----------

@dataclass
class NodeTiming:
    node: str
    started_at: float
    ended_at: float | None = None
    error: str | None = None

    @property
    def duration_ms(self) -> int | None:
        if self.ended_at is None:
            return None
        return int((self.ended_at - self.started_at) * 1000)


@dataclass
class Trace:
    trace_id: str
    query: str
    started_at: float
    ended_at: float | None = None
    route: str | None = None
    iterations: int = 0
    confidence: float | None = None
    cache_hit: bool = False
    error: str | None = None
    nodes: list[NodeTiming] = field(default_factory=list)
    agents_used: list[str] = field(default_factory=list)

    @property
    def duration_ms(self) -> int | None:
        if self.ended_at is None:
            return None
        return int((self.ended_at - self.started_at) * 1000)

    def to_dict(self) -> dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "query": self.query,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "duration_ms": self.duration_ms,
            "route": self.route,
            "iterations": self.iterations,
            "confidence": self.confidence,
            "cache_hit": self.cache_hit,
            "error": self.error,
            "agents_used": self.agents_used,
            "nodes": [
                {
                    "node": n.node,
                    "duration_ms": n.duration_ms,
                    "error": n.error,
                }
                for n in self.nodes
            ],
        }


@contextmanager
def start_trace(query: str) -> Iterator[Trace]:
    """Context manager that creates a Trace and persists it on exit.

    Usage:
        with start_trace(req.query) as trace:
            trace.route = "both"
            # ... process ...
            trace.confidence = 0.83
    """
    trace = Trace(
        trace_id=str(uuid.uuid4()),
        query=query,
        started_at=time.time(),
    )
    try:
        yield trace
    except Exception as e:
        trace.error = str(e)
        raise
    finally:
        trace.ended_at = time.time()
        _persist(trace)


@contextmanager
def node_timing(trace: Trace, node: str) -> Iterator[NodeTiming]:
    """Track timing for a single node within a trace."""
    timing = NodeTiming(node=node, started_at=time.time())
    trace.nodes.append(timing)
    try:
        yield timing
    except Exception as e:
        timing.error = str(e)
        raise
    finally:
        timing.ended_at = time.time()


def _persist(trace: Trace) -> None:
    """Append a trace to the JSONL log. Thread-safe."""
    try:
        line = json.dumps(trace.to_dict(), default=str)
        with _write_lock:
            with open(TRACES_PATH, "a", encoding="utf-8") as f:
                f.write(line + "\n")
    except Exception as e:
        # Never let trace persistence break the request
        log.warning("Failed to persist trace %s: %s", trace.trace_id, e)


# ---------- Trace retrieval ----------

def recent_traces(limit: int = 50) -> list[dict[str, Any]]:
    """Read the last N traces from the JSONL log (newest first)."""
    if not TRACES_PATH.exists():
        return []
    try:
        with open(TRACES_PATH, "r", encoding="utf-8") as f:
            lines = f.readlines()
    except Exception as e:
        log.warning("Failed to read traces: %s", e)
        return []

    out: list[dict[str, Any]] = []
    for line in reversed(lines[-limit:]):
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out
