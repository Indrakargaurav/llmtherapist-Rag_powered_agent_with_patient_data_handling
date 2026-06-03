from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import get_current_user
from app.db.sessions import append_messages, get_session
from app.models.schemas import ChatRequest, ChatResponse, RetrievedSnippet, UserMeResponse
from app.services.graph import run_workflow

router = APIRouter(prefix="/chat", tags=["chat"])


def _ingest_attachments(patient_id: str, patient_name: str, attachments: list) -> dict:
    """Ingest attached files into MongoDB via patient_tools. Requires patient_id and patient_name."""
    import sys
    from pathlib import Path
    _project_root = str(Path(__file__).resolve().parents[2].parent)  # llm-therapist/
    if _project_root not in sys.path:
        sys.path.insert(0, _project_root)
    try:
        from llmmcp.patient_tools import ingest_patient_files
    except ImportError:
        from patient_tools import ingest_patient_files  # type: ignore[no-redef]
    files = [{"filename": a.filename, "content_base64": a.content_base64} for a in attachments]
    return ingest_patient_files(patient_id, patient_name, files)


@router.post("", response_model=ChatResponse)
def chat_endpoint(
    payload: ChatRequest,
    current_user: UserMeResponse = Depends(get_current_user),
) -> ChatResponse:
    """Main chat endpoint. Requires auth. Uses current user's patient_id; conversation history when session_id/messages provided."""

    # Enforce: only use own patient_id
    patient_id = (payload.patient_id or "").strip() or current_user.patient_id
    if patient_id != current_user.patient_id:
        raise HTTPException(status_code=403, detail="You can only use your own patient data.")
    patient_name = (payload.patient_name or "").strip() or current_user.name

    if payload.attachments and len(payload.attachments) > 0:
        if not patient_id or not patient_name:
            raise HTTPException(
                status_code=400,
                detail="When attachments are sent, both patient_id and patient_name are required.",
            )
        _ingest_attachments(patient_id, patient_name, payload.attachments)

    # Build conversation history: from session or from request messages
    conversation_history: list[dict[str, str]] = []
    if payload.session_id:
        session = get_session(payload.session_id, current_user.patient_id)
        if session:
            conversation_history = [{"role": m["role"], "content": m["content"]} for m in session["messages"]]
    if payload.messages:
        conversation_history = [{"role": m.role, "content": m.content} for m in payload.messages]

    initial = {
        "user_query": payload.user_query,
        "patient_id": patient_id,
        "conversation_history": conversation_history,
    }
    if payload.attachments:
        initial["attachments"] = [
            {"filename": a.filename, "content_base64": a.content_base64}
            for a in payload.attachments
        ]

    try:
        state = run_workflow(initial)
    except Exception as exc:  # noqa: BLE001
        import traceback, logging
        logging.getLogger("app.api.routes_chat").error(f"Workflow failed: {exc}\n{traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    answer = state.get("final_answer") or ""

    # Persist to session if session_id provided
    session_id_out = None
    if payload.session_id and get_session(payload.session_id, current_user.patient_id):
        append_messages(
            payload.session_id,
            current_user.patient_id,
            [{"role": "user", "content": payload.user_query}, {"role": "assistant", "content": answer}],
        )
        session_id_out = payload.session_id

    rag_context = state.get("rag_context") or []
    retrieved_snippets = [
        RetrievedSnippet(
            id=str(item.get("id")),
            text=str(item.get("text", "")),
            metadata=item.get("metadata") or {},
            score=item.get("score"),
        )
        for item in rag_context
    ]

    return ChatResponse(
        answer=answer,
        patient_data=state.get("patient_data"),
        retrieved_snippets=retrieved_snippets,
        intent=state.get("intent"),
        safety_flags=state.get("safety_flags"),
        session_id=session_id_out,
    )

