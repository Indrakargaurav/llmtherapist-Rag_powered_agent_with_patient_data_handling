"""MongoDB access for chat sessions (per user/patient_id)."""

import uuid
from datetime import datetime, timezone
from typing import Any, List

from app.db.mongo import get_db

COLLECTION_SESSIONS = "chat_sessions"


def _sessions_collection():
    return get_db()[COLLECTION_SESSIONS]


def create_session(patient_id: str, title: str = "New chat") -> dict[str, Any]:
    col = _sessions_collection()
    session_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    doc = {
        "session_id": session_id,
        "patient_id": patient_id,
        "title": title.strip() or "New chat",
        "messages": [],
        "created_at": now,
        "updated_at": now,
    }
    col.insert_one(doc)
    return {
        "id": session_id,
        "title": doc["title"],
        "messages": [],
        "created_at": doc["created_at"].isoformat(),
        "updated_at": doc["updated_at"].isoformat(),
    }


def list_sessions(patient_id: str) -> List[dict[str, Any]]:
    col = _sessions_collection()
    cursor = col.find(
        {"patient_id": patient_id},
        {"_id": 0, "session_id": 1, "title": 1, "updated_at": 1},
    ).sort("updated_at", -1)
    return [
        {"id": d["session_id"], "title": d["title"], "updated_at": d["updated_at"].isoformat()}
        for d in cursor
    ]


def get_session(session_id: str, patient_id: str) -> dict[str, Any] | None:
    col = _sessions_collection()
    doc = col.find_one({"session_id": session_id, "patient_id": patient_id})
    if not doc:
        return None
    return {
        "id": doc["session_id"],
        "title": doc["title"],
        "messages": [{"role": m["role"], "content": m["content"]} for m in doc.get("messages", [])],
        "created_at": doc["created_at"].isoformat(),
        "updated_at": doc["updated_at"].isoformat(),
    }


def append_messages(
    session_id: str, patient_id: str, new_messages: List[dict[str, str]]
) -> bool:
    """Append messages to session. Verifies patient_id. Returns True if updated."""
    col = _sessions_collection()
    now = datetime.now(timezone.utc)
    result = col.update_one(
        {"session_id": session_id, "patient_id": patient_id},
        {
            "$push": {"messages": {"$each": new_messages}},
            "$set": {"updated_at": now},
        },
    )
    return result.modified_count > 0


def get_session_messages(session_id: str, patient_id: str) -> List[dict[str, str]] | None:
    doc = get_session(session_id, patient_id)
    return doc["messages"] if doc else None


def delete_session(session_id: str, patient_id: str) -> bool:
    """Delete a session by id. Verifies patient_id ownership. Returns True if deleted."""
    col = _sessions_collection()
    result = col.delete_one({"session_id": session_id, "patient_id": patient_id})
    return result.deleted_count > 0

