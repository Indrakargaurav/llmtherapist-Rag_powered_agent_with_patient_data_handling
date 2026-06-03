from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class AttachmentPayload(BaseModel):
    """Single file attachment (base64)."""

    filename: str
    content_base64: str


class ChatMessage(BaseModel):
    role: str = Field(..., description="user or assistant")
    content: str = Field(default="")


class ChatRequest(BaseModel):
    user_query: str = Field(..., description="Current user message.")
    patient_id: Optional[str] = Field(
        default=None, description="Optional patient identifier for personalization."
    )
    patient_name: Optional[str] = Field(
        default=None,
        description="Patient name. Required when attachments are present (with patient_id).",
    )
    session_id: Optional[str] = Field(
        default=None,
        description="Chat session id; when provided, messages are stored and conversation_history is used.",
    )
    messages: Optional[List[ChatMessage]] = Field(
        default=None,
        description="Previous messages in this chat (for context). Like ChatGPT.",
    )
    attachments: Optional[List[AttachmentPayload]] = Field(
        default=None,
        description="Optional file or zip attachments (base64). When present, patient_id and patient_name are required.",
    )


class RetrievedSnippet(BaseModel):
    id: str
    text: str
    metadata: Dict[str, Any]
    score: Optional[float] = None


class ChatResponse(BaseModel):
    answer: str
    patient_data: Optional[Dict[str, Any]] = None
    retrieved_snippets: List[RetrievedSnippet] = []
    intent: Optional[str] = None
    safety_flags: Optional[Dict[str, Any]] = None
    session_id: Optional[str] = None


class ChatSessionSummary(BaseModel):
    id: str
    title: str
    updated_at: str


class ChatSessionDetail(BaseModel):
    id: str
    title: str
    messages: List[ChatMessage]
    created_at: str
    updated_at: str


class CreateSessionRequest(BaseModel):
    title: Optional[str] = Field(default="New chat", max_length=200)


class PatientInfo(BaseModel):
    patient_id: str
    demographics: Dict[str, Any] = {}
    conditions: list[str] = []


# --- Auth schemas ---


class SignupRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    email: str = Field(..., min_length=1)
    password: str = Field(..., min_length=6)


class LoginRequest(BaseModel):
    email: str = Field(...)
    password: str = Field(...)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    name: str
    email: str
    patient_id: str


class ForgotPasswordRequest(BaseModel):
    email: str = Field(...)


class ResetPasswordRequest(BaseModel):
    email: str = Field(...)
    code: str = Field(..., min_length=4, max_length=10)
    new_password: str = Field(..., min_length=6)


class ResetPasswordWithTokenRequest(BaseModel):
    """Reset password using the link token (no email needed)."""
    token: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=6)


class UserMeResponse(BaseModel):
    name: str
    email: str
    patient_id: str


class DocumentSummary(BaseModel):
    """Metadata for a patient document (no content)."""
    document_id: str
    filename: str
    content_type: str = ""
    uploaded_at: str = ""

