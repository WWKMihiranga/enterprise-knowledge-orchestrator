"""Shared utilities for working with the graph state.

Lives outside main.py and stream.py to avoid circular imports between them.
"""
from __future__ import annotations

from typing import Any

from app.graph.state import GraphState


def select_best_output(state: GraphState) -> tuple[dict[str, Any], float, int]:
    """Return (synthesis, confidence, iteration) for the best iteration.

    If the evaluator tracked best_synthesis/best_confidence across iterations,
    we use that. Otherwise we fall back to the current iteration's synthesis.

    This makes the function safe to call even if the evaluator never ran
    (e.g. routing errored and no synthesis was produced — we still return
    an empty dict so callers can handle the empty case uniformly).
    """
    best_synth = state.get("best_synthesis")
    best_conf = state.get("best_confidence")
    best_iter = state.get("best_iteration")

    if best_synth is not None and best_conf is not None:
        # If the last iteration genuinely scored higher than the recorded
        # best, prefer it (this can happen if the evaluator's tracking lagged
        # somehow). Tie-break already happened inside the evaluator.
        current_conf = state.get("confidence") or 0.0
        if current_conf > best_conf + 1e-6:
            return (
                state.get("synthesis") or {},
                current_conf,
                state.get("iterations", 0),
            )
        return best_synth, best_conf, best_iter or 0

    return (
        state.get("synthesis") or {},
        state.get("confidence") or 0.0,
        state.get("iterations", 0),
    )
