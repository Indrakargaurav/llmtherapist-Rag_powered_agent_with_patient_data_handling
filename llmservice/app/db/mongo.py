from typing import Any

from pymongo import MongoClient

from app.config import get_settings

_mongo_client: MongoClient | None = None


def get_mongo_client() -> MongoClient:
    """Return a singleton MongoDB client."""

    global _mongo_client
    if _mongo_client is None:
        settings = get_settings()
        _mongo_client = MongoClient(settings.mongo_uri)
    return _mongo_client


def get_db() -> Any:
    """Return the configured MongoDB database handle (default DB name: llm-therapist).
    Collections: users, rag_ingested_files, patients, chat_sessions, patient_documents.
    """
    client = get_mongo_client()
    settings = get_settings()
    return client[settings.mongo_db_name]

