"""End-of-Phase-1 smoke test: verify all components are reachable.

Usage (from project root with venv active):
    python -m app.scripts.smoke_test
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def check(name: str, fn) -> bool:
    try:
        fn()
        print(f"[OK]   {name}")
        return True
    except Exception as e:
        print(f"[FAIL] {name}: {e}")
        return False


def check_env() -> None:
    assert os.getenv("GROQ_API_KEY"), "GROQ_API_KEY missing"
    assert os.getenv("DATABASE_URL"), "DATABASE_URL missing"


def check_postgres() -> None:
    import psycopg2
    conn = psycopg2.connect(os.getenv("DATABASE_URL"))
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM sales;")
    n = cur.fetchone()[0]
    assert n > 0, "sales table empty"
    conn.close()


def check_chroma() -> None:
    """Verify Chroma works with its bundled local ONNX embedder."""
    import chromadb
    from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
    from app.config import CHROMA_PERSIST_DIR

    Path(CHROMA_PERSIST_DIR).mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=CHROMA_PERSIST_DIR)
    emb = DefaultEmbeddingFunction()
    col = client.get_or_create_collection("smoke_test", embedding_function=emb)
    col.add(documents=["hello world"], ids=["1"])
    res = col.query(query_texts=["hello"], n_results=1)
    assert res["documents"][0], "chroma query returned nothing"
    client.delete_collection("smoke_test")


def check_groq() -> None:
    from langchain_groq import ChatGroq
    llm = ChatGroq(
        model="llama-3.1-8b-instant",
        api_key=os.getenv("GROQ_API_KEY"),
        temperature=0,
        max_tokens=20,
    )
    resp = llm.invoke("Reply with exactly the word: PONG")
    assert "PONG" in resp.content.upper(), f"unexpected: {resp.content}"


def check_pdfs() -> None:
    from app.config import PDF_DIR
    pdfs = list(PDF_DIR.glob("*.pdf"))
    assert len(pdfs) >= 3, f"expected >=3 PDFs, found {len(pdfs)}"


def main() -> None:
    # Ensure config loads .env from project root
    from app import config  # noqa: F401

    results = [
        check("environment variables", check_env),
        check("postgres connection", check_postgres),
        check("chromadb (local embeddings)", check_chroma),
        check("groq API",             check_groq),
        check("sample PDFs",          check_pdfs),
    ]

    if all(results):
        print("\nAll systems go. Phase 1 complete.")
        sys.exit(0)
    else:
        print("\nSome checks failed. Fix before continuing.")
        sys.exit(1)


if __name__ == "__main__":
    main()
