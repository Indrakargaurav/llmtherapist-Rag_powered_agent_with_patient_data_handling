"""
Generate PNG images of all LLM-Therapist architecture diagrams.
Outputs to: diagrams/
"""

import os
import subprocess
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT_DIR = Path("diagrams")
OUT_DIR.mkdir(exist_ok=True)

FONT_PATH = "C:/Windows/Fonts/consola.ttf"
FONT_SIZE = 15
PAD = 40
BG = (18, 18, 24)
FG = (220, 220, 220)
ACCENT = (100, 180, 255)
BORDER = (60, 120, 200)


# ─────────────────────────────────────────────────────────────────────────────
# Helper: render a block of monospace text as a PNG
# ─────────────────────────────────────────────────────────────────────────────

def text_to_image(text: str, out_path: Path, title: str = "") -> None:
    font = ImageFont.truetype(FONT_PATH, FONT_SIZE)
    title_font = ImageFont.truetype("C:/Windows/Fonts/consolab.ttf", FONT_SIZE + 2)

    lines = text.split("\n")

    # Measure
    dummy = Image.new("RGB", (1, 1))
    d = ImageDraw.Draw(dummy)
    char_w = d.textlength("M", font=font)
    bbox = font.getbbox("Mg")
    char_h = bbox[3] - bbox[1] + 4

    max_cols = max((len(l) for l in lines), default=1)
    w = int(char_w * max_cols) + PAD * 2
    h = char_h * len(lines) + PAD * 2 + (char_h + 12 if title else 0)

    img = Image.new("RGB", (w, h), BG)
    draw = ImageDraw.Draw(img)

    # Border
    draw.rectangle([2, 2, w - 3, h - 3], outline=BORDER, width=2)

    y = PAD
    if title:
        draw.text((PAD, y), title, font=title_font, fill=ACCENT)
        y += char_h + 12
        draw.line([(PAD, y - 4), (w - PAD, y - 4)], fill=BORDER, width=1)

    for line in lines:
        draw.text((PAD, y), line, font=font, fill=FG)
        y += char_h

    img.save(out_path, "PNG")
    print(f"  Saved: {out_path}")


# ─────────────────────────────────────────────────────────────────────────────
# Diagram 1 — Full ASCII System Architecture
# ─────────────────────────────────────────────────────────────────────────────

ASCII_FULL = r"""
┌─────────────────────────────────────────────────────────────────────────────┐
│                        BROWSER  —  llmapp (Next.js 14)                      │
│              /login · /signup · /forgot-password · / (chat)                 │
│                        JWT stored in localStorage                            │
└─────────────────────────────────┬───────────────────────────────────────────┘
                                  │  HTTP/REST  +  Bearer JWT
                                  ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                       BACKEND  —  llmservice (FastAPI)                      │
│  /auth/*  ·  /chat  ·  /documents/*  ·  /chat/sessions  ·  /admin/*        │
└─────────────────────────────────┬───────────────────────────────────────────┘
                                  │  POST /chat
                                  ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                     LangGraph  TRI-AGENT  WORKFLOW                          │
│                                                                             │
│          ┌──────────────────────────────────────────┐                      │
│          │           ① MASTER AGENT                 │                      │
│          │   · LLM routing call  (keyword fallback)  │                      │
│          │   · Sets needs_patient_data / needs_rag   │                      │
│          │   · Suicidal ideation scan (60+ keywords) │                      │
│          │   · OUT: intent · safety_flags            │                      │
│          └────────────────────┬─────────────────────┘                      │
│                               │                                             │
│          ┌────────────────────┼─────────────────────┐                      │
│          │                    │                     │                       │
│    both  ▼       patient only ▼          rag only   ▼   neither            │
│   ┌─────────────┐      ┌─────────────┐      ┌────────────┐                 │
│   │② MONGO NODE │      │② MONGO NODE │      │③ RAG NODE  │                 │
│   │· summary    │      │· summary    │      │· embed     │                 │
│   │· vitals     │      │· vitals     │      │· k=5 vecs  │                 │
│   │· docs/PDF   │      │· docs       │      │            │                 │
│   │· Whisper    │      └──────┬──────┘      └─────┬──────┘                 │
│   └──────┬──────┘             │                   │                        │
│          │                    │                   │   ┌──────────────────┐  │
│          ▼                    │                   │   │ (skip retrieval) │  │
│   ┌─────────────┐             │                   │   └────────┬─────────┘  │
│   │③ RAG NODE   │             │                   │            │            │
│   │· embed query│             │                   │            │            │
│   │· Qdrant/    │             │                   │            │            │
│   │  Chroma k=5 │             │                   │            │            │
│   └──────┬──────┘             │                   │            │            │
│          └────────────────────┴───────────────────┴────────────┘           │
│                                        │                                    │
│                                        ▼                                    │
│                          ┌─────────────────────────┐                       │
│                          │  ④ RESPONSE GENERATOR   │                       │
│                          │  · system prompt         │                       │
│                          │  · patient_data block    │                       │
│                          │  · rag_context snippets  │                       │
│                          │  · conversation history  │                       │
│                          │  · base64 images inline  │                       │
│                          │  · OpenRouter LLM call   │                       │
│                          │  · safety disclaimers    │                       │
│                          └────────────┬────────────┘                       │
│                                       │                                     │
│                    ┌──────────────────┘                                     │
│                    │  suicidal_ideation = True → CRISIS OVERRIDE            │
│                    │  (LLM bypassed; hardcoded hotlines returned)           │
└────────────────────┼────────────────────────────────────────────────────────┘
                     │
      ┌──────────────┼─────────────────┐
      │              │                 │
      ▼              ▼                 ▼
┌───────────┐  ┌───────────────┐  ┌────────────────────┐
│  MongoDB  │  │  Qdrant  /    │  │  OpenRouter /      │
│  users    │  │  Chroma       │  │  OpenAI API        │
│  patients │  │  medical_kb   │  │  chat completions  │
│  vitals   │  │  384-dim vecs │  │  (vision-capable)  │
│  docs     │  └───────┬───────┘  └────────────────────┘
│  sessions │          │
└─────┬─────┘   ┌──────┴──────────────────┐
      │         │  Sentence Transformers   │
      │         │  all-MiniLM-L6-v2 (local)│
      │         │  Whisper (local audio)   │
      │         └─────────────────────────┘
      │
      ▼
 ┌──────────────────────────┐
 │  llmmcp  (in-process)    │
 │  patient_tools.py        │
 │  knowledge_tools.py      │
 │  crypto_utils.py         │
 │  (Fernet decrypt)        │
 └──────────────────────────┘
""".strip("\n")


# ─────────────────────────────────────────────────────────────────────────────
# Diagram 2 — LangGraph Agent Workflow (detailed)
# ─────────────────────────────────────────────────────────────────────────────

ASCII_WORKFLOW = r"""
                    POST /chat
                  (user_query · patient_id · attachments? · history?)
                         │
                         ▼
          ┌──────────────────────────────────────┐
          │          ① MASTER AGENT              │
          │  ┌────────────────────────────────┐  │
          │  │ PRIMARY:  LLM routing call     │  │
          │  │ FALLBACK: keyword heuristics   │  │
          │  └────────────────────────────────┘  │
          │  · Detects intent label              │
          │  · Sets needs_patient_data (T/F)     │
          │  · Sets needs_rag          (T/F)     │
          │  · Scans 60+ suicidality keywords    │
          └──────────────────┬───────────────────┘
                             │
              suicidality?   │   route decision
              ───────────────┴──────────────────────────────────
              │                    │                │           │
              ▼                  both         patient only   rag only / neither
    ┌─────────────────┐           │                │           │
    │  CRISIS GATE    │           ▼                ▼           ▼
    │  Return fixed   │    ┌────────────┐   ┌────────────┐  (skip mongo)
    │  hotlines:      │    │② MONGO NODE│   │② MONGO NODE│      │
    │  India 988      │    │· summary   │   │· summary   │      │
    │  US    988      │    │· vitals    │   │· vitals    │      │
    │  UK    116123   │    │· PDF pages │   │· docs      │      │
    │  AU    13 11 14 │    │· Whisper   │   └─────┬──────┘      │
    │  CA    1-833-456│    └─────┬──────┘         │             │
    │  LLM bypassed   │         ▼                 │             │
    └────────┬────────┘  ┌────────────┐           │             │
             │           │③ RAG NODE  │           │             │
             │           │· augment Q │           │             │
             │           │· embed w/  │           │             │
             │           │  MiniLM    │           │             │
             │           │  (local)   │           │             │
             │           │· Qdrant or │           │             │
             │           │  Chroma    │           │             │
             │           │  k=5 hits  │           │             │
             │           └─────┬──────┘           │             │
             │                 └──────────────────┴─────────────┘
             │                                    │
             │                                    ▼
             │                     ┌──────────────────────────┐
             │                     │   ④ RESPONSE GENERATOR   │
             │                     │  ① Build context window: │
             │                     │    system prompt +        │
             │                     │    patient_data +         │
             │                     │    rag_context +          │
             │                     │    history +              │
             │                     │    inline images          │
             │                     │  ② Call OpenRouter LLM   │
             │                     │  ③ Append disclaimers    │
             │                     └─────────────┬────────────┘
             │                                   │
             └───────────────────────────────────┘
                                                 │
                                                 ▼
                              ChatResponse { answer · patient_data
                                retrieved_snippets · intent
                                safety_flags · session_id }
""".strip("\n")


# ─────────────────────────────────────────────────────────────────────────────
# Diagram 3 — Data Flow (request lifecycle)
# ─────────────────────────────────────────────────────────────────────────────

ASCII_DATAFLOW = r"""
  User          Frontend          FastAPI          LangGraph         MongoDB        Qdrant       OpenRouter
   │               │                 │                 │                │              │               │
   │  type msg     │                 │                 │                │              │               │
   │──────────────►│                 │                 │                │              │               │
   │               │  POST /chat     │                 │                │              │               │
   │               │  {query,        │                 │                │              │               │
   │               │   patient_id,   │                 │                │              │               │
   │               │   history,      │                 │                │              │               │
   │               │   attachments}  │                 │                │              │               │
   │               │────────────────►│                 │                │              │               │
   │               │                 │ validate JWT    │                │              │               │
   │               │                 │─────────────────►               │              │               │
   │               │                 │                 │  Master Agent  │              │               │
   │               │                 │                 │──────────────────────────────────────────────►│
   │               │                 │                 │◄──────────────────────────────────────────────│
   │               │                 │                 │  routing flags │              │               │
   │               │                 │                 │                │              │               │
   │               │                 │                 │ [patient data] │              │               │
   │               │                 │                 │───────────────►│              │               │
   │               │                 │                 │◄───────────────│              │               │
   │               │                 │                 │  (decrypted)   │              │               │
   │               │                 │                 │                │              │               │
   │               │                 │                 │ [RAG search]   │              │               │
   │               │                 │                 │──────────────────────────────►│               │
   │               │                 │                 │◄──────────────────────────────│               │
   │               │                 │                 │  top-5 chunks  │              │               │
   │               │                 │                 │                │              │               │
   │               │                 │                 │  Response Gen  │              │               │
   │               │                 │                 │──────────────────────────────────────────────►│
   │               │                 │                 │◄──────────────────────────────────────────────│
   │               │                 │                 │  final_answer  │              │               │
   │               │                 │ persist session │                │              │               │
   │               │                 │────────────────────────────────►│              │               │
   │               │  ChatResponse   │                 │                │              │               │
   │               │◄────────────────│                 │                │              │               │
   │  show answer  │                 │                 │                │              │               │
   │◄──────────────│                 │                 │                │              │               │
""".strip("\n")


# ─────────────────────────────────────────────────────────────────────────────
# Diagram 4 — MongoDB Collections
# ─────────────────────────────────────────────────────────────────────────────

ASCII_DB = r"""
  ┌──────────────────────────────────────────────────────────────────────────┐
  │                         MongoDB Collections                              │
  └──────────────────────────────────────────────────────────────────────────┘

  ┌─────────────────────┐          ┌───────────────────────────────────────┐
  │       users         │          │              patients                  │
  ├─────────────────────┤          ├───────────────────────────────────────┤
  │ email (PK, unique)  │ 1──────1 │ patient_id (PK, unique)               │
  │ name                │          │ demographics { age, sex, name }        │
  │ password_hash       │          │ conditions  [ string ]                 │
  │ patient_id (FK) ────┼──────────┘                                       │
  │ reset_token         │          ┌─────────────┐                         │
  │ reset_code_expires  │          │    vitals   │◄──────────── 1..*        │
  └─────────────────────┘          ├─────────────┤                         │
                                   │ patient_id  │──────────────────────────┘
  ┌─────────────────────────────┐  │ timestamp   │
  │      chat_sessions          │  │ blood_press │
  ├─────────────────────────────┤  │ heart_rate  │
  │ session_id (PK)             │  │ spo2        │
  │ patient_id (FK) ────────────┼─►│ temperature │
  │ title                       │  └─────────────┘
  │ messages [ {role,content} ] │
  │ created_at                  │  ┌────────────────────────────────────┐
  │ updated_at                  │  │        patient_documents           │
  └─────────────────────────────┘  ├────────────────────────────────────┤
                                   │ document_id  (PK)                  │
  ┌─────────────────────────────┐  │ patient_id   (FK)                  │
  │      rag_ingested_files     │  │ filename                           │
  ├─────────────────────────────┤  │ content_type                       │
  │ file_key  (PK)              │  │ content_encrypted  (Fernet AES)    │
  │ filename                    │  │ uploaded_at                        │
  │ ingested_at                 │  └────────────────────────────────────┘
  └─────────────────────────────┘

  ┌──────────────────────────────────────────────────────────────────────────┐
  │                       Vector Store  (Qdrant / Chroma)                    │
  │   Collection: medical_kb                                                 │
  │   Point: { id, vector[384], payload: { text, source, topic, metadata } } │
  │   Embedding model: all-MiniLM-L6-v2  (local, no API key)                │
  └──────────────────────────────────────────────────────────────────────────┘
""".strip("\n")


# ─────────────────────────────────────────────────────────────────────────────
# Diagram 5 — Deployment
# ─────────────────────────────────────────────────────────────────────────────

ASCII_DEPLOY = r"""
  ┌────────────────────────────────────────────────────────────────────────┐
  │                    Multi-Stage Docker Build                            │
  ├────────────────────────────────────────────────────────────────────────┤
  │                                                                        │
  │  ┌─────────────────────┐     ┌─────────────────────┐                  │
  │  │  Stage 1: Node 20   │     │  Stage 2: Python 3.12│                  │
  │  │  npm ci             │     │  pip install         │                  │
  │  │  npm run build      │     │  llmservice/reqs     │                  │
  │  │  → /out/ (static)   │     │  llmmcp/reqs         │                  │
  │  └──────────┬──────────┘     └──────────┬──────────┘                  │
  │             │                           │                              │
  │             └──────────────┬────────────┘                              │
  │                            ▼                                           │
  │              ┌─────────────────────────────┐                          │
  │              │   Final Image (Python 3.12) │                          │
  │              │   /app/static  ← Next.js    │                          │
  │              │   /app/llmservice            │                          │
  │              │   /app/llmmcp                │                          │
  │              │   WORKDIR /app/llmservice    │                          │
  │              │   CMD: uvicorn app.main:app  │                          │
  │              │         --host 0.0.0.0       │                          │
  │              │         --port 8000          │                          │
  │              └─────────────┬───────────────┘                          │
  └────────────────────────────┼───────────────────────────────────────────┘
                               │
                               ▼
  ┌────────────────────────────────────────────────────────────────────────┐
  │                     Runtime  (port 8000)                               │
  │                                                                        │
  │   FastAPI process                                                      │
  │   ├── /api/*          → backend logic (auth, chat, docs, sessions)    │
  │   └── /*              → serve /app/static (Next.js export)            │
  │                                                                        │
  └────────────────────────────────────────────────────────────────────────┘
                               │
          ┌────────────────────┼──────────────────────┐
          │                    │                      │
          ▼                    ▼                      ▼
  ┌──────────────┐   ┌──────────────────┐   ┌──────────────────┐
  │   MongoDB    │   │  Qdrant Cloud    │   │  OpenRouter /    │
  │  Atlas or    │   │  or local Chroma │   │  OpenAI API      │
  │  self-hosted │   │  (vector store)  │   │  (external LLM)  │
  └──────────────┘   └──────────────────┘   └──────────────────┘

  Environment variables (llmservice/.env):
  MONGO_URI · MONGO_DB_NAME · OPENAI_API_KEY · OPENAI_API_BASE
  QDRANT_URL · QDRANT_API_KEY · JWT_SECRET · SMTP_HOST · SMTP_USER
  DOCUMENT_ENCRYPTION_KEY · FRONTEND_ORIGIN · STATIC_DIR
""".strip("\n")


# ─────────────────────────────────────────────────────────────────────────────
# Generate all images
# ─────────────────────────────────────────────────────────────────────────────

diagrams = [
    ("01-system-architecture.png",  "LLM-Therapist — System Architecture",          ASCII_FULL),
    ("02-langgraph-workflow.png",   "LLM-Therapist — Tri-Agent LangGraph Workflow",  ASCII_WORKFLOW),
    ("03-data-flow.png",            "LLM-Therapist — Request Data Flow",             ASCII_DATAFLOW),
    ("04-mongodb-schema.png",       "LLM-Therapist — MongoDB Collections",           ASCII_DB),
    ("05-deployment.png",           "LLM-Therapist — Deployment Architecture",       ASCII_DEPLOY),
]

print("Generating architecture diagrams...")
for filename, title, content in diagrams:
    text_to_image(content, OUT_DIR / filename, title=title)

print(f"\nDone — {len(diagrams)} images written to ./{OUT_DIR}/")
