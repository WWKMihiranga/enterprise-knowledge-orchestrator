"""Bootstrap: seed Postgres if empty, ingest PDFs if vector store is empty.

Run once at container startup before gunicorn starts.

Usage:
    python -m app.scripts.bootstrap
"""
from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import text

from app.config import PROJECT_ROOT
from app.logging_setup import get_logger
from app.tools.database import get_engine
from app.tools.vectorstore import get_or_create_collection

log = get_logger("bootstrap")

SEED_SQL_PATH = PROJECT_ROOT / "sample_data" / "seed.sql"


def seed_postgres_if_empty() -> bool:
    """Run seed.sql if the sales table doesn't exist or is empty."""
    engine = get_engine()
    try:
        with engine.connect() as conn:
            # Check if the sales table exists and has rows
            try:
                result = conn.execute(text("SELECT COUNT(*) FROM sales"))
                count = result.scalar()
                if count and count > 0:
                    log.info("Postgres already seeded (%d rows in sales). Skipping seed.", count)
                    return False
            except Exception:
                # Table doesn't exist yet
                log.info("sales table does not exist. Seeding.")
    except Exception as e:
        log.error("Cannot reach Postgres: %s", e)
        raise

    # Run seed.sql
    if not SEED_SQL_PATH.exists():
        raise RuntimeError(f"Seed SQL not found at {SEED_SQL_PATH}")

    sql_text = SEED_SQL_PATH.read_text()
    log.info("Running seed.sql (%d bytes)", len(sql_text))

    # Postgres doesn't allow multiple statements in one execute via SQLAlchemy
    # by default. We split on semicolons (our seed is simple enough that this
    # works — no functions, no triggers).
    statements = [s.strip() for s in sql_text.split(";") if s.strip()]
    with engine.begin() as conn:
        for stmt in statements:
            conn.execute(text(stmt))

    # Verify
    with engine.connect() as conn:
        n = conn.execute(text("SELECT COUNT(*) FROM sales")).scalar()
    log.info("Seeded Postgres: %d rows in sales", n)
    return True


def ingest_pdfs_if_empty() -> bool:
    """Run the PDF ingest if the ChromaDB collection is empty."""
    coll = get_or_create_collection()
    count = coll.count()
    if count > 0:
        log.info("Vector store already has %d chunks. Skipping ingest.", count)
        return False

    log.info("Vector store is empty. Ingesting PDFs.")
    # Import lazily — the ingest script does its own setup
    from app.scripts.ingest_pdfs import main as ingest_main
    ingest_main()
    return True


def main() -> int:
    log.info("=== Bootstrap starting ===")
    try:
        seed_postgres_if_empty()
    except Exception as e:
        log.error("Postgres seed failed: %s", e)
        return 1

    try:
        ingest_pdfs_if_empty()
    except Exception as e:
        log.error("PDF ingest failed: %s", e)
        return 1

    log.info("=== Bootstrap complete ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
