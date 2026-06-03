"""Chat session routes: list, create, get. All require auth; sessions are scoped by patient_id."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_current_user
from app.db.sessions import create_session, delete_session, get_session, list_sessions
from app.models.schemas import ChatSessionDetail, ChatSessionSummary, CreateSessionRequest, UserMeResponse

router = APIRouter(prefix="/chat", tags=["chat-sessions"])


@router.get("/sessions", response_model=list[ChatSessionSummary])
def list_chat_sessions(current_user: UserMeResponse = Depends(get_current_user)):
    """List all chat sessions for the logged-in user (by patient_id)."""
    sessions = list_sessions(current_user.patient_id)
    return [ChatSessionSummary(**s) for s in sessions]


@router.post("/sessions", response_model=ChatSessionDetail)
def create_chat_session(
    payload: CreateSessionRequest | None = None,
    current_user: UserMeResponse = Depends(get_current_user),
):
    """Create a new chat session."""
    title = (payload.title if payload else "New chat") or "New chat"
    session = create_session(current_user.patient_id, title=title)
    return ChatSessionDetail(**session)


@router.get("/sessions/{session_id}", response_model=ChatSessionDetail)
def get_chat_session(
    session_id: str,
    current_user: UserMeResponse = Depends(get_current_user),
):
    """Get one chat session by id. Must belong to the logged-in user."""
    session = get_session(session_id, current_user.patient_id)
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    return ChatSessionDetail(**session)


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_chat_session(
    session_id: str,
    current_user: UserMeResponse = Depends(get_current_user),
):
    """Delete a chat session. Must belong to the logged-in user."""
    deleted = delete_session(session_id, current_user.patient_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
