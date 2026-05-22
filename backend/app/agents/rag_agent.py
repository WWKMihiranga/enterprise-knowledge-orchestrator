"""RAG Agent — retrieves relevant passages from the document store."""
from __future__ import annotations

from app.graph.state import GraphState
from app.logging_setup import get_logger
from app.tools.vectorstore import similarity_search

log = get_logger("agent.rag")


def rag_agent_node(state: GraphState) -> dict:
    query = state["query"]
    feedback = state.get("feedback")

    # If the evaluator gave feedback, augment the retrieval query.
    search_query = query
    if feedback:
        search_query = f"{query} | additional context needed: {feedback}"

    log.info("RAG retrieval for: %s", search_query[:120])

    try:
        results = similarity_search(search_query)
        log.info("Retrieved %d chunks", len(results))
    except Exception as e:
        log.error("RAG agent failure: %s", e)
        results = []

    agents = list(state.get("agents_used", []))
    if "rag_agent" not in agents:
        agents.append("rag_agent")

    return {
        "rag_results": results,
        "agents_used": agents,
    }
