"""Router node — decides which data sources to consult.

This is a classification call. We use the cheaper/faster Lite model
to save quota for the heavier reasoning nodes.
"""
from __future__ import annotations

from app.agents._json_utils import extract_json
from app.graph.state import GraphState
from app.llm import get_lite_llm, invoke_with_retry
from app.logging_setup import get_logger

log = get_logger("agent.router")

ROUTER_PROMPT = """You are a routing classifier for an enterprise knowledge system.

The system has two data sources:
1. SQL DATABASE: structured sales data (regions, products, quarters, revenue, units_sold).
   Use when the question asks about NUMBERS, METRICS, REVENUE, UNITS, SALES, regional performance, products.
2. DOCUMENT STORE: unstructured PDF reports about SUPPLY CHAIN, LOGISTICS, RISK, DELAYS, OPERATIONS.
   Use when the question asks about narrative information, delays, port congestion, risk outlook, qualitative analysis.

Given the user's query, decide the route:
- "sql_only"  -> only the SQL database is needed
- "rag_only"  -> only the document store is needed
- "both"      -> the query requires combining structured data with documents

Respond with ONLY a JSON object, no commentary:
{"route": "sql_only" | "rag_only" | "both", "reason": "one-sentence justification"}

User query: {query}
"""


def router_node(state: GraphState) -> dict:
    query = state["query"]
    log.info("Routing query: %s", query[:100])

    llm = get_lite_llm()
    prompt = ROUTER_PROMPT.replace("{query}", query)

    try:
        raw = invoke_with_retry(llm, prompt)
        parsed = extract_json(raw)
        route = parsed.get("route", "both")
        if route not in ("sql_only", "rag_only", "both"):
            log.warning("Router returned unknown route %r; defaulting to 'both'", route)
            route = "both"
        log.info("Route: %s | reason: %s", route, parsed.get("reason", ""))
    except Exception as e:
        log.error("Router failed (%s); defaulting to 'both'", e)
        route = "both"

    agents = list(state.get("agents_used", []))
    if "router" not in agents:
        agents.append("router")

    return {"route": route, "agents_used": agents}
