"""Shared state object passed between LangGraph nodes.

Phase 4 addition: best_synthesis / best_confidence track the highest-scoring
iteration. The evaluator (or graph terminator) returns this rather than the
last iteration, so if iteration 2 was the best, iteration 3's worse output
doesn't overwrite it in the response.
"""
from __future__ import annotations

from typing import Any, Literal, TypedDict

Route = Literal["sql_only", "rag_only", "both"]


class GraphState(TypedDict, total=False):
    # --- Input ---
    query: str
    max_iterations: int

    # --- Routing decision ---
    route: Route

    # --- Agent outputs ---
    sql_results: dict[str, Any] | None
    rag_results: list[dict[str, Any]] | None

    # --- Synthesis ---
    synthesis: dict[str, Any] | None  # current iteration's synthesis

    # --- Evaluation ---
    confidence: float | None
    feedback: str | None

    # --- Best-iteration tracking (Phase 4 hardening) ---
    # If we loop multiple times, we keep the best-scoring synthesis here so
    # noisy evaluator scores on later iterations don't cause us to ship a
    # worse answer than we already had.
    best_synthesis: dict[str, Any] | None
    best_confidence: float | None
    best_iteration: int | None

    # --- Bookkeeping ---
    iterations: int
    agents_used: list[str]
    errors: list[str]
