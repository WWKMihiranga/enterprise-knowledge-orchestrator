"""LangGraph construction.

Topology (matches docs/agent-graph.md):

    START
      v
    router
     /|\\
    / | \\
   v  v  v
  sql rag both_sql -> both_rag
    \\ |  /
     v v v
    synthesizer
      v
    evaluator
      v
    (loop back to router OR end)
"""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from app.agents.evaluator import evaluator_node
from app.agents.rag_agent import rag_agent_node
from app.agents.router import router_node
from app.agents.sql_agent import sql_agent_node
from app.agents.synthesizer import synthesizer_node
from app.config import CONFIDENCE_THRESHOLD
from app.graph.state import GraphState
from app.logging_setup import get_logger

log = get_logger("graph.builder")


# --- Conditional edge functions ---

def route_after_router(state: GraphState) -> str:
    """After router, send the query to the appropriate first agent."""
    route = state.get("route", "both")
    if route == "sql_only":
        return "sql_agent"
    if route == "rag_only":
        return "rag_agent"
    # "both" -> run SQL first, then chain to RAG
    return "sql_agent"


def route_after_sql(state: GraphState) -> str:
    """After SQL, either go to RAG (if 'both') or to the synthesizer."""
    return "rag_agent" if state.get("route") == "both" else "synthesizer"


def route_after_evaluator(state: GraphState) -> str:
    """Loop back if confidence is low and we have iterations left."""
    confidence = state.get("confidence") or 0.0
    iterations = state.get("iterations", 0)
    max_iter = state.get("max_iterations", 3)

    if confidence >= CONFIDENCE_THRESHOLD:
        log.info("Confidence %.2f >= %.2f -> ending.", confidence, CONFIDENCE_THRESHOLD)
        return END
    if iterations >= max_iter:
        log.info(
            "Max iterations reached (%d) at confidence %.2f -> ending.",
            iterations, confidence,
        )
        return END

    log.info(
        "Looping: confidence %.2f below %.2f, iteration %d/%d",
        confidence, CONFIDENCE_THRESHOLD, iterations, max_iter,
    )
    return "router"


def build_graph():
    """Compile and return the LangGraph application."""
    g = StateGraph(GraphState)

    g.add_node("router", router_node)
    g.add_node("sql_agent", sql_agent_node)
    g.add_node("rag_agent", rag_agent_node)
    g.add_node("synthesizer", synthesizer_node)
    g.add_node("evaluator", evaluator_node)

    g.add_edge(START, "router")

    g.add_conditional_edges(
        "router",
        route_after_router,
        {"sql_agent": "sql_agent", "rag_agent": "rag_agent"},
    )

    g.add_conditional_edges(
        "sql_agent",
        route_after_sql,
        {"rag_agent": "rag_agent", "synthesizer": "synthesizer"},
    )

    g.add_edge("rag_agent", "synthesizer")
    g.add_edge("synthesizer", "evaluator")

    g.add_conditional_edges(
        "evaluator",
        route_after_evaluator,
        {"router": "router", END: END},
    )

    return g.compile()


# Build once at import time so the FastAPI app reuses it.
APP_GRAPH = build_graph()
