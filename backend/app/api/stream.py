"""Server-Sent Events endpoint for streaming agent graph progress.

Phase 4 additions:
- Cache check before kicking off the graph (cache hits stream a synthetic
  progress event sequence so the UI still feels responsive).
- Per-request trace via observability.start_trace.
- Cache write at end if confidence high enough.
- quality_warnings surfaced on the result event.

Event types:
    event: progress  — a node started or finished
    event: result    — the final synthesized payload
    event: error     — fatal error during streaming
    event: done      — stream terminator
"""
from __future__ import annotations

import json
import time
import traceback
import uuid
from typing import Any, Iterator

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app import cache, observability
from app.api.schemas import QueryRequest
from app.config import DEFAULT_MAX_ITERATIONS
from app.graph.builder import APP_GRAPH
from app.graph.state import GraphState
from app.graph.utils import select_best_output
from app.logging_setup import get_logger

router = APIRouter()
log = get_logger("api.stream")


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


def _summarize_node_output(node_name: str, delta: dict[str, Any]) -> dict[str, Any]:
    summary: dict[str, Any] = {"stage": node_name, "status": "finished"}

    if node_name == "router":
        summary["route"] = delta.get("route")
    elif node_name == "sql_agent":
        sql = delta.get("sql_results") or {}
        if "error" in sql:
            summary["error"] = sql["error"]
        else:
            summary["rows"] = sql.get("row_count", 0)
    elif node_name == "rag_agent":
        rag = delta.get("rag_results") or []
        summary["chunks"] = len(rag)
    elif node_name == "synthesizer":
        synth = delta.get("synthesis") or {}
        summary["findings"] = len(synth.get("key_findings", []))
        summary["charts"] = len(synth.get("charts", []))
        summary["warnings"] = len(synth.get("quality_warnings", []))
    elif node_name == "evaluator":
        summary["confidence"] = round(float(delta.get("confidence") or 0.0), 3)
        summary["iteration"] = delta.get("iterations", 0)

    return summary


def _build_final_payload(
    session_id: str,
    state: GraphState,
    duration_ms: int,
    cache_hit: bool = False,
) -> dict[str, Any]:
    synthesis, confidence, best_iter = select_best_output(state)
    sql = state.get("sql_results") or {}
    sql_rows = sql.get("rows", []) if isinstance(sql, dict) else []
    rag = state.get("rag_results") or []

    findings_for_api = []
    for r in rag:
        meta = r.get("metadata", {}) or {}
        snippet = (r.get("text") or "").strip()
        if len(snippet) > 500:
            snippet = snippet[:500] + "..."
        findings_for_api.append({
            "source": str(meta.get("source", "unknown.pdf")),
            "page": meta.get("page"),
            "snippet": snippet,
        })

    clean_charts = []
    for c in synthesis.get("charts", []):
        if isinstance(c, dict):
            clean_charts.append({k: v for k, v in c.items() if not k.startswith("_")})

    payload = {
        "status": "success",
        "session_id": session_id,
        "summary": synthesis.get("summary", ""),
        "key_findings": synthesis.get("key_findings", []),
        "data": {
            "sql_results": sql_rows,
            "rag_findings": findings_for_api,
        },
        "charts": clean_charts,
        "metadata": {
            "iterations": state.get("iterations", 0),
            "confidence_score": round(float(confidence), 3),
            "agents_used": state.get("agents_used", []),
            "duration_ms": duration_ms,
            "cache_hit": cache_hit,
            "best_iteration": best_iter,
        },
    }
    if synthesis.get("quality_warnings"):
        payload["quality_warnings"] = synthesis["quality_warnings"]
    return payload


def _emit_cached_response(session_id: str, cached: dict[str, Any]) -> Iterator[str]:
    """For cache hits, emit a synthetic progress sequence then the result.

    This keeps the UX consistent: pipeline lights up, then result appears,
    just very fast.
    """
    meta = cached.get("metadata") or {}
    agents = meta.get("agents_used") or []

    # Emit a 'finished' event for each agent that was originally used
    for stage in agents:
        yield _sse("progress", {"stage": stage, "status": "finished", "from_cache": True})

    # Fix up session_id and cache_hit flag
    cached = dict(cached)
    cached["session_id"] = session_id
    meta = dict(meta)
    meta["cache_hit"] = True
    cached["metadata"] = meta

    yield _sse("result", cached)
    yield _sse("done", {})


def _stream_graph(req: QueryRequest, session_id: str) -> Iterator[str]:
    start = time.time()

    # ---------- Cache check ----------
    cached = cache.get(req.query)
    if cached is not None:
        log.info("[%s] stream cache hit", session_id[:8])
        with observability.start_trace(req.query) as trace:
            trace.cache_hit = True
            trace.confidence = (cached.get("metadata") or {}).get("confidence_score")
        yield from _emit_cached_response(session_id, cached)
        return

    initial_state: GraphState = {
        "query": req.query,
        "max_iterations": req.options.max_iterations or DEFAULT_MAX_ITERATIONS,
        "iterations": 0,
        "agents_used": [],
        "errors": [],
    }

    # Initial 'started' for the first node
    yield _sse("progress", {"stage": "router", "status": "started"})

    final_state: GraphState = dict(initial_state)

    with observability.start_trace(req.query) as trace:
        try:
            for chunk in APP_GRAPH.stream(
                initial_state,
                config={"recursion_limit": 25},
                stream_mode="updates",
            ):
                for node_name, delta in chunk.items():
                    if not isinstance(delta, dict):
                        continue
                    final_state.update(delta)
                    yield _sse("progress", _summarize_node_output(node_name, delta))

                    # Emit a synthetic 'started' for the next loop iteration
                    if node_name == "evaluator":
                        confidence = float(delta.get("confidence") or 0.0)
                        iterations = int(delta.get("iterations") or 0)
                        max_iter = initial_state["max_iterations"]
                        if confidence < 0.75 and iterations < max_iter:
                            yield _sse("progress", {
                                "stage": "router",
                                "status": "started",
                                "iteration": iterations + 1,
                            })
        except Exception as e:
            trace.error = str(e)
            log.error("Stream failed: %s\n%s", e, traceback.format_exc())
            yield _sse("error", {"message": f"Graph execution failed: {e}"})
            yield _sse("done", {})
            return

        # Populate trace metadata
        trace.route = final_state.get("route")
        trace.iterations = final_state.get("iterations", 0)
        trace.confidence = final_state.get("confidence")
        trace.agents_used = final_state.get("agents_used", [])

    duration_ms = int((time.time() - start) * 1000)
    payload = _build_final_payload(session_id, final_state, duration_ms, cache_hit=False)
    log.info(
        "[%s] stream done in %dms | conf=%.2f | agents=%s",
        session_id[:8],
        duration_ms,
        payload["metadata"]["confidence_score"],
        ",".join(payload["metadata"]["agents_used"]),
    )

    # Write to cache if confidence is decent
    if payload["metadata"]["confidence_score"] >= 0.5 and not final_state.get("errors"):
        try:
            cache.put(req.query, payload)
        except Exception as e:
            log.warning("Cache write failed: %s", e)

    yield _sse("result", payload)
    yield _sse("done", {})


@router.post("/api/query/stream")
def query_stream(req: QueryRequest):
    session_id = req.session_id or str(uuid.uuid4())
    log.info("[%s] stream start: %s", session_id[:8], req.query[:120])

    return StreamingResponse(
        _stream_graph(req, session_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
