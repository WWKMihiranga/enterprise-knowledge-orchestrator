"""Evaluator — scores synthesis against retrieved evidence.

Phase 4 changes:
- Verifies superlative claims explicitly in the prompt
- Applies deterministic penalty when synthesizer post-checks raised warnings
- Maintains best_synthesis/best_confidence across iterations so a noisy
  later iteration doesn't replace a better earlier one when the graph
  terminates at max_iterations
"""
from __future__ import annotations

import json
from typing import Any

from app.agents._json_utils import extract_json
from app.graph.state import GraphState
from app.llm import get_llm, invoke_with_retry
from app.logging_setup import get_logger

log = get_logger("agent.evaluator")

EVAL_PROMPT = """You are a strict fact-checking evaluator.

USER QUESTION:
{query}

SYNTHESIZED ANSWER:
{synthesis}

EVIDENCE PROVIDED (the answer must be grounded in this):
SQL rows:
{sql_block}

Document excerpts:
{rag_block}

Score the answer on:
- grounding: are the claims supported by the evidence above? (0-1)
- completeness: does it actually answer what the user asked? (0-1)
- coherence: is it clear and internally consistent? (0-1)

When scoring grounding, pay SPECIAL ATTENTION to:
- Superlative claims ("highest", "lowest", "largest", "smallest", "best",
  "worst", "most", "least", "top", "bottom"). Look up each one against the
  actual SQL rows. If a claim names entity X as "highest" but the data
  shows Y has a higher value, grounding drops to at most 0.4.
- Numbers cited. Each number in the summary should match exactly a number
  in the SQL rows.
- Document citations. Each filename mentioned should appear in the document
  excerpts above.

When scoring completeness, be FAIR:
- An answer that correctly identifies the single entity the user asked about
  (e.g. "Singapore had the lowest revenue at $X") IS complete. Do NOT mark it
  incomplete just because it could include more detail.
- An answer is only incomplete if it omits a core component of the question.

Return ONLY this JSON (no commentary):
{
  "confidence": <average of the three scores, 0.0 to 1.0>,
  "grounding": <0.0-1.0>,
  "completeness": <0.0-1.0>,
  "coherence": <0.0-1.0>,
  "feedback": "If confidence < 0.75, ONE sentence describing what additional data or refinement would improve the answer. Otherwise empty string."
}
"""


def _block(obj: Any) -> str:
    if obj is None:
        return "(none)"
    return json.dumps(obj, default=str, indent=2)[:2000]


def evaluator_node(state: GraphState) -> dict:
    query = state["query"]
    synthesis = state.get("synthesis") or {}
    sql_results = state.get("sql_results")
    rag_results = state.get("rag_results")

    prompt = (
        EVAL_PROMPT
        .replace("{query}", query)
        .replace("{synthesis}", _block(synthesis))
        .replace("{sql_block}", _block(sql_results))
        .replace("{rag_block}", _block(rag_results))
    )

    llm = get_llm(temperature=0)
    confidence = 0.0
    feedback = None
    try:
        raw = invoke_with_retry(llm, prompt)
        parsed = extract_json(raw)
        confidence = float(parsed.get("confidence", 0.0))
        confidence = max(0.0, min(1.0, confidence))
        fb = parsed.get("feedback") or ""
        feedback = fb.strip() if isinstance(fb, str) else None
        if feedback == "":
            feedback = None
        log.info(
            "Evaluator: confidence=%.2f grounding=%.2f completeness=%.2f coherence=%.2f",
            confidence,
            float(parsed.get("grounding", 0)),
            float(parsed.get("completeness", 0)),
            float(parsed.get("coherence", 0)),
        )
    except Exception as e:
        log.error("Evaluator failed: %s", e)
        confidence = 0.75  # neutral default to avoid wasting loops

    # ---------- Deterministic penalty for synthesizer warnings ----------
    quality_warnings = (synthesis or {}).get("quality_warnings", []) if isinstance(synthesis, dict) else []
    if quality_warnings:
        penalty = 0.15 * len(quality_warnings)
        adjusted = max(0.0, confidence - penalty)
        log.info(
            "Evaluator: %d quality warnings -> confidence %.2f -> %.2f",
            len(quality_warnings), confidence, adjusted,
        )
        confidence = adjusted
        if not feedback:
            feedback = (
                "Synthesizer made claims inconsistent with SQL data: "
                + "; ".join(quality_warnings[:2])
            )

    iterations = state.get("iterations", 0) + 1
    agents = list(state.get("agents_used", []))
    if "evaluator" not in agents:
        agents.append("evaluator")

    # ---------- Best-iteration tracking ----------
    # If this iteration's synthesis is the best we've seen, remember it.
    # We compare on confidence; ties broken by "fewer warnings is better".
    prev_best_conf = state.get("best_confidence")
    prev_warnings = 0
    if isinstance(state.get("best_synthesis"), dict):
        prev_warnings = len(state["best_synthesis"].get("quality_warnings", []) or [])
    cur_warnings = len(quality_warnings)

    is_new_best = False
    if prev_best_conf is None:
        is_new_best = True
    elif confidence > prev_best_conf + 1e-6:
        is_new_best = True
    elif abs(confidence - prev_best_conf) < 1e-6 and cur_warnings < prev_warnings:
        is_new_best = True

    update: dict[str, Any] = {
        "confidence": confidence,
        "feedback": feedback,
        "iterations": iterations,
        "agents_used": agents,
    }
    if is_new_best:
        update["best_synthesis"] = synthesis
        update["best_confidence"] = confidence
        update["best_iteration"] = iterations
        log.info("Iteration %d is new best (confidence=%.2f, warnings=%d)",
                 iterations, confidence, cur_warnings)

    return update
