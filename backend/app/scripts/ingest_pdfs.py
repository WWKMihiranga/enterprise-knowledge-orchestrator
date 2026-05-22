"""Ingest PDFs from sample_data/pdfs into ChromaDB.

Run once after generating sample PDFs (and any time you add/change them).

Usage:
    python -m app.scripts.ingest_pdfs
"""
from __future__ import annotations

from pathlib import Path

from pypdf import PdfReader

from app.config import PDF_DIR
from app.logging_setup import get_logger
from app.tools.vectorstore import add_documents, reset_collection

log = get_logger("ingest")

CHUNK_SIZE = 800       # characters per chunk
CHUNK_OVERLAP = 120    # overlap between chunks for context preservation


def _chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Simple character-based chunker. Good enough for short PDFs.

    For production we'd use a token-aware splitter (e.g. langchain's
    RecursiveCharacterTextSplitter), but for our small sample PDFs this
    avoids an extra dependency.
    """
    text = text.strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        chunks.append(text[start:end].strip())
        if end == len(text):
            break
        start = end - overlap
    return [c for c in chunks if c]


def ingest_pdf(pdf_path: Path) -> tuple[list[str], list[dict], list[str]]:
    """Read a PDF and return (texts, metadatas, ids) ready for the vector store."""
    reader = PdfReader(str(pdf_path))
    texts: list[str] = []
    metadatas: list[dict] = []
    ids: list[str] = []

    for page_num, page in enumerate(reader.pages, start=1):
        page_text = (page.extract_text() or "").strip()
        if not page_text:
            continue
        chunks = _chunk_text(page_text)
        for chunk_idx, chunk in enumerate(chunks):
            texts.append(chunk)
            metadatas.append({
                "source": pdf_path.name,
                "page": page_num,
                "chunk": chunk_idx,
            })
            ids.append(f"{pdf_path.stem}_p{page_num}_c{chunk_idx}")

    return texts, metadatas, ids


def main() -> None:
    pdf_dir = Path(PDF_DIR)
    if not pdf_dir.exists():
        raise SystemExit(f"PDF directory not found: {pdf_dir}")

    pdfs = sorted(pdf_dir.glob("*.pdf"))
    if not pdfs:
        raise SystemExit(
            f"No PDFs in {pdf_dir}. Run:\n  python -m app.scripts.make_sample_pdfs"
        )

    log.info("Resetting vector collection...")
    reset_collection()

    total_chunks = 0
    for pdf in pdfs:
        log.info("Ingesting %s", pdf.name)
        texts, metas, ids = ingest_pdf(pdf)
        if texts:
            add_documents(texts, metas, ids)
            total_chunks += len(texts)
        else:
            log.warning("No text extracted from %s", pdf.name)

    log.info("Ingestion complete. %d chunks across %d PDFs.", total_chunks, len(pdfs))


if __name__ == "__main__":
    main()
