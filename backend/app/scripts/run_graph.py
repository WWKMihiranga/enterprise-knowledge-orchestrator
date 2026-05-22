"""Run the LangGraph end-to-end on a few queries without starting the server.

Useful for debugging the agent graph in isolation. Writes traces to
backend/logs/traces.jsonl just like the API endpoint.

Usage:
    python -m app.scripts.run_graph                     # runs all sample queries
    python -m app.scripts.run_graph "your question"     # runs just one
"""
from __future__ import annotations

import json
import sys
import time

from app import observability
from app.graph.builder import APP_GRAPH
from app.graph.state import GraphState
from app.graph.utils import select_best_output
from app.logging_setup import get_logger

log = get_logger("run_graph")

SAMPLE_QUERIES = [
    "What was the total Q3 2025 revenue by region in Asia?",
    "What supply chain risks were identified in Asia during Q3 2025?",
    "Analyze Q3 sales performance in Asia and cross-reference it with supply chain delay reports.",
]


def run_one(query: str) -> None:
    print("\n" + "=" * 80)
    print(f"QUERY: {query}")
    print("=" * 80)

    initial_state: GraphState = {
        "query": query,
        "max_iterations": 3,
        "iterations": 0,
        "agents_used": [],
        "errors": [],
    }

    start = time.time()
    with observability.start_trace(query) as trace:
        try:
            result = APP_GRAPH.invoke(initial_state, config={"recursion_limit": 25})
        except Exception as e:
            trace.error = str(e)
            print(f"GRAPH ERROR: {e}")
            return
        trace.route = result.get("route")
        trace.iterations = result.get("iterations", 0)
        trace.agents_used = result.get("agents_used", [])
        synthesis, confidence, best_iter = select_best_output(result)
        trace.confidence = confidence
    elapsed = time.time() - start

    print(f"\nROUTE:       {result.get('route')}")
    print(f"AGENTS:      {', '.join(result.get('agents_used', []))}")
    print(f"ITERATIONS:  {result.get('iterations')} (best was iter {best_iter})")
    print(f"CONFIDENCE:  {confidence:.2f}")
    print(f"DURATION:    {elapsed:.1f}s")
    print(f"\nSUMMARY:\n  {synthesis.get('summary', '(none)')}")

    findings = synthesis.get("key_findings", [])
    if findings:
        print("\nKEY FINDINGS:")
        for f in findings:
            print(f"  - {f}")

    warnings = synthesis.get("quality_warnings", [])
    if warnings:
        print("\nQUALITY WARNINGS:")
        for w in warnings:
            print(f"  - {w}")

    charts = synthesis.get("charts", [])
    if charts:
        print(f"\nCHARTS: {len(charts)}")
        for c in charts:
            print(f"  - {c.get('type')}: {c.get('title')}")

    sql = result.get("sql_results") or {}
    if sql.get("rows"):
        print(f"\nSQL ROWS ({sql.get('row_count')}):")
        for row in sql["rows"][:5]:
            print(f"  {json.dumps(row, default=str)}")

    if result.get("errors"):
        print("\nERRORS:")
        for e in result["errors"]:
            print(f"  - {e}")


def main() -> None:
    if len(sys.argv) > 1:
        run_one(" ".join(sys.argv[1:]))
        return

    for q in SAMPLE_QUERIES:
        run_one(q)
        time.sleep(2)


if __name__ == "__main__":
    main()
