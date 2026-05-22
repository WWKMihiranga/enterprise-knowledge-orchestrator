"""SQL Agent — natural language -> safe SQL -> executed results."""
from __future__ import annotations

from app.graph.state import GraphState
from app.llm import get_llm, invoke_with_retry
from app.logging_setup import get_logger
from app.tools.database import get_schema_description, run_sql

log = get_logger("agent.sql")

SQL_PROMPT = """You are an expert PostgreSQL analyst. Generate a SINGLE safe SELECT query.

SCHEMA:
{schema}

RULES:
- Output ONLY the raw SQL. No markdown fences, no explanation, no semicolons.
- Use explicit JOINs with table aliases (s, r, p).
- Always SELECT meaningful column names (use aliases).
- For "Asia" or any continent, filter via regions.continent.
- Never use INSERT, UPDATE, DELETE, DROP or any DDL.
- If comparing quarters (e.g. Q3 vs Q2), use SUM() with GROUP BY and CASE WHEN, returning columns like q2_revenue, q3_revenue.
- Limit to relevant columns; the executor will cap at 200 rows.

USER QUESTION:
{query}

{feedback_block}

SQL:"""


def _format_feedback(feedback: str | None) -> str:
    if not feedback:
        return ""
    return f"PREVIOUS ATTEMPT FEEDBACK (improve your query based on this):\n{feedback}\n"


def sql_agent_node(state: GraphState) -> dict:
    query = state["query"]
    feedback = state.get("feedback")
    log.info("SQL agent processing: %s", query[:100])

    llm = get_llm(temperature=0)
    prompt = (
        SQL_PROMPT
        .replace("{schema}", get_schema_description())
        .replace("{query}", query)
        .replace("{feedback_block}", _format_feedback(feedback))
    )

    sql_text = ""
    try:
        sql_text = invoke_with_retry(llm, prompt)
        log.info("LLM proposed SQL: %s", sql_text)
        results = run_sql(sql_text)
    except Exception as e:
        log.error("SQL agent failure: %s", e)
        results = {"error": f"SQL agent error: {e}", "sql_executed": sql_text}

    agents = list(state.get("agents_used", []))
    if "sql_agent" not in agents:
        agents.append("sql_agent")

    errors = list(state.get("errors", []))
    if "error" in results:
        errors.append(f"sql_agent: {results['error']}")

    return {
        "sql_results": results,
        "agents_used": agents,
        "errors": errors,
    }
