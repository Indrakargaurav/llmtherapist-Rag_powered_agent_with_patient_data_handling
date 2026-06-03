"""
RAG populator: ingest knowledge files (PDF, TXT, MD) from a folder into Qdrant.
Tracks ingested filenames in MongoDB to avoid duplicate ingestion.
Uses free local model all-MiniLM-L6-v2 (sentence-transformers); no API key required.

How to run:
  From llmservice directory (with .env and venv active):
    python rag_populator/knowledge_ingestor.py
    python rag_populator/knowledge_ingestor.py --dir path/to/docs --no-skip

  From repo root:
    cd llmservice && python rag_populator/knowledge_ingestor.py

  Default source: same folder as this script (rag_populator). Put PDF/TXT/MD files there.
  Options: --dir SOURCE_FOLDER  --collection NAME  --no-skip (re-ingest all)
  Env: KNOWLEDGE_SOURCE_DIR, QDRANT_URL, QDRANT_API_KEY (and Mongo for tracking). Set USE_LOCAL_EMBEDDINGS=true in llmmcp for RAG search to use the same model.
"""
from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

# Ensure app is importable and .env is loaded whether run from llmservice or llmservice/rag_populator
_script_dir = Path(__file__).resolve().parent
_llmservice_root = _script_dir.parent  # llmservice/
if str(_llmservice_root) not in sys.path:
    sys.path.insert(0, str(_llmservice_root))
# Load llmservice/.env so config finds QDRANT_*, OPENAI_*, MONGO_* when cwd is rag_populator
_env_file = _llmservice_root / ".env"
if _env_file.exists():
    import dotenv
    dotenv.load_dotenv(_env_file)

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

# Default: same directory as this script (rag_populator). Override with KNOWLEDGE_SOURCE_DIR or --dir
DEFAULT_KNOWLEDGE_DIR = Path(__file__).resolve().parent
COLLECTION_INGESTED = "rag_ingested_files"
# Free local model (no API key). Same as llmmcp knowledge_tools when USE_LOCAL_EMBEDDINGS=true
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
VECTOR_SIZE = 384  # all-MiniLM-L6-v2 output dimension
CHUNK_SIZE = 512
CHUNK_OVERLAP = 64
SUPPORTED_EXTENSIONS = {".txt", ".md", ".pdf"}


def _get_settings():
    from app.config import get_settings
    return get_settings()


def _get_db():
    from app.db.mongo import get_db
    return get_db()


def _get_qdrant_client() -> QdrantClient:
    s = _get_settings()
    if not s.qdrant_url or not s.qdrant_api_key:
        raise RuntimeError("Qdrant is not configured. Set QDRANT_URL and QDRANT_API_KEY in .env")
    return QdrantClient(url=s.qdrant_url, api_key=s.qdrant_api_key, timeout=60.0)


def _get_collection_vector_size(client: QdrantClient, collection_name: str) -> int | None:
    """Return the vector dimension of the collection, or None if unknown."""
    try:
        info = client.get_collection(collection_name)
        params = getattr(getattr(info, "config", None), "params", None)
        if params is None:
            return None
        vectors = getattr(params, "vectors", None)
        if vectors is None:
            return None
        if hasattr(vectors, "size"):
            return int(vectors.size)
        if isinstance(vectors, dict):
            for v in vectors.values():
                if hasattr(v, "size"):
                    return int(v.size)
        return None
    except Exception:
        return None


def _ensure_collection(client: QdrantClient, collection_name: str) -> None:
    """Ensure collection exists with VECTOR_SIZE (384 for MiniLM). Recreate if dimension mismatch (e.g. old 1536)."""
    current_size = _get_collection_vector_size(client, collection_name)
    if current_size is not None and current_size != VECTOR_SIZE:
        client.delete_collection(collection_name)
        current_size = None  # force recreate below
    if current_size is None:
        client.create_collection(
            collection_name=collection_name,
            vectors_config=VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE),
        )


def _get_embedding_model():
    """Lazy-load sentence-transformers model (free, runs locally)."""
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(EMBEDDING_MODEL)


def _embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed texts using all-MiniLM-L6-v2 (free, no API key)."""
    if not texts:
        return []
    model = _get_embedding_model()
    embeddings = model.encode(texts, convert_to_numpy=True)
    return embeddings.tolist()


def _chunk_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    words = text.split()
    chunks = []
    start = 0
    while start < len(words):
        end = min(start + chunk_size, len(words))
        chunk = " ".join(words[start:end])
        if chunk.strip():
            chunks.append(chunk)
        if end >= len(words):
            break
        start = end - overlap
    return chunks


def _extract_text_from_pdf(path: Path) -> str:
    from pypdf import PdfReader
    reader = PdfReader(str(path))
    parts = []
    for page in reader.pages:
        parts.append(page.extract_text() or "")
    return "\n".join(parts)


def _extract_text(path: Path) -> str:
    suf = path.suffix.lower()
    if suf == ".pdf":
        return _extract_text_from_pdf(path)
    if suf in (".txt", ".md"):
        return path.read_text(encoding="utf-8", errors="ignore")
    return ""


def _get_ingested_set() -> set[str]:
    """Return set of (normalized) file paths already ingested (from MongoDB)."""
    db = _get_db()
    col = db[COLLECTION_INGESTED]
    out = set()
    for doc in col.find({}, {"file_key": 1}):
        out.add(doc.get("file_key", ""))
    return out


def _mark_ingested(file_key: str, file_path: str, filename: str) -> None:
    db = _get_db()
    col = db[COLLECTION_INGESTED]
    col.insert_one({
        "file_key": file_key,
        "file_path": file_path,
        "filename": filename,
        "ingested_at": datetime.now(timezone.utc),
    })


def ingest_folder(
    source_dir: Path | str | None = None,
    collection_name: str | None = None,
    skip_existing: bool = True,
) -> dict:
    """
    Ingest all supported files from source_dir into Qdrant.
    Tracks ingested files in MongoDB to avoid re-ingesting (if skip_existing=True).
    Returns {"ingested": [...], "skipped": [...], "errors": [...]}.
    """
    s = _get_settings()
    source_dir = Path(source_dir or os.environ.get("KNOWLEDGE_SOURCE_DIR", DEFAULT_KNOWLEDGE_DIR))
    collection_name = collection_name or s.qdrant_collection

    if not source_dir.exists():
        return {"ingested": [], "skipped": [], "errors": [f"Source directory does not exist: {source_dir}"]}

    qdrant = _get_qdrant_client()
    _ensure_collection(qdrant, collection_name)

    ingested_set = _get_ingested_set() if skip_existing else set()
    ingested: list[str] = []
    skipped: list[str] = []
    errors: list[str] = []

    files_to_process: list[Path] = []
    for ext in SUPPORTED_EXTENSIONS:
        files_to_process.extend(source_dir.glob(f"*{ext}"))

    for path in sorted(files_to_process):
        if not path.is_file():
            continue
        # Normalize key: relative path from source_dir for idempotency
        try:
            rel = path.relative_to(source_dir)
        except ValueError:
            rel = path
        file_key = str(rel).replace("\\", "/")

        if skip_existing and file_key in ingested_set:
            skipped.append(file_key)
            continue

        try:
            text = _extract_text(path)
        except Exception as e:
            errors.append(f"{file_key}: {e}")
            continue

        if not text.strip():
            skipped.append(f"{file_key} (empty)")
            continue

        chunks = _chunk_text(text)
        if not chunks:
            skipped.append(f"{file_key} (no chunks)")
            continue

        try:
            embeddings = _embed_texts(chunks)
        except Exception as e:
            errors.append(f"{file_key}: embed failed {e}")
            continue

        points = []
        for i, (chunk, vec) in enumerate(zip(chunks, embeddings)):
            point_id = str(uuid.uuid4())
            points.append(
                PointStruct(
                    id=point_id,
                    vector=vec,
                    payload={
                        "text": chunk,
                        "source": path.name,
                        "filename": path.name,
                        "file_key": file_key,
                        "chunk_index": i,
                    },
                )
            )

        try:
            qdrant.upsert(collection_name=collection_name, points=points)
        except Exception as e:
            errors.append(f"{file_key}: upsert failed {e}")
            continue

        _mark_ingested(file_key, str(path), path.name)
        ingested.append(file_key)

    return {"ingested": ingested, "skipped": skipped, "errors": errors}


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser(description="Ingest knowledge files into Qdrant; track in MongoDB to avoid duplicates.")
    ap.add_argument("--dir", type=Path, default=None, help="Source folder (default: rag_populator/knowledge_docs or KNOWLEDGE_SOURCE_DIR)")
    ap.add_argument("--collection", type=str, default=None, help="Qdrant collection name")
    ap.add_argument("--no-skip", action="store_true", help="Re-ingest all files (ignore ingested list)")
    args = ap.parse_args()

    result = ingest_folder(
        source_dir=args.dir,
        collection_name=args.collection,
        skip_existing=not args.no_skip,
    )
    print("Ingested:", result["ingested"])
    print("Skipped:", result["skipped"])
    if result["errors"]:
        print("Errors:", result["errors"])
    print(f"Done: {len(result['ingested'])} new, {len(result['skipped'])} skipped, {len(result['errors'])} errors.")


if __name__ == "__main__":
    main()
