# 🧠 LLM-Therapist

![Next.js](https://img.shields.io/badge/Next.js-black?style=for-the-badge&logo=next.js&logoColor=white) ![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white) ![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white) ![MongoDB](https://img.shields.io/badge/MongoDB-4EA94B?style=for-the-badge&logo=mongodb&logoColor=white)

A **RAG-augmented, multi-agent behavioral health assistant** with a ChatGPT-like chat UI. Combines **patient-specific data** (MongoDB, encrypted, scoped by patient ID) and **shared medical/behavioral knowledge** (Qdrant vector store) to produce safety-aware, context-grounded answers.

**Stack:** Next.js 14 · FastAPI + LangGraph · MongoDB · Qdrant (or Chroma) · OpenRouter/OpenAI · Sentence Transformers · Whisper
**Deployment:** Single Docker container (frontend + backend + tools in one image)

---

## ✨ Features

| Feature | Detail |
|---------|--------|
| **Auth** | Sign up, login, forgot/reset password (token via email). JWT (7-day). Each user gets a unique `patient_id`. |
| **Chat** | Protected route. Sessions, history, "New chat." Conversation context sent per request. Answers combine patient data and/or RAG knowledge. |
| **Multimodal documents** | Upload PDF, DOCX, images, video, audio. PDFs rendered page-by-page (PyMuPDF → vision LLM). Audio/video transcribed locally with Whisper. |
| **Safety gate** | 60+ suicidal ideation keywords → LLM bypassed entirely → hardcoded crisis hotlines (India, US, UK, AU, CA). |
| **Two roles** | **Patient** — upload & chat with personal encrypted docs. **Admin** — additionally upload knowledge files to RAG (Qdrant). |
| **RAG ingestion** | Admin uploads PDF/TXT → chunked + embedded (all-MiniLM-L6-v2, local, 384-dim) → Qdrant. Ingested-files list tracked in MongoDB. |
| **Encryption** | Patient documents encrypted at rest with Fernet (AES-128-CBC + HMAC). |
| **Session history** | Conversations persisted to MongoDB `chat_sessions`; full CRUD via `/chat/sessions`. |

---

## 🤖 Tri-Agent Workflow

```
POST /chat
    │
    ▼
① Master Agent       — LLM routing + suicidality scan
    │
    ├── ② Mongo Node     — patient summary + vitals + document contents
    │       │
    ├── ③ RAG Node       — semantic_search_kb(k=5) via Qdrant/Chroma
    │
    ▼
④ Response Generator — OpenRouter/OpenAI chat completion (vision-capable)
    │
    ▼
ChatResponse { answer · sources · intent · safety_flags · session_id }
```

See [design_docs/architecture-ascii.md](design_docs/architecture-ascii.md) for the full ASCII diagram and [diagrams/](diagrams/) for PNG images of all diagrams.

---

## 📁 Repo Layout

| Folder | Role |
|--------|------|
| **llmapp/** | Next.js 14 frontend — chat UI, auth pages, file upload, session history |
| **llmservice/** | FastAPI backend — LangGraph workflow, auth, documents, sessions, admin, RAG ingestor |
| **llmmcp/** | Tool modules used in-process — `patient_tools.py`, `knowledge_tools.py`, `crypto_utils.py`, `patientmcp.py`, `knowledgemcp.py` |
| **diagrams/** | PNG images of all architecture diagrams (ASCII + Mermaid rendered) |
| **design_docs/**| System architecture, context, whitepaper, and expected behavior notes |

Config: **`llmservice/.env`** (single source for all settings).

---

## 💾 Data Stores

| Store | Purpose | Key env vars |
|-------|---------|--------------|
| **MongoDB** | users · patients · vitals · chat_sessions · patient_documents · rag_ingested_files | `MONGO_URI`, `MONGO_DB_NAME` |
| **Qdrant** | RAG vector store (primary) | `QDRANT_URL`, `QDRANT_API_KEY`, `QDRANT_COLLECTION` |
| **Chroma** | RAG vector store (local fallback if Qdrant not set) | `CHROMA_PERSIST_DIR`, `CHROMA_COLLECTION` |
| **OpenRouter / OpenAI** | Chat completions + intent routing | `OPENAI_API_KEY`, `OPENAI_API_BASE`, `OPENAI_MODEL` |
| **Sentence Transformers** | all-MiniLM-L6-v2 embeddings (local, no API key) | auto-downloaded |
| **Whisper** | Audio/video transcription (local) | auto-downloaded |
| **SMTP** | Password reset emails | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` |

---

## ⚙️ Environment Variables (`llmservice/.env`)

```env
# MongoDB
MONGO_URI=mongodb://localhost:27017
MONGO_DB_NAME=llm-therapist

# LLM (OpenRouter or OpenAI compatible)
OPENAI_API_KEY=your-key
OPENAI_API_BASE=https://openrouter.ai/api/v1
OPENAI_MODEL=qwen/qwen-2.5-72b-instruct
OPENAI_MAX_TOKENS=2048

# JWT
JWT_SECRET=long-random-string
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=10080

# Vector store — Qdrant (primary)
QDRANT_URL=https://xxx.qdrant.io
QDRANT_API_KEY=your-qdrant-key
QDRANT_COLLECTION=medical_kb

# Vector store — Chroma (local fallback)
CHROMA_PERSIST_DIR=./chroma-data
CHROMA_COLLECTION=medical_kb

# Document encryption (optional — falls back to JWT_SECRET)
DOCUMENT_ENCRYPTION_KEY=your-32-byte-base64-key

# SMTP (password reset)
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=your-email@gmail.com
SMTP_PASSWORD=your-app-password
SMTP_FROM=your-email@gmail.com

# Frontend
FRONTEND_ORIGIN=http://localhost:3000
NEXT_PUBLIC_API_URL=http://localhost:8000
```

---

## 🚀 Local Development

**Prerequisites:** MongoDB running (local or Docker). Fill in `llmservice/.env`.

### Backend

```bash
cd llmservice
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### Frontend

```bash
cd llmapp
npm install
npm run dev          # runs on http://localhost:3000
```

Set `NEXT_PUBLIC_API_URL=http://localhost:8000` in `llmapp/.env.local` if needed.

### Admin login

After first backend start, use **`admin@gmail.com`** / **`admin`** to access RAG upload and the ingested-files list.

---

## 🐳 Single-container Docker Build & Run

```bash
# Build
docker build -t llm-therapist-app .

# Run (MongoDB and Qdrant external)
docker run -p 8000:8000 \
  -e MONGO_URI=mongodb://host.docker.internal:27017 \
  -e MONGO_DB_NAME=llm-therapist \
  -e OPENAI_API_KEY=your-key \
  -e OPENAI_API_BASE=https://openrouter.ai/api/v1 \
  -e OPENAI_MODEL=qwen/qwen-2.5-72b-instruct \
  -e JWT_SECRET=your-secret \
  -e QDRANT_URL=your-qdrant-url \
  -e QDRANT_API_KEY=your-qdrant-key \
  llm-therapist-app
```

Open `http://localhost:8000` — FastAPI serves both the API and the Next.js static frontend.

### With Docker Compose (includes MongoDB)

```bash
docker compose up --build
```

To use local Chroma instead of Qdrant, omit `QDRANT_URL`/`QDRANT_API_KEY` and mount a volume:

```bash
docker run ... -v chroma-data:/app/chroma-data -e CHROMA_PERSIST_DIR=/app/chroma-data llm-therapist-app
```

---

## 🔌 API Routes

| Route | Method | Description |
|-------|--------|-------------|
| `/auth/signup` | POST | Register user, return JWT |
| `/auth/login` | POST | Email + password → JWT |
| `/auth/forgot-password` | POST | Send reset token via SMTP |
| `/auth/reset-password-with-token` | POST | Token + new password |
| `/auth/me` | GET | Current user info (Bearer JWT) |
| `/chat` | POST | Run LangGraph workflow → ChatResponse |
| `/chat/sessions` | GET/POST/DELETE | List, create, delete sessions |
| `/documents` | GET | List patient's encrypted documents |
| `/documents/upload` | POST | Upload + encrypt a patient document |
| `/documents/{id}` | GET/DELETE | Download or delete a document |
| `/admin/upload-rag` | POST | Ingest files into Qdrant (admin only) |
| `/admin/ingested-files` | GET | List RAG-ingested files (admin only) |
| `/health` | GET | Liveness probe |

---

## 📊 Diagrams

Architecture diagrams are in the [diagrams/](diagrams/) folder (PNG images):

| File | Contents |
|------|----------|
| `01-system-architecture.png` | Full system — browser → FastAPI → tri-agent workflow → external services |
| `02-langgraph-workflow.png` | Detailed agent routing with crisis override paths |
| `03-data-flow.png` | Sequence diagram — full request lifecycle |
| `04-mongodb-schema.png` | MongoDB collections + vector store schema |
| `05-deployment.png` | Docker multi-stage build and runtime |
| `mermaid-01-system-overview.png` | System overview (Mermaid flowchart) |
| `mermaid-02-langgraph-workflow.png` | LangGraph workflow (Mermaid flowchart) |
| `mermaid-03-data-flow.png` | Sequence diagram (Mermaid) |
| `mermaid-04-mongodb-schema.png` | ER diagram (Mermaid) |
| `mermaid-05-deployment.png` | Deployment (Mermaid flowchart) |

Regenerate all diagrams: `python generate_diagrams.py`

---

## 📚 Documentations

| File | Contents |
|------|----------|
| [EXPECTED_BEHAVIOR.md](design_docs/EXPECTED_BEHAVIOR.md) | Intended behavior: roles, flows, safety, security, RAG pipeline |
| [architecture.md](design_docs/architecture.md) | API routes, tri-agent workflow, state, tools, deployment details |
| [architecture-ascii.md](design_docs/architecture-ascii.md) | Clean ASCII architecture diagram |
| [architecture-diagram.md](design_docs/architecture-diagram.md) | Mermaid source for all 5 diagrams |
| [paper.md](design_docs/paper.md) | Full technical whitepaper |
| [context.md](design_docs/context.md) | Project context and contributor reference |
