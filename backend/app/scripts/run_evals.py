"""Run the eval set against the local graph and print a scorecard.

Usage (from backend/, venv active):
    python -m app.scripts.run_evals
    python -m app.scripts.run_evals --verbose                 # shows summary text + retrieved sources on every question
    python -m app.scripts.run_evals --failed-only             # only show failures in detail
    python -m app.scripts.run_evals --only sql_002            # run a single question by id prefix
    python -m app.scripts.run_evals --output evals/results.json
    python -m app.scripts.run_evals --no-cache                # clear cache first
    python -m app.scripts.run_evals --delay 3                 # sleep N seconds between questions (rate limit mitigation)

Scoring is deterministic:
  - route_correct      expected_route matches actual route
  - sources_found      every expected_sources file appears in rag_findings
  - numbers_present    every must_contain_numbers value appears in summary
  - confidence_ok      confidence >= min_confidence
  - latency_ok         duration_ms <= max_duration_ms
  - no_warnings_ok     quality_warnings is empty (when no_warnings=true)
  - no_error           the graph didn't error
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import yaml

from app import cache as cache_module
from app import observability
from app.config import PROJECT_ROOT
from app.graph.builder import APP_GRAPH
from app.graph.state import GraphState
from app.graph.utils import select_best_output
from app.logging_setup import get_logger

log = get_logger("evals")

EVAL_YAML = PROJECT_ROOT / "backend" / "evals" / "questions.yaml"


# ---------- ANSI color helpers ----------

class C:
    GREEN = "\033[32m"
    RED = "\033[31m"
    YELLOW = "\033[33m"
    DIM = "\033[2m"
    BOLD = "\033[1m"
    RESET = "\033[0m"


def _load_questions() -> list[dict[str, Any]]:
    with open(EVAL_YAML, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return data.get("questions", [])


def _run_one(question: dict[str, Any]) -> dict[str, Any]:
    """Run a single eval question and return raw results."""
    query = question["query"]
    initial_state: GraphState = {
        "query": query,
        "max_iterations": 3,
        "iterations": 0,
        "agents_used": [],
        "errors": [],
    }

    start = time.time()
    error = None
    result: GraphState = {}
    with observability.start_trace(query) as trace:
        try:
            result = APP_GRAPH.invoke(initial_state, config={"recursion_limit": 25})
        except Exception as e:
            error = str(e)
            trace.error = error
        if not error:
            synthesis, confidence, best_iter = select_best_output(result)
            trace.route = result.get("route")
            trace.iterations = result.get("iterations", 0)
            trace.confidence = confidence
            trace.agents_used = result.get("agents_used", [])
    duration_ms = int((time.time() - start) * 1000)

    if error:
        return {
            "query": query, "route": None, "confidence": 0.0,
            "iterations": 0, "best_iteration": 0, "duration_ms": duration_ms,
            "error": error, "summary": "", "key_findings": [],
            "quality_warnings": [], "sql_rows": [], "rag_sources": [],
        }

    synthesis, confidence, best_iter = select_best_output(result)
    sql_results = result.get("sql_results") or {}
    rag_results = result.get("rag_results") or []

    return {
        "query": query,
        "route": result.get("route"),
        "confidence": confidence,
        "iterations": result.get("iterations"),
        "best_iteration": best_iter,
        "duration_ms": duration_ms,
        "error": None,
        "summary": synthesis.get("summary", ""),
        "key_findings": synthesis.get("key_findings", []),
        "quality_warnings": synthesis.get("quality_warnings", []),
        "sql_rows": sql_results.get("rows", []) if isinstance(sql_results, dict) else [],
        "rag_sources": sorted({
            (r.get("metadata") or {}).get("source")
            for r in rag_results
            if (r.get("metadata") or {}).get("source")
        }),
    }


def _score(question: dict[str, Any], run: dict[str, Any]) -> dict[str, Any]:
    """Apply each scoring rule and return a dict of pass/fail flags + score."""
    checks: dict[str, Any] = {}

    if "expected_route" in question:
        checks["route_correct"] = run["route"] == question["expected_route"]
        if not checks["route_correct"]:
            checks["_route_detail"] = f"expected {question['expected_route']!r}, got {run['route']!r}"

    if "expected_sources" in question:
        expected = set(question["expected_sources"])
        actual = set(run["rag_sources"])
        checks["sources_found"] = expected.issubset(actual)
        if not checks["sources_found"]:
            checks["_sources_missing"] = sorted(expected - actual)
            checks["_sources_actual"] = sorted(actual)

    if "must_contain_numbers" in question:
        summary_lower = run["summary"].lower()
        findings_text = " ".join(run["key_findings"]).lower()
        haystack = summary_lower + " " + findings_text
        missing = []
        for n in question["must_contain_numbers"]:
            n_str = str(int(n)) if isinstance(n, (int, float)) and n == int(n) else str(n)
            n_formatted = f"{int(n):,}" if isinstance(n, (int, float)) and n == int(n) else n_str
            if n_str not in haystack and n_formatted not in haystack:
                missing.append(n)
        checks["numbers_present"] = not missing
        if missing:
            checks["_numbers_missing"] = missing

    if "min_confidence" in question:
        conf = run["confidence"] or 0.0
        checks["confidence_ok"] = conf >= question["min_confidence"]
        if not checks["confidence_ok"]:
            checks["_confidence_detail"] = f"required >={question['min_confidence']}, got {conf:.2f}"

    if "max_duration_ms" in question:
        checks["latency_ok"] = run["duration_ms"] <= question["max_duration_ms"]
        if not checks["latency_ok"]:
            checks["_latency_detail"] = f"required <={question['max_duration_ms']}ms, got {run['duration_ms']}ms"

    if question.get("no_warnings"):
        checks["no_warnings_ok"] = not run["quality_warnings"]
        if not checks["no_warnings_ok"]:
            checks["_warnings_detail"] = run["quality_warnings"]

    checks["no_error"] = run["error"] is None
    if not checks["no_error"]:
        checks["_error_detail"] = run["error"]

    bool_checks = [v for k, v in checks.items() if not k.startswith("_") and isinstance(v, bool)]
    score = sum(bool_checks) / len(bool_checks) if bool_checks else 1.0
    checks["score"] = round(score, 3)
    checks["passed"] = score == 1.0
    return checks


def _print_summary_row(qid: str, checks: dict[str, Any], run: dict[str, Any]) -> None:
    """One-line per-question scorecard row."""
    if checks.get("passed"):
        status_color = C.GREEN
        status = "PASS"
    else:
        status_color = C.RED
        status = "FAIL"
    conf = run["confidence"] or 0.0
    print(
        f"  {status_color}{status}{C.RESET}  {qid:<35} "
        f"score={checks['score']:.2f}  "
        f"conf={conf:.2f}  "
        f"{run['duration_ms']:>5}ms  "
        f"route={run['route']}"
    )


def _print_failure_detail(qid: str, question: dict[str, Any], checks: dict[str, Any], run: dict[str, Any]) -> None:
    """Verbose breakdown of why a question failed."""
    print(f"\n  {C.YELLOW}┌─ FAILURE DETAIL: {qid}{C.RESET}")
    print(f"  {C.DIM}│  Query: {question['query']}{C.RESET}")

    bool_checks = {k: v for k, v in checks.items() if not k.startswith("_") and isinstance(v, bool)}
    for check_name, passed in bool_checks.items():
        icon = f"{C.GREEN}✓{C.RESET}" if passed else f"{C.RED}✗{C.RESET}"
        detail_key = f"_{check_name.replace('_ok', '').replace('_correct', '').replace('_present', '').replace('_found', '')}_detail"
        # Try a few likely detail keys
        detail = None
        for k in [
            f"_{check_name}_detail",
            f"_{check_name.replace('_ok', '').replace('_correct', '_detail')}",
            f"_{check_name.replace('_ok', '_detail')}",
            f"_{check_name.replace('_correct', '_detail')}",
            f"_{check_name.replace('_found', '_missing')}",
            f"_{check_name.replace('_present', '_missing')}",
        ]:
            if k in checks:
                detail = checks[k]
                break
        if detail is not None:
            print(f"  {C.DIM}│{C.RESET}  {icon} {check_name}: {detail}")
        else:
            print(f"  {C.DIM}│{C.RESET}  {icon} {check_name}")

    if run["summary"]:
        print(f"  {C.DIM}│{C.RESET}  ")
        print(f"  {C.DIM}│{C.RESET}  Generated summary:")
        for line in run["summary"].split("\n"):
            print(f"  {C.DIM}│    {line[:120]}{C.RESET}")
    if run["rag_sources"]:
        print(f"  {C.DIM}│{C.RESET}  Retrieved sources: {run['rag_sources']}")
    if run["quality_warnings"]:
        print(f"  {C.DIM}│{C.RESET}  Quality warnings:")
        for w in run["quality_warnings"]:
            print(f"  {C.DIM}│    - {w}{C.RESET}")
    print(f"  {C.YELLOW}└─{C.RESET}")


def _print_verbose(qid: str, question: dict[str, Any], run: dict[str, Any]) -> None:
    """Verbose mode — show summary text + sources for every question."""
    print(f"  {C.DIM}    summary:  {run['summary'][:140]}{'...' if len(run['summary']) > 140 else ''}{C.RESET}")
    if run["rag_sources"]:
        print(f"  {C.DIM}    sources:  {run['rag_sources']}{C.RESET}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="Run question(s) whose id starts with this prefix")
    ap.add_argument("--output", help="Write JSON results to this file")
    ap.add_argument("--no-cache", action="store_true", help="Clear cache before run")
    ap.add_argument("--verbose", action="store_true", help="Show summary + sources for every question")
    ap.add_argument("--failed-only", action="store_true", help="Only show detail for failed questions (default behavior already does this, but suppresses pass rows)")
    ap.add_argument("--delay", type=float, default=0.0, help="Sleep N seconds between questions (rate-limit mitigation)")
    args = ap.parse_args()

    if args.no_cache:
        n = cache_module.clear_all()
        print(f"Cleared {n} cache entries.\n")

    questions = _load_questions()
    if args.only:
        questions = [q for q in questions if q.get("id", "").startswith(args.only)]
        if not questions:
            print(f"No question with id starting {args.only!r}")
            return 1

    print(f"Running {len(questions)} eval question(s)...\n")
    results: list[dict[str, Any]] = []
    total_pass = 0
    by_category: dict[str, list[int]] = {}
    failures: list[tuple[str, dict[str, Any], dict[str, Any], dict[str, Any]]] = []

    for i, q in enumerate(questions):
        qid = q.get("id", q["query"][:30])
        run = _run_one(q)
        checks = _score(q, run)

        if not args.failed_only or not checks.get("passed"):
            _print_summary_row(qid, checks, run)
        if args.verbose:
            _print_verbose(qid, q, run)

        if checks.get("passed"):
            total_pass += 1
        else:
            failures.append((qid, q, checks, run))

        results.append({"id": qid, "question": q, "run": run, "checks": checks})
        category = qid.split("_")[0]
        by_category.setdefault(category, []).append(1 if checks.get("passed") else 0)

        if args.delay > 0 and i < len(questions) - 1:
            time.sleep(args.delay)

    # ---------- Failure details ----------
    if failures:
        print(f"\n{C.BOLD}━━━ FAILURE DETAILS ({len(failures)}) ━━━{C.RESET}")
        for qid, q, checks, run in failures:
            _print_failure_detail(qid, q, checks, run)

    # ---------- Final scorecard ----------
    print(f"\n{C.BOLD}{'='*72}{C.RESET}")
    pct = 100 * total_pass / len(questions) if questions else 0
    color = C.GREEN if pct >= 80 else (C.YELLOW if pct >= 60 else C.RED)
    print(f"{C.BOLD}OVERALL:{C.RESET} {color}{total_pass}/{len(questions)} passed ({pct:.0f}%){C.RESET}")
    print(f"{C.BOLD}{'='*72}{C.RESET}")
    for cat, scores in sorted(by_category.items()):
        print(f"  {cat:<10}  {sum(scores)}/{len(scores)} passed")

    avg_conf = sum((r["run"]["confidence"] or 0.0) for r in results) / len(results) if results else 0
    avg_dur = sum(r["run"]["duration_ms"] for r in results) / len(results) if results else 0
    print(f"\n  avg confidence: {avg_conf:.2f}")
    print(f"  avg duration:   {avg_dur:.0f}ms")

    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out, "w", encoding="utf-8") as f:
            json.dump({
                "total_pass": total_pass,
                "total_questions": len(questions),
                "results": results,
            }, f, indent=2, default=str)
        print(f"\nWrote detailed results to {out}")

    return 0 if total_pass == len(questions) else 2


if __name__ == "__main__":
    sys.exit(main())
