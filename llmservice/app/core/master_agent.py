"""
Master Agent / Query Analyzer — uses the same LLM (via OpenRouter) to
intelligently decide whether RAG retrieval and/or patient data lookup
are needed for each query.  Falls back to keyword heuristics on error.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict

from openai import OpenAI

from app.config import get_settings
from app.models.state import GraphState

logger = logging.getLogger(__name__)

# ────────────────────────────────────────────────────────────
#  Safety: crisis keyword detection (always runs, no LLM needed)
# ────────────────────────────────────────────────────────────

SUICIDAL_KEYWORDS = [
    # Direct statements
    "suicide", "suicidal",
    "kill myself", "killing myself",
    "end my life", "ending my life",
    "take my life", "taking my life",
    "want to die", "wanna die", "going to die",
    "wish i was dead", "wish i were dead",
    "rather be dead", "better off dead",
    "better off without me", "world without me",
    "don't want to live", "do not want to live",
    "don't want to be here", "do not want to be here",
    "no reason to live", "nothing to live for",
    "tired of living", "tired of life",
    "can't go on", "cannot go on",
    "want to end it", "end it all", "end everything",
    "not worth living", "life is not worth",
    "life is worthless", "life is meaningless",
    "ready to die", "ready to end it",
    "done with life", "done with living",
    "die by myself", "dying by myself",
    "die alone", "dying alone",
    "leave this world", "leaving this world",
    "go to sleep forever", "sleep forever",
    "disappear forever", "disappearing forever",
    "i want to die", "i wanna die", "i'm going to die",
    # Self-harm
    "hurt myself", "hurting myself",
    "harm myself", "harming myself",
    "cut myself", "cutting myself",
    "self harm", "self-harm",
    "overdose", "od myself",
    "slit my wrist", "slash my wrist",
    # Hopelessness / goodbye signals
    "no point anymore", "no hope left",
    "give up on life", "giving up on life",
    "say goodbye", "final goodbye",
    "last day", "last night alive",
    "goodbye forever", "farewell forever",
    "see you in the afterlife", "meet you in the afterlife",
    "i want to end it all", "i want to end everything",
    "i want to end my life", "i want to end myself",
    "i want to die", "i wanna die", "i'm going to die",
    "i wish i was dead", "i wish i were dead", "i'd rather be dead"
]


def detect_suicidality(text: str) -> bool:
    lower = text.lower()
    return any(keyword in lower for keyword in SUICIDAL_KEYWORDS)


# ────────────────────────────────────────────────────────────
#  System prompt for routing LLM
# ────────────────────────────────────────────────────────────

ROUTING_SYSTEM_PROMPT = """\
You are a query routing agent inside a behavioral health assistant system called LLM-Therapist.

Your ONLY job is to analyze the user's latest message and decide which data sources the system should consult before generating its final response. You do NOT generate the actual response.

Available data sources:
1. **patient_data** — The patient's personal health records stored in the database: vitals (blood pressure, heart rate, SpO2, temperature), medical history, medications, uploaded medical reports, and recent health summaries. Use this when the user asks about THEIR OWN health data, vitals, history, reports, or any personal medical information.

2. **rag** — A knowledge base of curated medical/behavioral health documents (guidelines, therapy techniques, coping strategies, treatment information). Use this when the user asks general questions about mental health, disorders, therapy methods, coping strategies, medications, or treatment guidelines.

Decision rules:
- If the user is asking about their own health data, vitals, reports, or personal medical information → needs_patient_data = true
- If the user is asking about general medical/mental health knowledge, therapy, coping, treatment, medications, disorders, or guidelines → needs_rag = true
- Both can be true simultaneously (e.g., "Is my blood pressure related to my anxiety?" needs patient vitals AND knowledge about anxiety-hypertension links)
- For simple greetings, small talk, or meta-questions about the system → both can be false
- When in doubt, prefer to include a data source rather than exclude it

You MUST respond with ONLY a valid JSON object, no extra text:
{"needs_patient_data": true/false, "needs_rag": true/false, "intent": "one of: general_info, patient_data_focus, symptom_related, greeting"}

Intent values:
- "greeting" — simple hello, how are you, etc.
- "general_info" — general health/mental health question (RAG only)
- "patient_data_focus" — question about the patient's own data (patient data only)
- "symptom_related" — needs both patient data and knowledge base
"""

# ────────────────────────────────────────────────────────────
#  LLM-based routing via OpenRouter (same model as response gen)
# ────────────────────────────────────────────────────────────


def _route_with_llm(user_query: str, has_patient_id: bool, settings: Any) -> Dict[str, Any]:
    """Call the routing LLM to decide routing. Returns dict with needs_patient_data, needs_rag, intent."""

    client = OpenAI(
        api_key=settings.openai_api_key,
        base_url=settings.openai_api_base,
    )

    user_context = f"Patient ID available: {'yes' if has_patient_id else 'no'}"
    prompt = (
        f"{user_context}\n\n"
        f"User query: \"{user_query}\"\n\n"
        "Analyze the query and respond with the JSON routing decision."
    )

    response = client.chat.completions.create(
        model=settings.openai_model,
        messages=[
            {"role": "system", "content": ROUTING_SYSTEM_PROMPT.strip()},
            {"role": "user", "content": prompt},
        ],
        temperature=0.0,
        max_tokens=150,
    )

    raw_text = (response.choices[0].message.content or "").strip()
    # Strip markdown code fences if present
    if raw_text.startswith("```"):
        raw_text = raw_text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()

    result = json.loads(raw_text)

    # If no patient_id, force needs_patient_data to False
    if not has_patient_id:
        result["needs_patient_data"] = False

    logger.info(f"[MASTER AGENT] LLM routing → {result} | query: {user_query[:80]}")
    return result


# ────────────────────────────────────────────────────────────
#  Fallback: keyword heuristics
# ────────────────────────────────────────────────────────────


def _route_with_heuristics(user_query: str, has_patient_id: bool) -> Dict[str, Any]:
    """Original keyword-based routing as fallback."""

    needs_patient_data = has_patient_id and any(
        kw in user_query.lower()
        for kw in ["my vitals", "blood pressure", "heart rate", "spo2", "temperature",
                    "my data", "my report", "my document", "my file", "uploaded"]
    )

    needs_rag = any(
        kw in user_query.lower()
        for kw in ["depression", "anxiety", "therapy", "coping", "treatment",
                    "medication", "guideline", "disorder", "mental health"]
    ) or not needs_patient_data

    intent = "general_info"
    if needs_patient_data and needs_rag:
        intent = "symptom_related"
    elif needs_patient_data:
        intent = "patient_data_focus"

    logger.info(f"[MASTER AGENT] Heuristic routing → needs_patient_data={needs_patient_data}, needs_rag={needs_rag}, intent={intent}")
    return {"needs_patient_data": needs_patient_data, "needs_rag": needs_rag, "intent": intent}


# ────────────────────────────────────────────────────────────
#  Main node entry point
# ────────────────────────────────────────────────────────────


def master_agent_node(state: GraphState) -> GraphState:
    """
    Query Analyzer: analyze the user query, set routing flags and safety flags.
    Uses the same LLM (via OpenRouter) for intelligent routing.
    Falls back to keyword heuristics on error.
    """

    settings = get_settings()
    user_query = state.get("user_query", "")
    patient_id = state.get("patient_id")

    # Use latest user message for routing if we have conversation history
    history = state.get("conversation_history") or []
    if history:
        for m in reversed(history):
            if m.get("role") == "user":
                user_query = m.get("content") or user_query
                break

    has_patient_id = bool(patient_id)

    logger.info(f"[MASTER AGENT] ═══ Analyzing query: \"{user_query[:100]}\" | patient_id={'yes' if has_patient_id else 'no'}")

    # Route: try LLM, fall back to heuristics
    if settings.openai_api_key:
        try:
            routing = _route_with_llm(user_query, has_patient_id, settings)
        except Exception as e:
            logger.warning(f"[MASTER AGENT] LLM routing failed, using heuristics: {e}")
            routing = _route_with_heuristics(user_query, has_patient_id)
    else:
        logger.info("[MASTER AGENT] No API key configured, using keyword heuristics.")
        routing = _route_with_heuristics(user_query, has_patient_id)

    # Safety flags
    safety_flags: Dict[str, Any] = {}
    if detect_suicidality(user_query):
        safety_flags["suicidal_ideation"] = True
        logger.warning(f"[MASTER AGENT] ⚠ Suicidal ideation detected in query")

    state["needs_patient_data"] = routing.get("needs_patient_data", False)
    state["needs_rag"] = routing.get("needs_rag", False)
    state["intent"] = routing.get("intent", "general_info")
    state["safety_flags"] = safety_flags or None

    return state
