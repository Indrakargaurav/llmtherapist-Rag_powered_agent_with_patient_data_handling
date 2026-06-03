"""Admin-only routes: upload files to RAG knowledge base; list ingested files."""

import re
import uuid
from pathlib import Path

from bson.binary import Binary
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from app.api.deps import get_current_admin_user
from app.models.schemas import UserMeResponse
from app.db.mongo import get_db

# Same collection as knowledge_ingestor (DB: llm-therapist)
RAG_INGESTED_FILES = "rag_ingested_files"
UPLOAD_DIR = Path(__file__).resolve().parents[2] / "rag_populator" / "uploaded"
ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md"}

router = APIRouter(prefix="/admin", tags=["admin"])


def _safe_filename(name: str) -> str:
    """Keep only safe characters for a single filename (no path)."""
    base = Path(name).name
    return re.sub(r"[^\w\s\-\.]", "_", base) or "file"


@router.post("/upload", summary="Upload PDF/TXT/MD to RAG (admin only)")
async def upload_to_rag(
    current_user: UserMeResponse = Depends(get_current_admin_user),
    files: list[UploadFile] = File(..., description="PDF, TXT, or MD files"),
) -> dict:
    """
    Accept one or more files, write to upload dir, run the knowledge ingestor (Qdrant + rag_ingested_files),
    then store each file's content in rag_ingested_files (DB: llm-therapist).
    """
    if not files:
        raise HTTPException(400, detail="No files provided")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    saved: list[str] = []
    uploaded_with_content: list[tuple[str, str, bytes]] = []  # (disk_filename, original_filename, content)
    errors: list[str] = []

    for uf in files:
        ext = Path(uf.filename or "").suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            errors.append(f"{uf.filename}: unsupported type (use .pdf, .txt, .md)")
            continue
        try:
            content = await uf.read()
        except Exception as e:
            errors.append(f"{uf.filename}: read failed — {e}")
            continue
        original_filename = _safe_filename(uf.filename or "file") or "file"
        if not original_filename.endswith(ext):
            original_filename += ext
        disk_filename = f"{uuid.uuid4().hex[:8]}_{original_filename}"

        out_path = UPLOAD_DIR / disk_filename
        try:
            out_path.write_bytes(content)
        except Exception as e:
            errors.append(f"{original_filename}: write to disk failed — {e}")
            continue
        saved.append(original_filename)
        uploaded_with_content.append((disk_filename, original_filename, content))

    if not saved:
        return {"ingested": [], "skipped": [], "errors": errors, "message": "No files could be processed."}

    # Run the knowledge ingestor on the upload directory (populates Qdrant + rag_ingested_files)
    try:
        import sys
        _llmservice_root = Path(__file__).resolve().parents[2]
        if str(_llmservice_root) not in sys.path:
            sys.path.insert(0, str(_llmservice_root))
        from rag_populator.knowledge_ingestor import ingest_folder
        result = ingest_folder(source_dir=UPLOAD_DIR, skip_existing=True)
    except Exception as e:
        result = {"ingested": [], "skipped": [], "errors": [str(e)]}

    # Store file content in rag_ingested_files (same DB: llm-therapist) for each ingested file
    col = get_db()[RAG_INGESTED_FILES]
    for disk_filename, _original, content in uploaded_with_content:
        col.update_one(
            {"file_key": disk_filename},
            {"$set": {"content": Binary(content)}},
        )

    return {
        "uploaded": saved,
        "ingested": result.get("ingested", []),
        "skipped": result.get("skipped", []),
        "errors": result.get("errors", []) + errors,
    }


@router.get("/ingested-files", summary="List files ingested into RAG (admin only)")
def list_ingested_files(
    current_user: UserMeResponse = Depends(get_current_admin_user),
) -> dict:
    """Return array of files that were run and stored in Qdrant (from rag_ingested_files in llm-therapist DB)."""
    col = get_db()[RAG_INGESTED_FILES]
    docs = list(col.find({}, {"_id": 0, "file_key": 1, "filename": 1, "ingested_at": 1}).sort("ingested_at", -1))
    for d in docs:
        if d.get("ingested_at"):
            d["ingested_at"] = d["ingested_at"].isoformat()
    return {"files": docs}
