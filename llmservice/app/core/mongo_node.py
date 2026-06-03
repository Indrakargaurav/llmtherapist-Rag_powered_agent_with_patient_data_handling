from __future__ import annotations

import logging
from typing import Any, Dict

from app.models.state import GraphState

logger = logging.getLogger(__name__)

# Add project root (parent directory of llmservice) to sys.path so llmmcp is importable
import sys
from pathlib import Path
_project_root = str(Path(__file__).resolve().parents[2].parent)  # llm-therapist/
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

# In-process tool calls (same logic as patientmcp.py)
try:
    from llmmcp.patient_tools import get_patient_summary as _get_patient_summary
    from llmmcp.patient_tools import get_recent_vitals as _get_recent_vitals
    from llmmcp.patient_tools import get_patient_documents as _get_patient_documents
    from llmmcp.patient_tools import get_patient_document_contents as _get_patient_document_contents
except ImportError:
    _get_patient_summary = None
    _get_recent_vitals = None
    _get_patient_documents = None
    _get_patient_document_contents = None


def mongo_data_node(state: GraphState) -> GraphState:
    """
    Retriever Agent: fetch patient data using patientmcp tools only.
    """
    if not state.get("needs_patient_data"):
        logger.info("[PATIENT DATA] Skipped — not needed for this query")
        return state

    patient_id = state.get("patient_id")
    if not patient_id:
        logger.warning("[PATIENT DATA] Skipped — no patient_id")
        return state

    if _get_patient_summary is None or _get_recent_vitals is None:
        logger.error("[PATIENT DATA] llmmcp.patient_tools not available")
        state["patient_data"] = {"error": "llmmcp.patient_tools not available"}
        return state

    logger.info(f"[PATIENT DATA] ═══ Fetching patient data for patient_id={patient_id}")
    summary = _get_patient_summary(patient_id)
    recent_vitals = _get_recent_vitals(patient_id, window_hours=24)

    # Log summary content
    patient_info = summary.get("patient", {})
    demographics = patient_info.get("demographics", {})
    conditions = patient_info.get("conditions", [])
    logger.info(f"[PATIENT DATA] Summary — name={demographics.get('name', 'N/A')}, age={demographics.get('age', 'N/A')}, conditions={conditions}")
    vitals_count = recent_vitals.get("count", 0)
    logger.info(f"[PATIENT DATA] Vitals — {vitals_count} records in last 24h")
    if vitals_count > 0:
        latest = (recent_vitals.get("records") or [{}])[-1]
        logger.info(f"[PATIENT DATA] Latest vital: BP={latest.get('blood_pressure', 'N/A')}, HR={latest.get('heart_rate', 'N/A')}, SpO2={latest.get('spo2', 'N/A')}, Temp={latest.get('temperature', 'N/A')}")

    patient_data: Dict[str, Any] = {
        "summary": summary,
        "latest_vitals": recent_vitals,
    }

    if _get_patient_documents is not None:
        try:
            documents = _get_patient_documents(patient_id)
            patient_data["uploaded_documents"] = documents
            doc_count = documents.get("count", 0)
            logger.info(f"[PATIENT DATA] Uploaded documents — {doc_count} total")
            for d in documents.get("documents", []):
                logger.info(f"[PATIENT DATA]   • {d.get('filename', 'unnamed')} ({d.get('content_type', '')}) uploaded_at={d.get('uploaded_at', '')}")
        except Exception as e:
            logger.warning(f"[PATIENT DATA] Could not fetch patient document metadata: {e}")

    if _get_patient_document_contents is not None:
        try:
            logger.info(f"[PATIENT DATA] Extracting document contents for patient_id={patient_id}")
            doc_contents = _get_patient_document_contents(patient_id)
            patient_data["document_contents"] = doc_contents

            text_docs = doc_contents.get("text_documents", [])
            images = doc_contents.get("images", [])
            transcripts = doc_contents.get("transcripts", [])
            logger.info(f"[PATIENT DATA] Extracted: {len(text_docs)} text docs, {len(images)} images, {len(transcripts)} video transcripts")

            for td in text_docs:
                preview = td.get("text", "")[:300].replace("\n", " ")
                logger.info(f"[PATIENT DATA] [TEXT DOC] {td['filename']} — preview: {preview!r}")

            for img in images:
                logger.info(f"[PATIENT DATA] [IMAGE] {img['filename']} ({img.get('mime_type', '')}) — {len(img.get('content_base64', ''))} base64 chars")

            for tr in transcripts:
                preview = tr.get("transcript", "")[:300].replace("\n", " ")
                logger.info(f"[PATIENT DATA] [TRANSCRIPT] {tr['filename']} — preview: {preview!r}")

        except Exception as e:
            logger.warning(f"[PATIENT DATA] Could not extract document contents: {e}")

    state["patient_data"] = patient_data
    logger.info(f"[PATIENT DATA] ═══ Done — patient data assembled and stored in state")
    return state
