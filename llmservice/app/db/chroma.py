from typing import Optional

import chromadb
from chromadb.api import ClientAPI

from app.config import get_settings

_chroma_client: Optional[ClientAPI] = None


def get_chroma_client() -> ClientAPI:
    """Return a singleton Chroma client using a local persistent store."""

    global _chroma_client
    if _chroma_client is None:
        settings = get_settings()
        _chroma_client = chromadb.PersistentClient(path=settings.chroma_persist_dir)
    return _chroma_client


def get_medical_kb_collection():
    """Return (and create if needed) the main medical knowledge base collection."""

    client = get_chroma_client()
    return client.get_or_create_collection(name="medical_kb")

