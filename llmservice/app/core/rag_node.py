from __future__ import annotations
from dotenv import load_dotenv
import os

load_dotenv() 
import logging
import sys
from pathlib import Path
from typing import Any, Dict, List

from app.models.state import GraphState

logger = logging.getLogger(__name__)

# Add project root so llmmcp is importable
_project_root = str(Path(__file__).resolve().parents[2].parent)
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

# In-process tool calls
try:
    from llmmcp.knowledge_tools import semantic_search_kb as _semantic_search_kb
except ImportError:
    _semantic_search_kb = None


def _summarize_patient_data(patient_data: Dict[str, Any]) -> str:
    patient = patient_data.get("summary", {}).get("patient", {})
    latest_vitals = patient_data.get("summary", {}).get("latest_vitals", {})
    conditions = patient.get("conditions", [])
    demographics = patient.get("demographics", {})

    pieces: List[str] = []
    if demographics:
        age = demographics.get("age")
        sex = demographics.get("sex")
        parts = []
        if age is not None:
            parts.append(f"{age} years old")
        if sex:
            parts.append(sex)
        if parts:
            pieces.append("Patient is " + ", ".join(parts) + ".")
    if conditions:
        pieces.append("Known conditions: " + ", ".join(conditions) + ".")
    if latest_vitals:
        hr = latest_vitals.get("heart_rate")
        sbp = latest_vitals.get("systolic_bp")
        dbp = latest_vitals.get("diastolic_bp")
        spo2 = latest_vitals.get("spo2")
        vitals_pieces = []
        if hr is not None:
            vitals_pieces.append(f"HR {hr} bpm")
        if sbp is not None and dbp is not None:
            vitals_pieces.append(f"BP {sbp}/{dbp} mmHg")
        if spo2 is not None:
            vitals_pieces.append(f"SpO2 {spo2}%")
        if vitals_pieces:
            pieces.append("Latest vitals: " + ", ".join(vitals_pieces) + ".")

    return " ".join(pieces)


def rag_node(state: GraphState) -> GraphState:
    """
    RAG Agent: retrieve knowledge base chunks using knowledgemcp tools only.
    """
    if not state.get("needs_rag"):
        logger.info("[RAG] Skipped — not needed for this query")
        return state

    user_query = state.get("user_query", "")
    patient_data = state.get("patient_data")

    augmented_query = user_query
    if patient_data and isinstance(patient_data, dict) and "error" not in patient_data:
        augmented_query = (
            f"{user_query}\n\nPatient context: {_summarize_patient_data(patient_data)}"
        )

    if _semantic_search_kb is None:
        logger.warning("[RAG] llmmcp.knowledge_tools not available, returning empty")
        state["rag_context"] = []
        return state

    logger.info(f"[RAG] ═══ Searching knowledge base for: {augmented_query[:80]}")
    chunks = _semantic_search_kb(augmented_query, k=5)
    logger.info(f"[RAG] Retrieved {len(chunks)} chunks")
    # Normalize to existing format (list of dicts with id, text, metadata, score)
    rag_context: List[Dict[str, Any]] = [
        {
            "id": c.get("id"),
            "text": c.get("text", ""),
            "metadata": c.get("metadata", {}),
            "score": c.get("score"),
        }
        for c in chunks
    ]
    state["rag_context"] = rag_context
    return state
