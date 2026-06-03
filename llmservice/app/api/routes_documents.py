"""Patient document upload and list: stored by patient_id, encrypted. Normal users only (not RAG)."""

import logging
import re
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response

from app.api.deps import get_current_user
from app.models.schemas import UserMeResponse
from app.db.patient_documents import store_document, list_documents, get_document_content

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/documents", tags=["documents"])

ALLOWED_EXTENSIONS = {
    ".pdf", ".docx", ".doc",
    ".jpg", ".jpeg", ".png", ".gif", ".webp",
    ".mp4", ".avi", ".mov", ".webm", ".mkv",
    ".mp3", ".wav", ".m4a", ".ogg", ".flac", ".mpeg",
    ".txt", ".md",
}
CONTENT_TYPE_MAP = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".doc": "application/msword",
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".png": "image/png", ".gif": "image/gif", ".webp": "image/webp",
    ".mp4": "video/mp4", ".avi": "video/avi",
    ".mov": "video/quicktime", ".webm": "video/webm", ".mkv": "video/x-matroska",
    ".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4",
    ".ogg": "audio/ogg", ".flac": "audio/flac", ".mpeg": "video/mpeg",
    ".txt": "text/plain", ".md": "text/markdown",
}
MAX_FILE_SIZE = 100 * 1024 * 1024  # 100 MB (videos can be large)


def _safe_filename(name: str) -> str:
    base = Path(name).name
    return re.sub(r"[^\w\s\-\.]", "_", base) or "file"


@router.post("/upload", summary="Upload my documents (stored by patient_id, encrypted)")
async def upload_my_documents(
    current_user: UserMeResponse = Depends(get_current_user),
    files: Optional[list[UploadFile]] = File(default=None, description="Documents to store under your account"),
) -> dict:
    """
    Normal user: upload documents. Stored encrypted by your patient_id; retrieval by patient_id only.
    """
    logger.info(f"[DOCUMENT UPLOAD] Received upload request from patient={current_user.patient_id}, files={files}")

    if not files:
        logger.warning("[DOCUMENT UPLOAD] No files provided in request")
        raise HTTPException(400, detail="No files provided")

    ids: list[str] = []
    errors: list[str] = []
    for uf in files:
        logger.info(f"[DOCUMENT UPLOAD] Processing file: {uf.filename}, content_type={uf.content_type}, size={uf.size}")
        ext = Path(uf.filename or "").suffix.lower()
        if ext and ext not in ALLOWED_EXTENSIONS:
            errors.append(f"{uf.filename}: unsupported extension '{ext}'")
            continue
        try:
            content = await uf.read()
        except Exception as e:
            errors.append(f"{uf.filename}: read failed — {e}")
            continue
        if not content:
            errors.append(f"{uf.filename}: file is empty")
            continue
        if len(content) > MAX_FILE_SIZE:
            errors.append(f"{uf.filename}: too large (max 100 MB)")
            continue
        filename = _safe_filename(uf.filename or "file") or "file"
        if ext and not filename.endswith(ext):
            filename += ext
        try:
            doc_id = store_document(
                current_user.patient_id,
                filename,
                content,
                content_type=uf.content_type or "",
            )
            ids.append(doc_id)
            logger.info(f"[DOCUMENT UPLOAD] ✓ Stored '{filename}' as {doc_id}")
        except Exception as e:
            logger.error(f"[DOCUMENT UPLOAD] ✗ Store failed for '{filename}': {e}")
            errors.append(f"{filename}: store failed — {e}")

    logger.info(f"[DOCUMENT UPLOAD] Done: {len(ids)} uploaded, {len(errors)} errors")
    return {"uploaded": ids, "errors": errors}


@router.get("", summary="List my documents")
def list_my_documents(
    current_user: UserMeResponse = Depends(get_current_user),
) -> dict:
    """List documents stored for the current user (by patient_id). No content returned."""
    docs = list_documents(current_user.patient_id)
    return {"documents": docs}


@router.get("/{document_id}/download", summary="Download a document (decrypted)")
def download_document(
    document_id: str,
    current_user: UserMeResponse = Depends(get_current_user),
) -> Response:
    """Retrieve and download one document; decrypted for the owning patient only."""
    result = get_document_content(current_user.patient_id, document_id)
    if not result:
        raise HTTPException(404, detail="Document not found")
    content, filename = result
    return Response(
        content=content,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
