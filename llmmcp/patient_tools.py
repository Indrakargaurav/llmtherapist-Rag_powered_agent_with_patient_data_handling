"""
Patient/Mongo retriever tool logic. Used by patientmcp.py (FastMCP server) and llmservice Retriever Agent (in-process).
Includes application-level decryption of sensitive fields when ENCRYPTION_KEY is set.
"""
from __future__ import annotations

import base64
import hashlib
import io
import logging
import os
import tempfile
import zipfile
from datetime import datetime, timedelta
from typing import Any, Dict, List

from bson.binary import Binary
from cryptography.fernet import Fernet, InvalidToken
from pymongo import MongoClient

try:
    from llmmcp.crypto_utils import decrypt_patient_summary, decrypt_recent_vitals
except ImportError:
    from crypto_utils import decrypt_patient_summary, decrypt_recent_vitals

logger = logging.getLogger(__name__)

MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB_NAME = os.environ.get("MONGO_DB_NAME", "llm_therapist")

# ── Document encryption (same key derivation as llmservice/app/db/patient_documents.py) ──
_fernet: Fernet | None = None

def _get_doc_fernet() -> Fernet:
    global _fernet
    if _fernet is not None:
        return _fernet
    raw = os.environ.get("DOCUMENT_ENCRYPTION_KEY", "").strip() or os.environ.get("JWT_SECRET", "change-me-in-production-use-long-secret")
    key = base64.urlsafe_b64encode(hashlib.sha256(raw.encode()).digest())
    _fernet = Fernet(key)
    return _fernet


# ── Lazy Whisper model ──
_whisper_model = None

def _get_whisper():
    global _whisper_model
    if _whisper_model is None:
        import whisper  # type: ignore
        _whisper_model = whisper.load_model("base")
    return _whisper_model


# ── Document processors ──
_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
_VIDEO_EXTENSIONS = {".mp4", ".avi", ".mov", ".webm", ".mkv", ".mpeg"}
_AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".ogg", ".flac"}


def _strip_control_chars(text: str) -> str:
    """Remove only null bytes and non-printable control chars. No other filtering."""
    import re
    text = text.replace("\x00", "")
    return re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)


def _pdf_to_images(content: bytes) -> List[Dict[str, str]]:
    """Render every PDF page as a PNG image and return base64-encoded image dicts."""
    import fitz  # pymupdf
    doc = fitz.open(stream=content, filetype="pdf")
    pages = []
    for page in doc:
        pix = page.get_pixmap(dpi=150)
        png_bytes = pix.tobytes("png")
        b64 = base64.b64encode(png_bytes).decode("utf-8")
        pages.append({"mime_type": "image/png", "content_base64": b64})
    doc.close()
    return pages


def _extract_docx_text(content: bytes) -> str:
    """Extract raw paragraph text from a DOCX file."""
    from docx import Document as DocxDocument  # type: ignore
    doc = DocxDocument(io.BytesIO(content))
    return _strip_control_chars("\n".join(p.text for p in doc.paragraphs if p.text.strip()))


def _transcribe_video(content: bytes, ext: str) -> str:
    suffix = ext if ext.startswith(".") else f".{ext}"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(content)
        tmp_path = tmp.name
    try:
        model = _get_whisper()
        result = model.transcribe(tmp_path)
        return result.get("text", "")
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass

_client: MongoClient | None = None


def _get_db():
    global _client
    if _client is None:
        _client = MongoClient(MONGO_URI)
    return _client[MONGO_DB_NAME]


def get_patient_summary(patient_id: str) -> Dict[str, Any]:
    """Get basic patient demographics, conditions, and latest vitals. Decrypts if ENCRYPTION_KEY is set."""
    db = _get_db()
    patient = db["patients"].find_one({"patient_id": patient_id}) or {}
    latest_vital = (
        db["vitals"]
        .find({"patient_id": patient_id})
        .sort("timestamp", -1)
        .limit(1)
    )
    latest = next(iter(latest_vital), None)
    raw = {
        "patient": {
            "patient_id": patient.get("patient_id"),
            "demographics": patient.get("demographics", {}),
            "conditions": patient.get("conditions", []),
        },
        "latest_vitals": latest,
    }
    return decrypt_patient_summary(raw)


def get_recent_vitals(patient_id: str, window_hours: int = 6) -> Dict[str, Any]:
    """Get a time-windowed series of vitals for a patient. Decrypts if ENCRYPTION_KEY is set."""
    db = _get_db()
    now = datetime.utcnow()
    start = now - timedelta(hours=window_hours)
    cursor = (
        db["vitals"]
        .find(
            {
                "patient_id": patient_id,
                "timestamp": {"$gte": start, "$lte": now},
            }
        )
        .sort("timestamp", 1)
    )
    records = list(cursor)
    raw = {
        "window_hours": window_hours,
        "count": len(records),
        "records": records,
    }
    return decrypt_recent_vitals(raw)


def get_patient_documents(patient_id: str) -> Dict[str, Any]:
    """Fetch metadata of all documents uploaded by a patient (from patient_documents collection)."""
    db = _get_db()
    cursor = db["patient_documents"].find(
        {"patient_id": patient_id},
        {"_id": 0, "document_id": 1, "filename": 1, "content_type": 1, "uploaded_at": 1},
    ).sort("uploaded_at", -1)
    docs = []
    for d in cursor:
        if "uploaded_at" in d and hasattr(d["uploaded_at"], "isoformat"):
            d["uploaded_at"] = d["uploaded_at"].isoformat()
        docs.append(d)
    return {"count": len(docs), "documents": docs}


def get_patient_document_contents(patient_id: str) -> Dict[str, Any]:
    """
    Fetch, decrypt, and process all documents for a patient.
    - PDFs/DOCX/TXT: text extracted and returned for LLM context
    - Images: base64-encoded for vision model
    - Videos: audio transcribed with local Whisper
    """
    db = _get_db()
    fernet = _get_doc_fernet()
    cursor = db["patient_documents"].find(
        {"patient_id": patient_id},
        {"_id": 0, "document_id": 1, "filename": 1, "content_type": 1, "content_encrypted": 1},
    ).sort("uploaded_at", -1)

    text_documents: List[Dict[str, str]] = []
    images: List[Dict[str, str]] = []
    transcripts: List[Dict[str, str]] = []

    for doc in cursor:
        filename = doc.get("filename", "unnamed")
        content_type = doc.get("content_type", "")
        raw_encrypted = doc.get("content_encrypted")
        if not raw_encrypted:
            continue

        try:
            content = fernet.decrypt(bytes(raw_encrypted))
        except (InvalidToken, Exception) as e:
            logger.warning(f"[PATIENT DOCS] Could not decrypt {filename}: {e}")
            continue

        ext = ("." + filename.lower().rsplit(".", 1)[-1]) if "." in filename else ""

        try:
            if ext == ".pdf":
                # Render each page as an image — model reads it visually, no text extraction
                page_images = _pdf_to_images(content)
                for i, img in enumerate(page_images):
                    images.append({
                        "filename": f"{filename} (page {i + 1})",
                        "content_base64": img["content_base64"],
                        "mime_type": "image/png",
                    })
                logger.info(f"[PATIENT DOCS] Rendered {len(page_images)} page(s) from PDF: {filename}")

            elif ext in (".docx", ".doc"):
                # Extract raw paragraph text — no filtering beyond null/control chars
                text = _extract_docx_text(content)
                if text.strip():
                    text_documents.append({"filename": filename, "text": text})
                    logger.info(f"[PATIENT DOCS] Extracted {len(text)} chars from DOCX: {filename}")

            elif ext in (".txt", ".md"):
                # Send content exactly as uploaded
                text = _strip_control_chars(content.decode("utf-8", errors="ignore"))
                if text.strip():
                    text_documents.append({"filename": filename, "text": text})

            elif ext in _IMAGE_EXTENSIONS:
                mime = content_type or f"image/{ext.lstrip('.')}"
                b64 = base64.b64encode(content).decode("utf-8")
                images.append({"filename": filename, "content_base64": b64, "mime_type": mime})

            elif ext in _VIDEO_EXTENSIONS or ext in _AUDIO_EXTENSIONS:
                transcript = _transcribe_video(content, ext)
                if transcript.strip():
                    transcripts.append({"filename": filename, "transcript": transcript})
                    logger.info(f"[PATIENT DOCS] Transcribed {len(transcript)} chars from audio/video: {filename}")

        except Exception as e:
            logger.warning(f"[PATIENT DOCS] Could not process {filename}: {e}")

    return {
        "text_documents": text_documents,
        "images": images,
        "transcripts": transcripts,
    }


def _expand_files(files: List[Dict[str, Any]]) -> List[tuple[str, bytes]]:
    """Decode base64 files; expand zip archives into individual (filename, content) entries."""
    result: List[tuple[str, bytes]] = []
    for item in files:
        filename = (item.get("filename") or "").strip() or "unnamed"
        raw_b64 = item.get("content_base64") or ""
        try:
            content = base64.b64decode(raw_b64, validate=True)
        except Exception:
            continue
        if filename.lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(content), "r") as zf:
                    for name in zf.namelist():
                        if name.endswith("/"):
                            continue
                        result.append((name, zf.read(name)))
            except Exception:
                result.append((filename, content))
        else:
            result.append((filename, content))
    return result


def ingest_patient_files(
    patient_id: str,
    patient_name: str,
    files: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Ingest files (and zip archives) into MongoDB for a patient.
    Requires patient_id and patient_name for every file/patient record.
    Stores each file in collection 'patient_files' with patient_id, patient_name, filename, content, uploaded_at.
    """
    patient_id = (patient_id or "").strip()
    patient_name = (patient_name or "").strip()
    if not patient_id or not patient_name:
        return {
            "ok": False,
            "error": "patient_id and patient_name are required for file ingestion",
            "ingested": 0,
        }
    if not files:
        return {"ok": True, "ingested": 0, "patient_id": patient_id, "patient_name": patient_name, "filenames": []}

    expanded = _expand_files(files)
    db = _get_db()
    coll = db["patient_files"]
    now = datetime.utcnow()
    inserted: List[str] = []
    for filename, content in expanded:
        doc = {
            "patient_id": patient_id,
            "patient_name": patient_name,
            "filename": filename,
            "content": Binary(content),
            "size": len(content),
            "uploaded_at": now,
        }
        coll.insert_one(doc)
        inserted.append(filename)
    return {
        "ok": True,
        "ingested": len(inserted),
        "patient_id": patient_id,
        "patient_name": patient_name,
        "filenames": inserted,
    }
