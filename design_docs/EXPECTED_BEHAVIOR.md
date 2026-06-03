# LLM-Therapist — Expected & Intended Behavior

> For visual architecture diagrams see [architecture-ascii.md](architecture-ascii.md), [architecture-diagram.md](architecture-diagram.md), and the [diagrams/](diagrams/) folder.

This document gives a **broad, high-level** picture of what the project is meant to do and how it is supposed to behave end to end.

---

## 1. What the project is

**LLM-Therapist** is a **behavioral health assistant** that:

- Lets **patients** chat in a ChatGPT-like interface and get answers that can combine:
  - **Their own data** — vitals, conditions, uploaded documents — stored by a unique **patient_id** and encrypted at rest.
  - **General medical / behavioral knowledge** — books, articles, PDFs — stored as vectors in a **RAG (Qdrant / Chroma)** database.
- Lets an **admin** manage the **shared knowledge base** (upload PDFs/TXTs that feed the RAG) and see which files have been processed.
- Runs as a **single deployable app**: Next.js frontend + FastAPI backend + LangGraph tri-agent workflow, with **MongoDB** and **Qdrant** as the two main data stores.

**Expected behavior** = secure, role-based chat app that uses both **patient-specific data** and **shared knowledge** to produce helpful, safety-aware answers.

---

## 2. The two databases and their roles

| Database | Role |
|----------|------|
| **MongoDB** (`llm-therapist`) | Users & auth, patient data (demographics, vitals, conditions), chat sessions, encrypted patient documents, list of RAG-ingested files. All patient data is scoped by **patient_id**; sensitive content is **encrypted** at rest (Fernet AES). |
| **Qdrant** (or Chroma fallback) | RAG knowledge base — vector embeddings of medical/behavioral content (books, articles, PDFs). Used only for **semantic search** over shared knowledge, not for per-user data. |

- **MongoDB** = identity, permissions, patient data, session history.
- **Qdrant** = "what does the system know" in general (facts, literature), used to augment answers.

---

## 3. Two roles: patient vs admin

### 3.1 Normal user (patient)

**Intended behavior:**

- **Sign up / log in** with name, email, password. Gets a unique **patient_id** (e.g. `PAT-XXXXXXXX`). Passwords are bcrypt-hashed; JWT (7-day) used for sessions.
- **Chat** is a **protected route**: only accessible after login. Interface is **ChatGPT-like**: multiple **chat sessions**, persistent **history**, "New chat," and **conversation context** (prior messages in the thread) sent with each request.
- **Upload personal documents**: User can attach or upload files (PDF, DOCX, DOC, TXT, MD, images, video, audio). Those are:
  - Stored **by patient_id** in MongoDB (`patient_documents`).
  - **Encrypted** (Fernet AES-128-CBC + HMAC) before being written to MongoDB.
  - **Retrieved only for that patient_id** — no other user can list, view, or download them.
  - **Processed when referenced in chat**: PDFs rendered page-by-page as images (PyMuPDF), DOCX extracted as text, audio/video transcribed locally with **Whisper**.
- **Chat flow** uses the logged-in user's **patient_id** automatically. The backend enforces that a user can only query their **own** patient_id.

**For a normal user:** login → chat (with history) → optional upload of personal docs (encrypted, patient_id-scoped) → answers that can use both their data and shared RAG knowledge.

### 3.2 Admin

**Intended behavior:**

- **Admin** is a special user (`admin` / `admin@gmail.com` / `admin`), always created on startup if not present.
- Admin has a **separate upload path** for **shared knowledge**:
  - **"Upload to RAG"** (`POST /admin/upload-rag`): Admin uploads PDF/TXT/MD files to feed the RAG knowledge base.
  - Flow: files → **knowledge_ingestor** (chunk + embed with all-MiniLM-L6-v2) → **Qdrant** (vectors) + **MongoDB** (`rag_ingested_files`) so the same file is never processed twice.
  - **List of processed files** (`GET /admin/ingested-files`) is shown in the admin UI so admin can audit what is in Qdrant.
- Admin can also use the app as a patient (chat, upload personal docs) but the **RAG upload and ingested-files list** are admin-only.

**For admin:** login → "Upload to RAG" → knowledge_ingestor runs → Qdrant + MongoDB updated → processed-files list visible in admin dashboard.

---

## 4. End-to-end chat behavior (intended flow)

When a **user sends a message**:

1. **Frontend** sends the current query + `session_id` + `conversation_history` (prior messages in that thread) + optional `attachments`, with **Bearer JWT** and the user's **patient_id**.

2. **Backend** (`POST /chat`):
   - Validates JWT; checks that the `patient_id` in the request matches the logged-in user.
   - Runs the **LangGraph tri-agent workflow**:

   | Agent | What it does |
   |-------|-------------|
   | **① Master Agent** | LLM-based intent classification (keyword fallback). Sets `needs_patient_data`, `needs_rag`, `intent`, `safety_flags`. Scans 60+ suicidality keywords — if triggered, returns crisis hotlines immediately and **the LLM is never called**. |
   | **② Mongo Node** | If patient data needed: calls `get_patient_summary()`, `get_recent_vitals()`, `get_patient_document_contents()` via llmmcp → MongoDB. Decrypts data on read. Processes attachments (PDF → images, DOCX → text, audio/video → Whisper transcript). |
   | **③ RAG Node** | If knowledge needed: augments the query with patient context, calls `semantic_search_kb(query, k=5)` → embeds locally with all-MiniLM-L6-v2 → vector search on Qdrant/Chroma → returns top-5 chunks with scores. |
   | **④ Response Generator** | Builds full context window (system prompt + patient_data + rag_context + history + inline images), calls OpenRouter/OpenAI chat completions (vision-capable), appends safety disclaimers. |

3. **Frontend** shows the answer, collapsible **Sources** (RAG snippets when used), and safety-highlighted replies for crisis content.

4. **Session** is persisted to MongoDB `chat_sessions` after each turn.

**Expected behavior:** one coherent answer per turn that may use only RAG, only patient data, or both — with conversation history, strict patient_id scoping, and hard safety gates.

---

## 5. Safety & crisis behavior

This is a **hard override** — not a soft guideline:

- The **Master Agent** scans every incoming query against 60+ suicidal ideation / self-harm keywords.
- If **any** keyword matches, the workflow **short-circuits**:
  - The LLM is **never called**.
  - A **pre-written response** is returned with crisis hotlines for India, US, UK, Australia, and Canada.
- The **Response Generator** also appends safety disclaimers on every non-crisis response: "NOT a doctor," "general education only," "consult a professional."

---

## 6. Multimodal document handling

| Format | How it is processed |
|--------|---------------------|
| PDF | Each page rendered as a PNG image via PyMuPDF → base64 → sent to vision LLM |
| DOCX / DOC | Paragraph text extracted via python-docx |
| TXT / MD | Returned as plain text |
| Images (jpg, png, gif, webp) | Base64-encoded → sent to vision LLM |
| Video / Audio (mp4, avi, webm, mp3, wav) | Transcribed locally with OpenAI Whisper |

---

## 7. RAG knowledge ingestion

**Purpose:** Turn static knowledge (books, articles, PDFs) into vectors in Qdrant so the RAG node can retrieve by semantic similarity.

**Intended behavior:**

- **knowledge_ingestor** (`llmservice/rag_populator/knowledge_ingestor.py`):
  - Reads files provided by the admin upload flow.
  - Chunks text, embeds with **all-MiniLM-L6-v2** (local, 384-dim, no API key needed), upserts into Qdrant.
  - Writes a record to MongoDB `rag_ingested_files` (file key + filename + timestamp) so the **same file is never processed twice**.
- **Admin upload:** `POST /admin/upload-rag` → ingestor runs → Qdrant updated → MongoDB `rag_ingested_files` updated → `GET /admin/ingested-files` reflects the new entry.

---

## 8. Security & data isolation

| Mechanism | Behavior |
|-----------|----------|
| **JWT auth** | Bearer token required on all protected endpoints; validated by `deps.get_current_user()` |
| **Password hashing** | bcrypt via passlib; minimum 6 characters |
| **Password reset** | User submits email → reset token sent via SMTP → user submits token + new password |
| **Patient data isolation** | Every query scoped to `current_user.patient_id`; no cross-patient data leakage |
| **Document encryption** | Fernet (AES-128-CBC + HMAC); key derived from `DOCUMENT_ENCRYPTION_KEY` or `JWT_SECRET` + SHA-256; decrypted only when serving the owning patient |
| **Admin restriction** | RAG upload and ingested-files list restricted to `admin@gmail.com` |
| **CORS** | Restricted to `FRONTEND_ORIGIN` env var + localhost |
| **Input validation** | Pydantic schemas; max 5 attachments × 10 MB each |

**Expected behavior:** one user cannot see another user's data; admin has scoped RAG management; all sensitive data encrypted at rest.

---

## 9. Frontend behavior (summary)

| Feature | Behavior |
|---------|----------|
| **Auth pages** | `/login`, `/signup`, `/forgot-password`, `/reset-password`. Chat redirects to login if no JWT. |
| **Chat UI** | Sessions list, history, "New chat," conversation context sent per request |
| **File attachments** | Max 5 files × 10 MB each; base64 encoded; inline images/transcripts used in LLM context |
| **Sources panel** | Collapsible; shows RAG snippets (text + source + score) when RAG was used |
| **Safety highlighting** | Crisis/safety responses displayed with amber styling |
| **Health check** | "Check backend" button → `GET /health` → Connected / Offline |
| **Patient header** | Patient name + patient_id shown in chat header (from `GET /auth/me`) |
| **Normal user** | Upload "My Documents" (encrypted, patient_id-scoped); list and download own files |
| **Admin** | Additionally: "Upload to RAG" + "RAG ingested files" list |

---

## 10. Deployment intent

- **Single container:** Next.js static export + FastAPI + llmmcp tools in one Docker image. MongoDB and Qdrant are **external** services.
- **Config:** One place — `llmservice/.env` — for all settings (MongoDB, Qdrant, OpenAI, JWT, SMTP, encryption key). Backend propagates env vars to llmmcp at startup.
- **Startup:** FastAPI startup event creates MongoDB indexes and ensures the default admin user exists.

---

## 11. One-sentence summary

**LLM-Therapist is a secure, role-based behavioral health chat app where patients chat with conversation history and upload personal encrypted documents (processed multimodally via Whisper and vision LLM), admins upload knowledge files ingested into Qdrant and tracked in MongoDB, and every answer is produced by a tri-agent LangGraph pipeline (Master → Mongo → RAG → Response Generator) with strict patient_id isolation, Fernet encryption at rest, and hard safety overrides for suicidal ideation that bypass the LLM entirely.**
