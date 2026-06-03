from typing import Any, Dict, List, Optional, TypedDict


class GraphState(TypedDict, total=False):
    """Shared LangGraph state for the LLM-Therapist workflow."""

    user_query: str
    patient_id: Optional[str]
    conversation_history: Optional[List[Dict[str, str]]]  # [{role, content}, ...] for context
    attachments: Optional[List[Dict[str, Any]]]  # [{filename, content_base64}, ...]
    patient_data: Optional[Dict[str, Any]]
    rag_context: Optional[List[Dict[str, Any]]]
    final_answer: Optional[str]
    intent: Optional[str]
    needs_patient_data: bool
    needs_rag: bool
    safety_flags: Optional[Dict[str, Any]]

