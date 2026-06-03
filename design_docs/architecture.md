# LLM-Therapist — Architecture & Implementation

> **Visual diagrams:** see [architecture-diagram.md](architecture-diagram.md) for Mermaid system-overview, workflow, data-flow, ER, and deployment diagrams.

---

## 1. Overview

**LLM-Therapist** is a RAG-based behavioral health assistant inspired by the paper *"LLM-Therapist: A RAG-Based Multimodal Behavioral Therapist as Healthcare Assistant"*. It combines:

- **Query analysis** — Decides which data sources to fetch (patient data, knowledge base, or both).
- **Patient data retrieval** — Fetches patient summaries, vitals, and decrypted documents from MongoDB.
- **RAG (Retrieval-Augmented Generation)** — Retrieves relevant chunks from a curated behavioral-health knowledge base in Qdrant/Chroma.
- **Response generation** — Produces a single, safety-aware answer using an OpenAI-compatible chat completions API.

The system is implemented as a **tri-agent LangGraph workflow** (Master, Mongo, RAG, Response Generator) in a FastAPI backend, a Next.js frontend with full authentication, and shared tool logic in FastMCP-compatible modules. Everything runs as a **single Docker container**.

---

## 2. Features

### 2.1 User & Auth

| Feature | Description |
|--------|-------------|
| **Sign up** | Name, email, password → user created in MongoDB with a unique `patient_id` (e.g. `PAT-XXXXXXXX`). Returns JWT. |
| **Login** | Email + password → JWT + user info (name, email, patient_id). |
| **Forgot password** | User submits email → backend sends a reset token via SMTP (e.g. Gmail). User provides token + new password → password updated. |
| **Session** | JWT stored in localStorage (7-day expiry). `GET /auth/me` returns current user when Bearer token is present. |
| **Logout** | Frontend clears token from localStorage and redirects to login. |

### 2.2 Chat & Assistant

| Feature | Description |
|--------|-------------|
| **Chat UI** | Message list, text input, send button. Only accessible when logged in; shows patient name and patient ID in the header. |
| **Backend health** | "Check backend" button calls `GET /health`; status shown as Connected/Offline. |
| **Chat API** | `POST /chat` with `user_query`, optional `patient_id` / `patient_name`, `attachments`, `conversation_history`. Returns `answer`, `patient_data`, `retrieved_snippets`, `intent`, `safety_flags`, `session_id`. |
| **File upload** | User can attach up to 5 files (max 10 MB each). Sent as base64. Backend can extract PDF pages as images, DOCX text, and transcribe audio/video via Whisper. |
| **Sources** | When RAG is used, retrieved snippets are shown in a collapsible "Sources" section. |
| **Safety** | Master agent detects suicidal ideation (60+ keywords); response generator skips the LLM entirely and returns crisis hotlines (India, US, UK, AU, CA). |
| **Session history** | Conversations persisted to MongoDB `chat_sessions`; accessible via `/chat/sessions`. |

### 2.3 Backend Intelligence

| Feature | Description |
|--------|-------------|
| **Query routing** | Master agent (LLM-based, keyword fallback) sets `needs_patient_data` and `needs_rag`. |
| **Patient data** | Mongo node calls `get_patient_summary(patient_id)`, `get_recent_vitals(patient_id, 24h)`, and optionally `get_patient_document_contents()` from llmmcp. |
| **RAG** | RAG node calls `semantic_search_kb(query, k=5)` — embeds with all-MiniLM-L6-v2 (local, 384-dim), searches Qdrant or Chroma. |
| **Multimodal** | Patient documents (PDF, DOCX, images, video/audio) are processed and sent inline to a vision-capable LLM. |
| **Single answer** | Response generator runs one OpenAI chat completion with the full context window, writes `final_answer`. |

---

## 3. High-Level Architecture

```
┌──────────────────────────────────────────────────────────────────┐
│                   FRONTEND  (llmapp)                             │
│  Next.js 14 · TypeScript · Tailwind · Static export             │
│  /login  /signup  /forgot-password  /reset-password             │
│  / (chat — protected; shows patient name + ID from /auth/me)    │
└─────────────────────────────┬────────────────────────────────────┘
                              │ HTTP/REST  Bearer JWT
                              ▼
┌──────────────────────────────────────────────────────────────────┐
│                    BACKEND  (llmservice)                         │
│  FastAPI · LangGraph · Uvicorn                                   │
├──────────────────────────────────────────────────────────────────┤
│  /auth/*        signup · login · forgot-password · /me          │
│  /chat          → LangGraph workflow → ChatResponse              │
│  /documents/*   encrypted patient file upload/download          │
│  /chat/sessions conversation history (CRUD)                     │
│  /admin/*       RAG knowledge-base ingestion                    │
│  /health        liveness probe                                  │
└──────┬──────────────────┬──────────────────┬─────────────────────┘
       │                  │                  │
       ▼                  ▼                  ▼
┌────────────┐   ┌─────────────────┐   ┌──────────────────┐
│  MongoDB   │   │  Vector Store   │   │  OpenRouter /    │
│  users     │   │  Qdrant or      │   │  OpenAI API      │
│  patients  │   │  Chroma         │   │  Chat completions│
│  vitals    │   │  medical_kb     │   │  (vision-capable)│
│  documents │   │  384-dim vecs   │   └──────────────────┘
│  sessions  │   └────────┬────────┘
└─────┬──────┘            │
      │            ┌──────┴────────┐
      │            │ llmmcp        │
      └──────────► │ patient_tools │ ◄─── knowledge_tools
                   │ (in-process) │      (in-process)
                   └───────────────┘
```

---

## 4. Tri-Agent Workflow (LangGraph)

Graph defined in `llmservice/app/services/graph.py`.

### 4.1 Flow

```
                    ┌─────────────────┐
                    │  master_agent   │  Entry: user_query, patient_id,
                    │  ① Query        │         conversation_history, attachments
                    │    Analyzer     │  Out: needs_patient_data, needs_rag,
                    └────────┬────────┘       intent, safety_flags
                             │
         ┌───────────────────┼────────────────────┐
         │                   │                    │
    both │         patient   │              rag   │ / neither
         ▼         only      ▼              only  ▼
  ┌─────────────┐     ┌─────────────┐     ┌────────────┐
  │ mongo_data ②│     │ mongo_data ②│     │ (skip)     │
  └──────┬──────┘     └──────┬──────┘     └──────┬─────┘
         │                   │                   │
         ▼                   │                   │
  ┌─────────────┐            │                   │
  │   rag    ③  │            │                   │
  └──────┬──────┘            │                   │
         └───────────────────┴───────────────────┘
                             │
                    ┌────────▼────────────────┐
                    │  response_generator ④   │
                    │  OpenAI chat completion │
                    │  safety / disclaimers   │
                    └────────┬────────────────┘
                             │
                           END
```

**Safety short-circuit:** if master_agent detects suicidal ideation, the graph goes directly to a hard-coded crisis-resources response — the LLM is never called.

### 4.2 Nodes

| Node | File | Role |
|------|------|------|
| **master_agent** | `app/core/master_agent.py` | LLM-based intent classification; keyword fallback. Sets routing flags, intent, safety_flags. No DB or tool calls. |
| **mongo_data** | `app/core/mongo_node.py` | Calls `get_patient_summary()`, `get_recent_vitals()`, `get_patient_document_contents()` via llmmcp. Writes `patient_data`. |
| **rag** | `app/core/rag_node.py` | Augments query with patient context, calls `semantic_search_kb(query, k=5)`. Writes `rag_context`. |
| **response_generator** | `app/core/response_generator.py` | Builds full context window; calls OpenAI chat completions (vision model if images present); writes `final_answer`. |

### 4.3 State (GraphState TypedDict)

| Key | Direction | Description |
|-----|-----------|-------------|
| `user_query` | Input | Current user message |
| `patient_id` | Input | Patient identifier |
| `conversation_history` | Input | List of `{role, content}` dicts |
| `attachments` | Input | List of `{filename, content_base64}` |
| `needs_patient_data` | Routing | Set by master_agent |
| `needs_rag` | Routing | Set by master_agent |
| `patient_data` | Data | Fetched by mongo_data node |
| `rag_context` | Data | Fetched by RAG node |
| `final_answer` | Output | Generated by response_generator |
| `intent` | Output | greeting / general_info / patient_data_focus / symptom_related |
| `safety_flags` | Output | e.g. `{suicidal_ideation: true}` |

---

## 5. Backend Structure (llmservice)

### 5.1 API Routes

| Route | Method | Purpose |
|-------|--------|---------|
| `/auth/signup` | POST | Register; create user + patient_id; return JWT |
| `/auth/login` | POST | Email + password → JWT + name, email, patient_id |
| `/auth/forgot-password` | POST | Send reset token to email (SMTP) |
| `/auth/reset-password-with-token` | POST | token + new_password → update password |
| `/auth/me` | GET | Require Bearer JWT; return name, email, patient_id |
| `/chat` | POST | Run LangGraph workflow; return ChatResponse |
| `/chat/sessions` | GET/POST/DELETE | List, create, delete conversation sessions |
| `/documents` | GET | List patient's encrypted documents |
| `/documents/upload` | POST | Upload and encrypt a patient document |
| `/documents/{id}` | GET/DELETE | Download or delete a document |
| `/admin/upload-rag` | POST | Ingest PDF/TXT into vector store (admin only) |
| `/admin/ingested-files` | GET | List files already in vector store |
| `/health` | GET | Liveness probe |

### 5.2 Auth Implementation

- **Storage:** MongoDB `users` — `email` (unique), `name`, `password_hash`, `patient_id` (unique), `reset_token`, `reset_code_expires`.
- **Passwords:** bcrypt via passlib.
- **Tokens:** JWT (python-jose), HS256, configurable expiry (default 7 days).
- **Email:** SMTP (Gmail); configured via `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`.

### 5.3 Data Stores

| Store | Purpose | Config |
|-------|---------|--------|
| **MongoDB** | Users, patients, vitals, documents, sessions, RAG file tracking | `MONGO_URI`, `MONGO_DB_NAME` |
| **Qdrant** | Primary vector store for RAG knowledge base | `QDRANT_URL`, `QDRANT_API_KEY`, `QDRANT_COLLECTION` |
| **Chroma** | Local fallback when Qdrant not configured | `CHROMA_PERSIST_DIR`, `CHROMA_COLLECTION` |
| **OpenRouter/OpenAI** | Chat completions + intent routing | `OPENAI_API_KEY`, `OPENAI_API_BASE`, `OPENAI_MODEL` |
| **Sentence Transformers** | Local embedding model (all-MiniLM-L6-v2, 384-dim) | Auto-downloaded; no API key |
| **Whisper** | Local audio/video transcription | Auto-downloaded |
| **SMTP** | Password reset emails | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` |

### 5.4 Security

| Mechanism | Detail |
|-----------|--------|
| **JWT auth** | Bearer token on every protected endpoint; validated by `deps.get_current_user()` |
| **Document encryption** | Fernet (AES-128-CBC + HMAC); key derived from `DOCUMENT_ENCRYPTION_KEY` or `JWT_SECRET` + SHA-256 |
| **Patient isolation** | All queries scoped to `current_user.patient_id`; no cross-patient data |
| **Safety override** | Suicidal ideation → LLM bypassed; hardcoded crisis hotlines returned |
| **CORS** | Restricted to `FRONTEND_ORIGIN` + localhost |
| **Input validation** | Pydantic schemas; file size limits (max 5 × 10 MB) |

### 5.5 Config

Single source: **`llmservice/.env`** — loaded by `app/config.py` (Pydantic Settings). `main.py` startup copies relevant vars into `os.environ` so llmmcp sees the same values.

---

## 6. Tools (llmmcp)

Used **in-process** by llmservice. Also exposed as FastMCP servers (`patientmcp.py`, `knowledgemcp.py`) for standalone use.

| Module | Purpose | Key Functions |
|--------|---------|---------------|
| **patient_tools.py** | MongoDB patient data + document processing | `get_patient_summary()`, `get_recent_vitals()`, `get_patient_documents()`, `get_patient_document_contents()`, `ingest_patient_files()` |
| **knowledge_tools.py** | Vector search + embeddings | `semantic_search_kb(query, k)`, `get_document_by_id(id)` |
| **crypto_utils.py** | Fernet encryption/decryption | `decrypt_patient_summary()`, `decrypt_recent_vitals()` |

**Document processing in `get_patient_document_contents()`:**

| Format | Processing |
|--------|-----------|
| PDF | PyMuPDF renders each page as PNG → base64 (vision model) |
| DOCX/DOC | python-docx extracts paragraph text |
| TXT/MD | Returned as-is |
| Images (jpg, png, gif, webp) | Base64-encoded for vision model |
| Video/Audio (mp4, avi, webm, mp3, wav) | Transcribed with OpenAI Whisper (local) |

---

## 7. Frontend Structure (llmapp)

- **Stack:** Next.js 14, TypeScript, Tailwind, App Router, `src/` layout.
- **Build:** `output: 'export'` → static export in `out/` (served by FastAPI at `/`).

### 7.1 Routes

| Route | Behavior |
|-------|----------|
| `/` | Chat page. No JWT → redirect to `/login`. Fetches `GET /auth/me`; shows patient name + ID in header. |
| `/login` | Email + password → `POST /auth/login` → store JWT → redirect `/`. |
| `/signup` | Name, email, password → `POST /auth/signup` → store JWT → redirect `/`. |
| `/forgot-password` | Submit email → `POST /auth/forgot-password`. Enter token + new password → `POST /auth/reset-password-with-token`. |
| `/reset-password` | Token-based password reset form. |

### 7.2 Auth & API

- `src/lib/auth.ts`: `getToken`, `setToken`, `removeToken` (localStorage), `API_URL` (`NEXT_PUBLIC_API_URL`, default `http://localhost:8000`), `fetchMe(token)`.
- Chat requests include `patient_id` and `patient_name` from the logged-in user.

---

## 8. Deployment

- **Dockerfile** (repo root): Multi-stage — Node 20 builds `llmapp` static export → Python 3.12 installs `llmservice` + `llmmcp` → final image with `/app/static` + `/app/llmservice`.
- **Run:** `uvicorn app.main:app --host 0.0.0.0 --port 8000`. FastAPI mounts static files at `/` when `STATIC_DIR` is set.
- **docker-compose.yml:** Optional MongoDB service; uses `env_file: ./llmservice/.env`.

---

## 9. Key File Reference

```
llm-therapist/
├── architecture.md              # This file
├── architecture-diagram.md      # Mermaid visual diagrams
├── paper.md                     # Technical whitepaper
├── context.md                   # Project context (concise)
├── README.md
├── Dockerfile                   # Multi-stage single-container build
├── docker-compose.yml
│
├── llmapp/                      # Next.js Frontend
│   ├── src/app/
│   │   ├── page.tsx             # Chat (protected)
│   │   ├── login/page.tsx
│   │   ├── signup/page.tsx
│   │   ├── forgot-password/page.tsx
│   │   ├── reset-password/page.tsx
│   │   └── layout.tsx
│   └── src/lib/auth.ts          # Token, API_URL, fetchMe
│
├── llmservice/
│   ├── .env                     # All configuration (single source)
│   ├── app/
│   │   ├── main.py              # FastAPI app, CORS, startup, static mount
│   │   ├── config.py            # Pydantic Settings
│   │   ├── api/
│   │   │   ├── routes_auth.py
│   │   │   ├── routes_chat.py
│   │   │   ├── routes_health.py
│   │   │   ├── routes_admin.py
│   │   │   ├── routes_documents.py
│   │   │   ├── routes_sessions.py
│   │   │   ├── routes_patients.py
│   │   │   └── deps.py          # get_current_user (JWT validation)
│   │   ├── core/
│   │   │   ├── master_agent.py  # ① Query routing + safety detection
│   │   │   ├── mongo_node.py    # ② Patient data retrieval
│   │   │   ├── rag_node.py      # ③ Knowledge base search
│   │   │   └── response_generator.py  # ④ LLM call + safety
│   │   ├── services/
│   │   │   ├── graph.py         # LangGraph workflow definition
│   │   │   └── auth.py          # JWT, bcrypt, email sending
│   │   ├── models/
│   │   │   ├── state.py         # GraphState TypedDict
│   │   │   └── schemas.py       # Pydantic request/response models
│   │   └── db/
│   │       ├── mongo.py         # MongoDB connection + utilities
│   │       ├── users.py         # User CRUD
│   │       ├── chroma.py        # Chroma fallback
│   │       ├── sessions.py      # Chat session persistence
│   │       └── patient_documents.py  # Encrypted document storage
│   └── requirements.txt
│
└── llmmcp/
    ├── patient_tools.py         # MongoDB access + document processing
    ├── patientmcp.py            # FastMCP server wrapper
    ├── knowledge_tools.py       # Qdrant/Chroma search
    ├── knowledgemcp.py          # FastMCP server wrapper
    └── crypto_utils.py          # Fernet encryption/decryption
```

---

## 10. Out of Scope / Later

- Streaming chat responses (currently blocking)
- LLM fine-tuning
- Refresh tokens (only 7-day access tokens today)
- Email verification on signup
- Rate limiting per user
- Multi-container / Kubernetes deployment
- Real-time multimodal input (camera, microphone)

---

*Reflects: tri-agent LangGraph backend, full auth (signup/login/forgot-password/JWT), encrypted patient documents, session history, admin RAG upload, multimodal file processing (PDF/DOCX/audio/video), single-container Docker, OpenRouter-compatible LLM.*
