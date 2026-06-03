"""
Knowledge/RAG tool logic. Used by knowledgemcp.py (FastMCP server) and llmservice RAG Agent (in-process).
Uses Qdrant only with all-MiniLM-L6-v2 embeddings for both ingestion and retrieval.
"""
from __future__ import annotations
from dotenv import load_dotenv
import os

load_dotenv() 

import logging
import os
from typing import Any, Dict, List

QDRANT_URL = os.environ.get("QDRANT_URL", "").strip()
QDRANT_API_KEY = os.environ.get("QDRANT_API_KEY", "").strip()
QDRANT_COLLECTION = os.environ.get("QDRANT_COLLECTION", "medical_kb")
MINILM_MODEL = "sentence-transformers/all-MiniLM-L6-v2"  # 384 dims; used for both ingestion and retrieval

_qdrant_client = None
_minilm_model = None

logger = logging.getLogger(__name__)

def _get_qdrant_client():
    global _qdrant_client
    if _qdrant_client is None:
        from qdrant_client import QdrantClient
        logger.info(f"[RAG] Connecting to Qdrant at {QDRANT_URL}")
        _qdrant_client = QdrantClient(url=QDRANT_URL, api_key=QDRANT_API_KEY)
    return _qdrant_client

def _get_minilm_model():
    global _minilm_model
    if _minilm_model is None:
        from sentence_transformers import SentenceTransformer
        _minilm_model = SentenceTransformer(MINILM_MODEL)
    return _minilm_model

def _embed_query(query: str) -> List[float]:
    """Embed query using all-MiniLM-L6-v2 (same as knowledge_ingestor)."""
    model = _get_minilm_model()
    emb = model.encode(query, convert_to_numpy=True)
    return emb.tolist()

def semantic_search_kb(query: str, k: int = 5) -> List[Dict[str, Any]]:
    """Semantic search over the medical knowledge base using Qdrant."""
    logger.info("[RAG] Using Qdrant for search")
    client = _get_qdrant_client()
    vector = _embed_query(query)
    collection = QDRANT_COLLECTION
    try:
        hits = client.search(
            collection_name=collection,
            query_vector=vector,
            limit=k,
        )
    except Exception as e:
        # Collection may not exist yet (404) or be empty — return gracefully
        logger.warning(f"[RAG] Qdrant search failed (collection '{collection}' may not exist yet): {e}")
        return []
    chunks: List[Dict[str, Any]] = []
    for h in hits:
        payload = h.payload or {}
        text = payload.get("text") or payload.get("content") or ""
        chunks.append({
            "id": str(h.id),
            "text": text,
            "metadata": {k: v for k, v in payload.items() if k not in ("text", "content")},
            "score": h.score,
        })
    return chunks

def get_document_by_id(id: str) -> Dict[str, Any]:
    """Fetch a document by its id from the medical knowledge base."""
    client = _get_qdrant_client()
    collection = QDRANT_COLLECTION
    try:
        points = client.retrieve(
            collection_name=collection,
            ids=[id],
            with_payload=True,
        )
    except Exception as e:
        logger.error(f"[RAG] Error retrieving document {id}: {e}")
        return {}
    if not points:
        return {}
    p = points[0]
    payload = p.payload or {}
    text = payload.get("text") or payload.get("content") or ""
    return {
        "id": str(p.id),
        "text": text,
        "metadata": {k: v for k, v in payload.items() if k not in ("text", "content")},
    }
