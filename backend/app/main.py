"""FastAPI entry point.

Run from the backend/ directory:
    uvicorn app.main:app --reload --port 8000

Phase 4 features:
- Response caching (SQLite) on POST /api/query
- Local request traces with optional LangSmith integration
- Best-iteration return logic: if the graph loops and a later iteration scored
  worse, we still return the best one we saw
- Admin endpoints: /api/cache/stats, /api/cache/clear, /api/traces
"""
from __future__ import annotations

import time
import traceback
import uuid
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import cache, observability
from app.api.schemas import (
    ChartSpec,
    ErrorResponse,
    QueryData,
    QueryMetadata,
    QueryRequest,
    QueryResponse,
    RAGFinding,
)
from app.api.stream import router as stream_router
from app.config import CORS_ORIGINS, DEFAULT_MAX_ITERATIONS
from app.graph.builder import APP_GRAPH
from app.graph.state import GraphState
from app.graph.utils import select_best_output
from app.logging_setup import get_logger

log = get_logger("api.main")

observability.configure_langsmith()

app = FastAPI(
    title="Enterprise Knowledge Orchestrator",
    description="Multi-agent LangGraph backend over SQL + RAG.",
    version="0.5.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(stream_router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


def _rag_results_to_findings(rag_results: list[dict[str, Any]] | None) -> list[RAGFinding]:
    if not rag_results:
        return []
    findings: list[RAGFinding] = []
    for r in rag_results:
        meta = r.get("metadata", {}) or {}
        snippet = (r.get("text") or "").strip()
        if len(snippet) > 500:
            snippet = snippet[:500] + "..."
        findings.append(
            RAGFinding(
                source=str(meta.get("source", "unknown.pdf")),
                page=meta.get("page"),
                snippet=snippet,
            )
        )
    return findings


def _chart_specs(raw_charts: list[dict[str, Any]]) -> list[ChartSpec]:
    out: list[ChartSpec] = []
    for c in raw_charts or []:
        try:
            clean = {k: v for k, v in c.items() if not k.startswith("_")}
            out.append(ChartSpec(**clean))
        except Exception as e:
            log.warning("Skipping malformed chart spec: %s | %s", c, e)
    return out


@app.post("/api/query", response_model=QueryResponse, responses={500: {"model": ErrorResponse}})
def query(req: QueryRequest):
    session_id = req.session_id or str(uuid.uuid4())
    start = time.time()
    log.info("[%s] query: %s", session_id[:8], req.query[:120])

    # ---------- Cache check ----------
    cached = cache.get(req.query)
    if cached is not None:
        cached["session_id"] = session_id
        if isinstance(cached.get("metadata"), dict):
            cached["metadata"]["cache_hit"] = True
            cached["metadata"]["duration_ms"] = int((time.time() - start) * 1000)
        with observability.start_trace(req.query) as trace:
            trace.cache_hit = True
            trace.confidence = (cached.get("metadata") or {}).get("confidence_score")
        return cached

    # ---------- Run the graph ----------
    initial_state: GraphState = {
        "query": req.query,
        "max_iterations": req.options.max_iterations or DEFAULT_MAX_ITERATIONS,
        "iterations": 0,
        "agents_used": [],
        "errors": [],
    }

    with observability.start_trace(req.query) as trace:
        try:
            final_state: GraphState = APP_GRAPH.invoke(
                initial_state,
                config={"recursion_limit": 25},
            )
        except Exception as e:
            trace.error = str(e)
            log.error("Graph invocation failed: %s\n%s", e, traceback.format_exc())
            return JSONResponse(
                status_code=500,
                content=ErrorResponse(
                    error_code="AGENT_FAILURE",
                    message=f"Graph execution failed: {e}",
                ).model_dump(),
            )

        # Pick the best iteration's output
        synthesis, confidence, best_iter = select_best_output(final_state)
        trace.route = final_state.get("route")
        trace.iterations = final_state.get("iterations", 0)
        trace.confidence = confidence
        trace.agents_used = final_state.get("agents_used", [])

    duration_ms = int((time.time() - start) * 1000)
    sql_rows = (final_state.get("sql_results") or {}).get("rows", [])

    response = QueryResponse(
        status="success",
        session_id=session_id,
        summary=synthesis.get("summary", ""),
        key_findings=synthesis.get("key_findings", []),
        data=QueryData(
            sql_results=sql_rows,
            rag_findings=_rag_results_to_findings(final_state.get("rag_results")),
        ),
        charts=_chart_specs(synthesis.get("charts", [])),
        metadata=QueryMetadata(
            iterations=final_state.get("iterations", 0),
            confidence_score=round(confidence, 3),
            agents_used=final_state.get("agents_used", []),
            duration_ms=duration_ms,
        ),
    )

    response_dict = response.model_dump()
    if synthesis.get("quality_warnings"):
        response_dict["quality_warnings"] = synthesis["quality_warnings"]
    if isinstance(response_dict.get("metadata"), dict):
        response_dict["metadata"]["cache_hit"] = False
        response_dict["metadata"]["best_iteration"] = best_iter

    # ---------- Cache the response (only if successful and grounded) ----------
    if confidence >= 0.5 and not final_state.get("errors"):
        try:
            cache.put(req.query, response_dict)
        except Exception as e:
            log.warning("Cache write failed: %s", e)

    log.info(
        "[%s] done in %dms | conf=%.2f (best iter %d of %d) | agents=%s",
        session_id[:8], duration_ms, confidence,
        best_iter, final_state.get("iterations", 0),
        ",".join(response_dict["metadata"]["agents_used"]),
    )
    return response_dict


# ---------- Admin / observability endpoints ----------

@app.get("/api/cache/stats")
def cache_stats() -> dict[str, Any]:
    return cache.stats()


@app.post("/api/cache/clear")
def cache_clear() -> dict[str, int]:
    n = cache.clear_all()
    log.info("Cache cleared via API: %d entries removed", n)
    return {"deleted": n}


@app.get("/api/traces")
def get_traces(limit: int = 50) -> list[dict[str, Any]]:
    if limit < 1 or limit > 500:
        raise HTTPException(status_code=400, detail="limit must be 1..500")
    return observability.recent_traces(limit=limit)
