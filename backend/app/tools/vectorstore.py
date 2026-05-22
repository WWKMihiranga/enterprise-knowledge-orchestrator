"""ChromaDB vector store for the RAG agent.

We use ChromaDB's bundled ONNX embedding model (all-MiniLM-L6-v2). It runs
locally on your machine - no API calls, no rate limits, no costs. The model
is ~80 MB and is auto-downloaded by Chroma the first time it's used,
typically into ~/.cache/chroma/onnx_models/.

This choice keeps the project fully free and removes one external dependency
(no embedding API key needed).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import chromadb
from chromadb.config import Settings
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

from app.config import CHROMA_COLLECTION, CHROMA_PERSIST_DIR, RAG_TOP_K
from app.logging_setup import get_logger

log = get_logger("tools.vectorstore")

_client: chromadb.PersistentClient | None = None
_embedding_fn: DefaultEmbeddingFunction | None = None


def _get_client() -> chromadb.PersistentClient:
    global _client
    if _client is None:
        Path(CHROMA_PERSIST_DIR).mkdir(parents=True, exist_ok=True)
        _client = chromadb.PersistentClient(
            path=CHROMA_PERSIST_DIR,
            settings=Settings(anonymized_telemetry=False),
        )
    return _client


def _get_embedding_fn() -> DefaultEmbeddingFunction:
    """Lazy-init the local ONNX embedder. First call may download ~80 MB."""
    global _embedding_fn
    if _embedding_fn is None:
        log.info("Initializing local ONNX embedding model (all-MiniLM-L6-v2)")
        _embedding_fn = DefaultEmbeddingFunction()
    return _embedding_fn


def get_or_create_collection():
    """Get the collection, attaching our local embedding function.

    Passing embedding_function here means Chroma will call it automatically
    on add() and query() — we no longer pass pre-computed vectors.
    """
    return _get_client().get_or_create_collection(
        name=CHROMA_COLLECTION,
        embedding_function=_get_embedding_fn(),
        metadata={"hnsw:space": "cosine"},
    )


def reset_collection() -> None:
    """Drop and recreate the collection. Used by the ingestion script."""
    client = _get_client()
    try:
        client.delete_collection(CHROMA_COLLECTION)
        log.info("Deleted existing collection %s", CHROMA_COLLECTION)
    except Exception:
        pass  # didn't exist
    client.create_collection(
        name=CHROMA_COLLECTION,
        embedding_function=_get_embedding_fn(),
        metadata={"hnsw:space": "cosine"},
    )
    log.info("Created collection %s", CHROMA_COLLECTION)


def add_documents(
    texts: list[str],
    metadatas: list[dict[str, Any]],
    ids: list[str],
) -> None:
    """Upsert documents in batches. Chroma handles embedding internally."""
    assert len(texts) == len(metadatas) == len(ids)
    coll = get_or_create_collection()

    BATCH = 32
    for i in range(0, len(texts), BATCH):
        end = i + BATCH
        coll.add(
            documents=texts[i:end],
            metadatas=metadatas[i:end],
            ids=ids[i:end],
        )
        log.info("Indexed batch %d-%d", i, min(end, len(texts)))


def similarity_search(query: str, k: int | None = None) -> list[dict[str, Any]]:
    """Return top-k matches as a list of {text, metadata, distance}."""
    k = k or RAG_TOP_K
    coll = get_or_create_collection()
    if coll.count() == 0:
        log.warning("Vector store is empty. Run ingest_pdfs.py first.")
        return []

    res = coll.query(
        query_texts=[query],
        n_results=k,
        include=["documents", "metadatas", "distances"],
    )
    docs = res.get("documents", [[]])[0]
    metas = res.get("metadatas", [[]])[0]
    dists = res.get("distances", [[]])[0]
    return [
        {"text": d, "metadata": m or {}, "distance": float(dist)}
        for d, m, dist in zip(docs, metas, dists)
    ]
