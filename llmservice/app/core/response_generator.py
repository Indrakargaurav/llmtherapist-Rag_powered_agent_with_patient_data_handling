from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List

from openai import OpenAI

from app.config import get_settings
from app.models.state import GraphState

logger = logging.getLogger(__name__)


SYSTEM_PROMPT = """
You are LLM‑Therapist, a careful, empathetic behavioral health assistant.

CRITICAL SAFETY RULES:
- You are NOT a doctor and must never present yourself as one.
- You provide general educational and supportive information only.
- You must NOT give diagnoses, prescribe medications, or suggest specific medication changes.
- Always encourage the user to consult licensed healthcare professionals for medical or mental health decisions.
- If there are signs of self-harm, suicidal thoughts, or medical emergencies, you MUST:
  - Respond with empathy and validation.
  - Urge the user to contact local emergency services or a crisis hotline immediately.
  - Avoid providing detailed methods of self-harm.
"""


_IMAGE_MIME_MAP = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".png": "image/png", ".gif": "image/gif", ".webp": "image/webp",
}


def _safe_json(obj: Any) -> str:
    """Serialize obj to a clean JSON string, converting non-serializable values to strings."""
    def default(o: Any) -> Any:
        return str(o)
    try:
        return json.dumps(obj, default=default, ensure_ascii=False, indent=2)
    except Exception:
        return str(obj)


def _sanitize_text(text: str) -> str:
    """Strip null bytes and non-printable control chars from text before sending to LLM."""
    text = text.replace("\x00", "")
    return re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)


def _format_patient_context(patient_data: Dict[str, Any] | None) -> str:
    if not patient_data:
        return "No patient-specific data was retrieved."

    summary = patient_data.get("summary", {})
    lines: List[str] = [f"Patient summary:\n{_safe_json(summary)}"]

    vitals = patient_data.get("latest_vitals")
    if vitals:
        lines.append(f"\nRecent vitals (last 24h):\n{_safe_json(vitals)}")

    docs = patient_data.get("uploaded_documents")
    if docs and docs.get("count", 0) > 0:
        lines.append(f"\nUploaded documents ({docs['count']} total):")
        for d in docs.get("documents", []):
            lines.append(f"  - {d.get('filename', 'unknown')} ({d.get('content_type', '')}) uploaded {d.get('uploaded_at', '')}")

    # Extracted text from PDF/DOCX/TXT documents
    doc_contents = patient_data.get("document_contents", {})
    text_docs = doc_contents.get("text_documents", [])
    if text_docs:
        lines.append("\n── Document Contents ──")
        for td in text_docs:
            clean_text = _sanitize_text(td.get("text", ""))
            lines.append(f"\n[Document: {td['filename']}]\n{clean_text}")

    # Video transcripts
    transcripts = doc_contents.get("transcripts", [])
    if transcripts:
        lines.append("\n── Video Transcripts ──")
        for tr in transcripts:
            clean_transcript = _sanitize_text(tr.get("transcript", ""))
            lines.append(f"\n[Transcript from: {tr['filename']}]\n{clean_transcript}")

    return "\n".join(lines)


def _collect_stored_images(patient_data: Dict[str, Any] | None) -> List[Dict]:
    """Return vision-formatted image dicts from patient_documents (stored/uploaded images)."""
    if not patient_data:
        return []
    doc_contents = patient_data.get("document_contents", {})
    parts = []
    for img in doc_contents.get("images", []):
        mime = img.get("mime_type", "image/jpeg")
        b64 = img.get("content_base64", "")
        if b64:
            parts.append({
                "type": "image_url",
                "image_url": {"url": f"data:{mime};base64,{b64}"},
            })
    return parts


def _format_rag_context(rag_context: List[Dict[str, Any]] | None) -> str:
    if not rag_context:
        return "No external knowledge base passages were retrieved."

    lines: List[str] = []
    for idx, item in enumerate(rag_context, start=1):
        meta = item.get("metadata", {})
        source = meta.get("source", "unknown_source")
        topic = meta.get("topic", "general")
        lines.append(
            f"[Snippet {idx}] source={source}, topic={topic}\n{item.get('text', '')}"
        )
    return "\n\n".join(lines)


def _safety_pre_override(user_query: str, safety_flags: Dict[str, Any] | None) -> str | None:
    if safety_flags and safety_flags.get("suicidal_ideation"):
        return (
            "I'm really glad you reached out, and I'm so sorry you're feeling this way. "
            "Your life matters deeply, and you don't have to go through this alone.\n\n"
            "**Please reach out for help right now. You are not alone.**\n\n"
            "---\n\n"
            "### 🆘 Emergency Services\n"
            "- **Police / Ambulance:** **112** (India, international GSM) | **911** (US/Canada) | **999** (UK)\n"
            "- **National Emergency (India):** **112**\n\n"
            "### 📞 Suicide & Mental Health Crisis Helplines\n\n"
            "**India**\n"
            "- **iCall (TISS):** 9152987821\n"
            "- **Vandrevala Foundation:** 1860-2662-345 *(24×7, free)*\n"
            "- **AASRA:** 9820466627 *(24×7)*\n"
            "- **Snehi:** 044-24640050\n"
            "- **Fortis Stress Helpline:** 8376804102\n\n"
            "**International**\n"
            "- **USA — 988 Suicide & Crisis Lifeline:** **988** *(call or text)*\n"
            "- **UK — Samaritans:** **116 123** *(free, 24×7)*\n"
            "- **Australia — Lifeline:** **13 11 14**\n"
            "- **Canada — Crisis Services:** **1-833-456-4566**\n\n"
            "---\n\n"
            "If you are in immediate danger, please call **112** or go to your nearest emergency room right now.\n\n"
            "I'm here to listen and support you. Please talk to someone — a friend, a family member, "
            "or a counsellor. You deserve care and you deserve to feel better."
        )
    return None


def response_generator_node(state: GraphState) -> GraphState:
    """
    Final LLM call that generates a disclaimer-heavy, empathetic response.
    """

    settings = get_settings()
    user_query = state.get("user_query", "")
    conversation_history = state.get("conversation_history") or []
    patient_data = state.get("patient_data")
    rag_context = state.get("rag_context")
    safety_flags = state.get("safety_flags")

    pre_override = _safety_pre_override(user_query, safety_flags)
    if pre_override is not None:
        state["final_answer"] = pre_override
        return state

    client = OpenAI(
        api_key=settings.openai_api_key,
        base_url=settings.openai_api_base,
    )

    context_block = (
        "CONTEXT FOR YOUR RESPONSE (do not quote verbatim unless helpful):\n\n"
        f"PATIENT CONTEXT:\n{_format_patient_context(patient_data)}\n\n"
        f"KNOWLEDGE BASE SNIPPETS:\n{_format_rag_context(rag_context)}\n\n"
        "When you answer, you MUST:\n"
        "- Be empathetic and non-judgmental.\n"
        "- State clearly that you are not a doctor and this is not medical advice.\n"
        "- Encourage consultation with licensed professionals.\n"
        "- Avoid diagnostic labels and medication advice.\n"
        "- If the situation sounds urgent or life-threatening, urge immediate contact with emergency services.\n"
    )

    # Build messages: system, then conversation history (if any), then context block, then latest user turn
    messages: List[Dict] = [{"role": "system", "content": SYSTEM_PROMPT.strip()}]
    for msg in conversation_history:
        role = msg.get("role") or "user"
        content = msg.get("content") or ""
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content})
    messages.append({"role": "system", "content": context_block})

    # Build the last user message — include inline images for vision model
    # 1. Images attached directly in this chat message
    attachments = state.get("attachments") or []
    image_parts: List[Dict] = []
    for att in attachments:
        filename = (att.get("filename") or "").lower()
        ext = "." + filename.rsplit(".", 1)[-1] if "." in filename else ""
        mime = _IMAGE_MIME_MAP.get(ext)
        if mime and att.get("content_base64"):
            image_parts.append({
                "type": "image_url",
                "image_url": {"url": f"data:{mime};base64,{att['content_base64']}"},
            })

    # 2. Stored images from patient_documents (uploaded via My Reports or past chat)
    stored_image_parts = _collect_stored_images(patient_data)
    image_parts.extend(stored_image_parts)

    if image_parts:
        user_content: List[Dict] = [{"type": "text", "text": user_query or "Please review the attached image(s)."}]
        user_content.extend(image_parts)
        messages.append({"role": "user", "content": user_content})
        logger.info(f"[RESPONSE GEN] Passing {len(image_parts)} image(s) to VL model ({len(stored_image_parts)} from stored docs)")
    else:
        messages.append({"role": "user", "content": user_query})

    logger.info(f"[RESPONSE GEN] ═══ Calling {settings.openai_model} via {settings.openai_api_base}")
    logger.info(f"[RESPONSE GEN] Patient data: {'yes' if patient_data else 'no'} | RAG context: {len(rag_context) if rag_context else 0} snippets")
    logger.info(f"[RESPONSE GEN] Context block preview (first 800 chars):\n{context_block[:800]}")
    if rag_context:
        for i, snippet in enumerate(rag_context, 1):
            preview = (snippet.get("text") or "")[:200].replace("\n", " ")
            logger.info(f"[RESPONSE GEN] [RAG snippet {i}] source={snippet.get('metadata', {}).get('source', '?')} — {preview!r}")

    response = client.chat.completions.create(
        model=settings.openai_model,
        messages=messages,
        temperature=0.5,
        max_tokens=settings.openai_max_tokens,
    )

    answer = response.choices[0].message.content or ""
    state["final_answer"] = answer
    return state

