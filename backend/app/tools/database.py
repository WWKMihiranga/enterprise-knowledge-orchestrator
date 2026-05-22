"""Safe read-only SQL execution against Postgres.

Security rules (defense in depth):
1. Only SELECT statements allowed (rejected: INSERT/UPDATE/DELETE/DROP/TRUNCATE/ALTER/CREATE/GRANT).
2. Only a single statement per call (no `;` chaining tricks).
3. Hard LIMIT injected if the LLM forgot one.
4. Row count cap to protect memory.
5. Statement timeout to prevent runaway queries.
"""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.config import DATABASE_URL
from app.logging_setup import get_logger

log = get_logger("tools.database")

_engine: Engine | None = None

MAX_ROWS = 200
STATEMENT_TIMEOUT_MS = 5000

FORBIDDEN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|TRUNCATE|ALTER|CREATE|GRANT|REVOKE|COPY|VACUUM|REINDEX)\b",
    re.IGNORECASE,
)


def get_engine() -> Engine:
    """Lazy-init a single shared engine."""
    global _engine
    if _engine is None:
        _engine = create_engine(
            DATABASE_URL,
            pool_pre_ping=True,
            pool_size=2,
            max_overflow=2,
        )
    return _engine


def get_schema_description() -> str:
    """Plain-language schema summary fed to the SQL agent's prompt.

    We could introspect with information_schema dynamically, but for a
    fixed seed schema a hand-written description gives the LLM cleaner
    context and tends to produce better SQL.
    """
    return """
Tables and columns:

regions(region_id INT PK, region_name VARCHAR, continent VARCHAR)
  - continents present: 'Asia', 'Europe', 'North America', 'South America'

products(product_id INT PK, product_name VARCHAR, category VARCHAR, unit_price NUMERIC)

sales(sale_id INT PK, region_id INT FK->regions, product_id INT FK->products,
      quarter VARCHAR, year INT, units_sold INT, revenue NUMERIC)
  - quarter values: 'Q1','Q2','Q3','Q4'
  - year: integer (e.g. 2025)
  - revenue: in USD

Join hints:
  sales.region_id = regions.region_id
  sales.product_id = products.product_id
""".strip()


def _sanitize_sql(sql: str) -> str:
    """Strip markdown fences and trailing semicolons; reject dangerous SQL."""
    s = sql.strip()
    # Strip ```sql ... ``` fences if the LLM included them
    s = re.sub(r"^```(?:sql)?\s*", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s*```\s*$", "", s)
    s = s.strip().rstrip(";").strip()

    if ";" in s:
        raise ValueError("Multiple statements are not allowed.")
    if FORBIDDEN.search(s):
        raise ValueError("Only SELECT statements are permitted.")
    if not re.match(r"^\s*(SELECT|WITH)\b", s, re.IGNORECASE):
        raise ValueError("Query must start with SELECT or WITH.")
    return s


def _inject_limit(sql: str) -> str:
    """Append LIMIT if absent."""
    if re.search(r"\bLIMIT\s+\d+\b", sql, re.IGNORECASE):
        return sql
    return f"{sql} LIMIT {MAX_ROWS}"


def run_sql(sql: str) -> dict[str, Any]:
    """Execute a SELECT and return {columns, rows, row_count, sql_executed}.

    Raises ValueError for unsafe SQL. Returns an error dict for runtime failures
    so the calling agent can decide whether to retry or surface the error.
    """
    try:
        clean = _sanitize_sql(sql)
        clean = _inject_limit(clean)
    except ValueError as e:
        log.warning("SQL rejected: %s | sql=%r", e, sql)
        return {"error": str(e), "sql_executed": sql}

    engine = get_engine()
    log.info("Executing SQL: %s", clean)
    try:
        with engine.connect() as conn:
            conn.execute(text(f"SET LOCAL statement_timeout = {STATEMENT_TIMEOUT_MS}"))
            result = conn.execute(text(clean))
            columns = list(result.keys())
            rows = [dict(zip(columns, row)) for row in result.fetchmany(MAX_ROWS)]
    except Exception as e:
        log.error("SQL execution failed: %s", e)
        return {"error": f"Execution error: {e}", "sql_executed": clean}

    # Convert Decimal to float for JSON serializability
    for row in rows:
        for k, v in row.items():
            if hasattr(v, "is_finite"):  # decimal.Decimal
                row[k] = float(v)

    return {
        "columns": columns,
        "rows": rows,
        "row_count": len(rows),
        "sql_executed": clean,
    }
