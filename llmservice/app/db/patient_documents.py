"""Patient-scoped document storage: encrypted by patient_id, retrieved by patient_id (DB: llm-therapist)."""

import base64
import hashlib
import uuid
from datetime import datetime, timezone
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from bson.binary import Binary

from app.config import get_settings
from app.db.mongo import get_db

COLLECTION_PATIENT_DOCUMENTS = "patient_documents"

_db = None
_fernet: Fernet | None = None


def _get_fernet() -> Fernet:
    """Fernet instance for encrypt/decrypt. Key from DOCUMENT_ENCRYPTION_KEY or derived from JWT_SECRET."""
    global _fernet
    if _fernet is not None:
        return _fernet
    s = get_settings()
    raw = (s.document_encryption_key or "").strip()
    if raw:
        try:
            key = base64.urlsafe_b64encode(hashlib.sha256(raw.encode()).digest())
            _fernet = Fernet(key)
        except Exception:
            pass
    if _fernet is None:
        key = base64.urlsafe_b64encode(hashlib.sha256((s.jwt_secret or "default").encode()).digest())
        _fernet = Fernet(key)
    return _fernet


def _collection():
    global _db
    if _db is None:
        _db = get_db()
    return _db[COLLECTION_PATIENT_DOCUMENTS]


def encrypt_content(content: bytes) -> bytes:
    return _get_fernet().encrypt(content)


def decrypt_content(encrypted: bytes) -> bytes:
    try:
        return _get_fernet().decrypt(encrypted)
    except InvalidToken:
        raise ValueError("Decryption failed (wrong key or corrupted data)")


def store_document(patient_id: str, filename: str, content: bytes, content_type: str = "") -> str:
    """Store a document encrypted under patient_id. Returns document id."""
    col = _collection()
    doc_id = str(uuid.uuid4())
    encrypted = encrypt_content(content)
    col.insert_one({
        "document_id": doc_id,
        "patient_id": patient_id,
        "filename": filename,
        "content_encrypted": Binary(encrypted),
        "content_type": content_type or "",
        "uploaded_at": datetime.now(timezone.utc),
    })
    return doc_id


def list_documents(patient_id: str) -> list[dict[str, Any]]:
    """List document metadata for patient_id (no content)."""
    col = _collection()
    docs = list(col.find(
        {"patient_id": patient_id},
        {"_id": 0, "document_id": 1, "filename": 1, "content_type": 1, "uploaded_at": 1},
    ).sort("uploaded_at", -1))
    for d in docs:
        if d.get("uploaded_at"):
            d["uploaded_at"] = d["uploaded_at"].isoformat()
    return docs


def get_document_content(patient_id: str, document_id: str) -> tuple[bytes, str] | None:
    """Retrieve and decrypt document content for patient_id. Returns (content, filename) or None."""
    col = _collection()
    doc = col.find_one({"patient_id": patient_id, "document_id": document_id})
    if not doc or not doc.get("content_encrypted"):
        return None
    raw = bytes(doc["content_encrypted"])
    try:
        content = decrypt_content(raw)
    except ValueError:
        return None
    return (content, doc.get("filename", "file"))
