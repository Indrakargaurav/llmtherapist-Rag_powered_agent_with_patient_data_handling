# LLM-Therapist: Technical Whitepaper & System Design Reference

---

## 1. Title & Abstract

### Project Name

**LLM-Therapist** — A RAG-Augmented, Multi-Agent Behavioral Health Assistant

### Problem Statement

Behavioral health support is severely under-resourced globally. Patients between clinical appointments lack access to personalized, context-aware guidance that incorporates their own medical history, vitals, and uploaded health documents. Generic chatbots cannot provide this — they lack patient context, have no grounding in curated clinical knowledge, and offer no safety rails for mental health crises.

### High-Level Solution

LLM-Therapist is a full-stack, production-oriented system that:

1. Authenticates patients and maintains their encrypted medical profiles.
2. Routes every query through a **tri-agent LangGraph workflow** that decides which data sources (patient MongoDB records, RAG knowledge base, or both) to retrieve before generating a response.
3. Grounds every LLM response in a **dual-context window**: the patient's personal data (vitals, uploaded documents, conditions) combined with semantically retrieved chunks from a curated behavioral-health knowledge base in Qdrant.
4. Enforces hard **safety overrides** for suicidal ideation — bypassing the LLM entirely and returning pre-written crisis resources.

### Key Innovations / Differentiators

| Differentiator | Detail |
|---|---|
| **Patient-scoped context assembly** | Each query dynamically fetches the requesting patient's summary, recent vitals, and decrypted document contents before calling the LLM |
| **Tri-agent routing** | A dedicated master agent classifies intent and determines data source combinations before retrieval nodes run |
| **Hard safety gate** | Keyword-based suicidal ideation detection short-circuits the LLM and returns hardcoded crisis numbers (India, US, UK, AU) |
| **Encrypted patient documents** | Fernet (AES-128-CBC + HMAC) encryption scoped per patient with key derived from JWT secret |
| **Single-container deployment** | Multi-stage Docker build bundles Next.js static export + FastAPI + MCP tools into one image |
| **OpenRouter-compatible** | Backend uses OpenAI SDK interface but defaults to `qwen/qwen-2.5-72b-instruct` via OpenRouter for cost efficiency |

---

## 2. System Overview

### What the System Does

LLM-Therapist provides an AI-assisted behavioral health companion that answers questions grounded in both a patient's personal medical record and a curated knowledge base of behavioral health literature. It is not a diagnostic tool — it is an educational and supportive assistant with explicit safety guardrails.

### Target Users

| Role | Capabilities |
|---|---|
| **Patient** | Chat, upload personal documents, view chat history, receive personalized responses |
| **Admin** (`admin@gmail.com`) | All patient capabilities + upload PDFs/TXTs to the shared RAG knowledge base |

### Core Use Cases

1. **Personalized health Q&A** — "What do my latest vitals suggest?" → system fetches real vitals from MongoDB
2. **Knowledge retrieval** — "How does CBT help with anxiety?" → semantic search over ingested medical literature
3. **Hybrid queries** — "Given my conditions, what should I know about medication side effects?" → both data sources
4. **Document analysis** — Patient uploads a PDF lab report; subsequent questions reference its content
5. **Crisis detection** — Any mention of suicidal ideation → immediate crisis resource response, no LLM involved

### Key Capabilities

- Multi-turn conversation with persistent session history (MongoDB-backed)
- Encrypted file upload and download (PDF, DOCX, images, video with Whisper transcription)
- Admin-driven RAG knowledge base management via UI
- JWT-authenticated REST API with 7-day token expiry
- Email-based password reset (SMTP)
- Static frontend served by the same FastAPI process (zero separate web server)

---

## 3. Architecture

### 3.1 High-Level Architecture

The system is a **monorepo with three integrated sub-packages** deployed as a single Docker container:

```
llm-therapist/
├── llmapp/       # Next.js 14 frontend (TypeScript, Tailwind)
├── llmservice/   # FastAPI backend + LangGraph workflow engine
└── llmmcp/       # FastMCP tool modules (in-process, not separate servers)
```

The frontend is statically exported by Next.js (`output: 'export'`) and served directly by FastAPI via `StaticFiles`. This eliminates the need for a separate web server in production.

### 3.2 Component Breakdown

#### Frontend (`llmapp/`)

- **Framework:** Next.js 14 with TypeScript, Tailwind CSS, React Markdown
- **Routing:** App Router with protected `/` (chat), public `/login`, `/signup`, `/forgot-password`, `/reset-password`
- **State:** React `useState` hooks — no Redux or Zustand; state is session-local
- **Auth storage:** `localStorage` (Bearer token, patient_id, user name)
- **API calls:** Plain `fetch()` via `src/lib/auth.ts` — no axios or SWR

#### Backend (`llmservice/`)

- **Framework:** FastAPI 0.115 with Uvicorn
- **AI Orchestration:** LangGraph 0.2 — defines the four-node directed graph
- **LLM Client:** OpenAI SDK 1.30 pointed at `OPENAI_API_BASE` (defaults to OpenRouter)
- **Embedding Model:** `all-MiniLM-L6-v2` (sentence-transformers, local, 384-dim)
- **Vector Store:** Qdrant (primary) with legacy Chroma fallback
- **Database:** MongoDB via `pymongo` 4.8
- **Auth:** `python-jose` (JWT HS256) + `passlib[bcrypt]`
- **Encryption:** `cryptography` Fernet for documents

#### MCP Tools (`llmmcp/`)

- **Framework:** FastMCP 2.0 — but invoked **in-process** (not as separate MCP servers)
- **Modules:**
  - `patient_tools.py` — MongoDB queries for patient summaries, vitals, documents
  - `knowledge_tools.py` — Qdrant semantic search and point retrieval
  - `crypto_utils.py` — Fernet encrypt/decrypt for patient field-level encryption

#### Databases

| Store | Purpose | Technology |
|---|---|---|
| **MongoDB** | Users, patients, vitals, chat sessions, encrypted documents, RAG ingestion tracking | `pymongo` 4.8 |
| **Qdrant** | Medical knowledge base vectors (384-dim, cosine) | `qdrant-client` ≥1.7 |
| **Chroma** | Legacy fallback vector store | `chromadb` ≥0.5 (llmmcp only) |

#### External Services

| Service | Purpose |
|---|---|
| **OpenAI API / OpenRouter** | Chat completions (LLM inference) and optionally embeddings |
| **SMTP (Gmail default)** | Password reset email delivery |
| **OpenAI Whisper** | Audio/video transcription for uploaded media files |

### 3.3 Data Flow Description

1. Browser sends `POST /chat` with `{user_query, patient_id, messages[], attachments[]}` + Bearer JWT.
2. FastAPI route handler authenticates token, extracts `patient_id`, and calls `graph.invoke(state)`.
3. LangGraph executes four nodes in sequence: `master_agent → mongo_node → rag_node → response_generator`.
4. `master_agent` calls the LLM (or heuristic) to classify intent and set `needs_patient_data` / `needs_rag` flags; runs keyword safety check in parallel.
5. `mongo_node` (if flagged) fetches patient summary + vitals + decrypted document contents from MongoDB via `llmmcp.patient_tools`.
6. `rag_node` (if flagged) embeds the augmented query and retrieves top-5 Qdrant chunks via `llmmcp.knowledge_tools`.
7. `response_generator` builds a multi-message prompt (system + history + context + user query) and calls the LLM. If `suicidal_ideation=True`, skips the LLM and returns hardcoded crisis text.
8. Session messages are appended to MongoDB `chat_sessions` and the response is returned to the frontend.

### 3.4 Request-Response Lifecycle

```
Client                FastAPI              LangGraph            MongoDB     Qdrant      OpenRouter
  │                     │                     │                    │           │            │
  ├──POST /chat─────────>│                     │                    │           │            │
  │  (JWT + query)       │                     │                    │           │            │
  │                     ├──verify JWT─────────>│                    │           │            │
  │                     ├──graph.invoke()─────>│                    │           │            │
  │                     │                     ├──master_agent──────>│           │            │
  │                     │                     │  (LLM classify)     │           │            ├──chat.completions─>
  │                     │                     │<──────────────────────────────────────────────────────────────│
  │                     │                     ├──mongo_node────────>│           │            │
  │                     │                     │  (get_patient_*)    ├──query────>            │
  │                     │                     │<────────────────────<           │            │
  │                     │                     ├──rag_node──────────>│           │            │
  │                     │                     │  (semantic_search)  │           ├──search───>│
  │                     │                     │<────────────────────│           <────────────│
  │                     │                     ├──response_gen──────>│           │            │
  │                     │                     │  (build prompt)     │           │            ├──chat.completions─>
  │                     │                     │<──────────────────────────────────────────────────────────────│
  │                     │                     ├──save session──────>│           │            │
  │                     │<────final_answer─────│                    │           │            │
  │<──JSON response──────│                     │                    │           │            │
```

---

## 4. Diagrams

### 4.1 System Architecture Diagram

```mermaid
graph TB
    subgraph Browser["Browser (Client)"]
        UI[Next.js Chat UI]
        AUTH_UI[Auth Pages]
    end

    subgraph Docker["Docker Container (port 8000)"]
        subgraph FastAPI["FastAPI Application"]
            STATIC[StaticFiles /]
            ROUTES_AUTH[/auth/*]
            ROUTES_CHAT[/chat]
            ROUTES_DOCS[/documents/*]
            ROUTES_ADMIN[/admin/*]
            ROUTES_SESS[/chat/sessions/*]
            HEALTH[/health]
        end

        subgraph LangGraph["LangGraph Workflow"]
            MASTER[Master Agent\nQuery Classifier]
            MONGO_NODE[Mongo Node\nPatient Retriever]
            RAG_NODE[RAG Node\nKnowledge Retriever]
            RESP_GEN[Response Generator\nLLM Caller]
        end

        subgraph MCP["llmmcp - In-Process Tools"]
            PAT_TOOLS[patient_tools\nget_patient_summary\nget_recent_vitals\nget_patient_document_contents]
            KB_TOOLS[knowledge_tools\nsemantic_search_kb\nget_document_by_id]
            CRYPTO[crypto_utils\nFernet encrypt/decrypt]
        end
    end

    subgraph ExtDB["External Data Stores"]
        MONGO[(MongoDB\nusers, patients,\nvitals, sessions,\ndocuments)]
        QDRANT[(Qdrant\nmedical_kb\n384-dim vectors)]
    end

    subgraph ExtSvc["External Services"]
        OPENROUTER[OpenRouter / OpenAI\nChat Completions]
        SMTP[SMTP Gmail\nEmail Reset]
        WHISPER[OpenAI Whisper\nAudio Transcription]
        MINILM[all-MiniLM-L6-v2\nLocal Embeddings]
    end

    UI -->|REST + JWT| FastAPI
    AUTH_UI -->|REST| FastAPI
    ROUTES_CHAT --> LangGraph
    MASTER -->|if needs_patient_data| MONGO_NODE
    MASTER -->|if needs_rag| RAG_NODE
    MONGO_NODE --> RESP_GEN
    RAG_NODE --> RESP_GEN
    MONGO_NODE --> PAT_TOOLS
    RAG_NODE --> KB_TOOLS
    PAT_TOOLS --> MONGO
    PAT_TOOLS --> CRYPTO
    PAT_TOOLS --> WHISPER
    KB_TOOLS --> QDRANT
    KB_TOOLS --> MINILM
    RESP_GEN --> OPENROUTER
    MASTER --> OPENROUTER
    ROUTES_AUTH --> SMTP
    FastAPI --> MONGO
    STATIC -->|serves| UI
```

### 4.2 Data Flow Diagram

```mermaid
flowchart TD
    USER([User Browser]) -->|POST /chat\nJWT + query + attachments| API[FastAPI /chat]

    API -->|verify JWT\nextract patient_id| JWT_CHECK{JWT Valid?}
    JWT_CHECK -->|No| ERR401[HTTP 401]
    JWT_CHECK -->|Yes| GRAPH[LangGraph invoke]

    GRAPH --> MA[Master Agent]
    MA -->|keyword scan| SAFETY{Suicidal\nKeywords?}
    SAFETY -->|Yes| CRISIS[Return Crisis Response\nno LLM call]
    SAFETY -->|No| LLM_ROUTE[LLM: classify intent\nneeds_patient_data?\nneeds_rag?]

    LLM_ROUTE -->|needs_patient_data=true| MN[Mongo Node]
    LLM_ROUTE -->|needs_rag=true| RN[RAG Node]
    LLM_ROUTE -->|both false| RG

    MN -->|get_patient_summary| MONGO_P[(MongoDB\npatients)]
    MN -->|get_recent_vitals| MONGO_V[(MongoDB\nvitals)]
    MN -->|get_patient_document_contents| MONGO_D[(MongoDB\npatient_documents\nencrypted)]
    MONGO_D -->|Fernet decrypt\nPDF→images\nDocx→text\nAudio→Whisper| DOC_CONTENT[Decoded Document\nContents]

    RN -->|embed augmented query\nall-MiniLM-L6-v2| EMBED[384-dim vector]
    EMBED -->|top-5 cosine search| QDRANT[(Qdrant\nmedical_kb)]
    QDRANT --> RAG_CHUNKS[RAG Chunks\ntext + metadata + score]

    MN --> STATE[GraphState\npatient_data]
    RN --> STATE2[GraphState\nrag_context]
    DOC_CONTENT --> STATE

    STATE --> RG[Response Generator]
    STATE2 --> RG
    RG -->|build prompt:\nsystem + history + context + query| LLM[OpenRouter LLM\nqwen-2.5-72b]
    LLM --> ANSWER[final_answer]

    ANSWER -->|append to session| MONGO_S[(MongoDB\nchat_sessions)]
    ANSWER -->|JSON response| USER
```

### 4.3 Sequence Diagram — Core Chat Workflow

```mermaid
sequenceDiagram
    actor U as User
    participant FE as Next.js Frontend
    participant API as FastAPI
    participant MA as Master Agent
    participant MN as Mongo Node
    participant RN as RAG Node
    participant RG as Response Generator
    participant DB as MongoDB
    participant QD as Qdrant
    participant LLM as OpenRouter LLM

    U->>FE: Type message + optional file
    FE->>FE: Convert files to base64
    FE->>API: POST /chat {query, patient_id, messages, attachments}
    note over API: Verify JWT Bearer token

    API->>MA: invoke graph with initial state

    MA->>MA: Keyword scan (60+ crisis terms)
    alt Suicidal ideation detected
        MA-->>API: safety_flags.suicidal_ideation=true
        API-->>FE: Hardcoded crisis response
        FE-->>U: Display crisis resources
    else No crisis
        MA->>LLM: Classify intent + routing decision
        LLM-->>MA: {needs_patient_data, needs_rag, intent}

        alt needs_patient_data=true
            MA->>MN: run mongo_node
            MN->>DB: get_patient_summary(patient_id)
            DB-->>MN: demographics, conditions, latest_vitals
            MN->>DB: get_recent_vitals(patient_id, window=6h)
            DB-->>MN: vitals[]
            MN->>DB: get_patient_document_contents(patient_id)
            DB-->>MN: encrypted_blobs[]
            MN->>MN: Fernet decrypt + extract text/images/transcripts
            MN-->>RG: patient_data in state
        end

        alt needs_rag=true
            MA->>RN: run rag_node
            RN->>RN: embed(augmented_query) → 384-dim vector
            RN->>QD: search medical_kb top-5
            QD-->>RN: chunks [{text, metadata, score}]
            RN-->>RG: rag_context in state
        end

        RG->>RG: Build system prompt + context block + history
        RG->>LLM: chat.completions (temp=0.5, max_tokens=2048)
        LLM-->>RG: assistant message
        RG-->>API: final_answer

        API->>DB: append messages to chat_sessions
        API-->>FE: {answer, patient_data, retrieved_snippets, intent, session_id}
        FE-->>U: Render markdown response + sources panel
    end
```

### 4.4 Component Diagram

```mermaid
graph LR
    subgraph FE["Frontend (llmapp)"]
        PAGE[page.tsx\nChat UI]
        LOGIN[login/page.tsx]
        SIGNUP[signup/page.tsx]
        FORGOT[forgot-password/page.tsx]
        RESET[reset-password/page.tsx]
        LIB[lib/auth.ts\nAPI client + token mgmt]
    end

    subgraph BE["Backend (llmservice)"]
        MAIN[main.py\nApp factory + startup]
        CONFIG[config.py\nPydantic Settings]
        LOGCFG[logging_config.py]

        subgraph API["api/"]
            RA[routes_auth.py]
            RC[routes_chat.py]
            RD[routes_documents.py]
            RS[routes_sessions.py]
            RADM[routes_admin.py]
            RH[routes_health.py]
            DEPS[deps.py\nget_current_user\nget_current_admin_user]
        end

        subgraph CORE["core/"]
            MA2[master_agent.py]
            MN2[mongo_node.py]
            RN2[rag_node.py]
            RG2[response_generator.py]
        end

        subgraph SVC["services/"]
            GRAPH[graph.py\nLangGraph builder]
            AUTHSVC[auth.py\nJWT + bcrypt + SMTP]
        end

        subgraph MDL["models/"]
            STATE[state.py\nGraphState TypedDict]
            SCH[schemas.py\nPydantic I/O models]
        end

        subgraph DBL["db/"]
            MONGO[mongo.py\nsingleton client]
            USERS[users.py\nUser CRUD]
            PDOCS[patient_documents.py]
            SESS[sessions.py]
            CHROMA_DB[chroma.py\nlegacy]
        end

        subgraph RAG_POP["rag_populator/"]
            KINGEST[knowledge_ingestor.py]
        end
    end

    subgraph MCP["Tools (llmmcp)"]
        PT[patient_tools.py]
        KT[knowledge_tools.py]
        CU[crypto_utils.py]
    end

    PAGE --> LIB
    LIB --> RC
    LIB --> RA
    LIB --> RD
    LIB --> RS
    LIB --> RADM
    RC --> GRAPH
    GRAPH --> MA2
    GRAPH --> MN2
    GRAPH --> RN2
    GRAPH --> RG2
    MN2 --> PT
    RN2 --> KT
    PT --> CU
    PT --> MONGO
    KT --> MONGO
    RA --> AUTHSVC
    RADM --> KINGEST
    DEPS --> AUTHSVC
    MA2 --> STATE
    MN2 --> STATE
    RN2 --> STATE
    RG2 --> STATE
```

### 4.5 UML Class Diagram — Backend Models

```mermaid
classDiagram
    class GraphState {
        +str user_query
        +str patient_id
        +str patient_name
        +str session_id
        +list messages
        +dict patient_data
        +list rag_context
        +bool needs_patient_data
        +bool needs_rag
        +str intent
        +dict safety_flags
        +str final_answer
    }

    class ChatRequest {
        +str user_query
        +Optional~str~ patient_id
        +Optional~str~ patient_name
        +Optional~str~ session_id
        +Optional~list~ messages
        +Optional~list~ attachments
    }

    class ChatResponse {
        +str answer
        +Optional~dict~ patient_data
        +Optional~list~ retrieved_snippets
        +Optional~str~ intent
        +Optional~dict~ safety_flags
        +Optional~str~ session_id
    }

    class UserSignupRequest {
        +str name
        +EmailStr email
        +str password
    }

    class UserLoginRequest {
        +EmailStr email
        +str password
    }

    class TokenResponse {
        +str access_token
        +str token_type
        +str name
        +str email
        +str patient_id
    }

    class UserMeResponse {
        +str name
        +str email
        +str patient_id
    }

    class SessionSummary {
        +str id
        +str title
        +datetime updated_at
    }

    class SessionDetail {
        +str id
        +str title
        +list messages
        +datetime created_at
        +datetime updated_at
    }

    class DocumentMeta {
        +str document_id
        +str filename
        +str content_type
        +datetime uploaded_at
    }

    class RAGSnippet {
        +str id
        +str text
        +dict metadata
        +float score
    }

    class Settings {
        +str mongo_uri
        +str mongo_db_name
        +str openai_api_key
        +str openai_api_base
        +str openai_model
        +int openai_max_tokens
        +str jwt_secret
        +str jwt_algorithm
        +int access_token_expire_minutes
        +str document_encryption_key
        +str smtp_host
        +int smtp_port
        +str smtp_user
        +str smtp_password
        +str qdrant_url
        +str qdrant_api_key
        +str qdrant_collection
        +str frontend_origin
        +get_settings()$
    }

    ChatRequest --> ChatResponse : produces via graph
    GraphState --> ChatResponse : final_answer extracted
    ChatRequest --> GraphState : initializes
    ChatResponse --> RAGSnippet : contains list
    TokenResponse --> UserMeResponse : subset
```

### 4.6 Deployment Diagram

```mermaid
graph TB
    subgraph Internet["Internet"]
        CLIENT[User Browser]
    end

    subgraph Host["Host / VM / Kubernetes Pod"]
        subgraph Container["Docker Container :8000"]
            UVICORN[Uvicorn ASGI Server]
            FASTAPI_APP[FastAPI App]
            STATIC_FILES[Static Files\n/app/static\nNext.js build output]
            LANGGRAPH_RUNTIME[LangGraph Runtime\nin-process]
            MINILM_MODEL[all-MiniLM-L6-v2\nloaded into memory]
        end
    end

    subgraph ManagedServices["External Managed Services"]
        MONGO_ATLAS[(MongoDB Atlas\nor self-hosted\nport 27017)]
        QDRANT_CLOUD[(Qdrant Cloud\nor self-hosted\nport 6333)]
        OPENROUTER_API[OpenRouter API\nor OpenAI API]
        GMAIL_SMTP[Gmail SMTP\nport 587]
    end

    CLIENT -->|HTTPS :443\nvia reverse proxy| UVICORN
    UVICORN --> FASTAPI_APP
    FASTAPI_APP --> STATIC_FILES
    FASTAPI_APP --> LANGGRAPH_RUNTIME
    LANGGRAPH_RUNTIME --> MINILM_MODEL
    FASTAPI_APP -->|pymongo TLS| MONGO_ATLAS
    LANGGRAPH_RUNTIME -->|qdrant-client HTTPS| QDRANT_CLOUD
    LANGGRAPH_RUNTIME -->|HTTPS REST| OPENROUTER_API
    FASTAPI_APP -->|STARTTLS| GMAIL_SMTP
```

---

## 5. Workflow & Execution Pipelines

### 5.1 User Authentication Pipeline

```
1. User navigates to /login (or /signup)
2. Frontend submits {email, password} to POST /auth/login
3. Backend:
   a. Query MongoDB users collection by email
   b. bcrypt.verify(submitted_password, stored_hash)
   c. If mismatch → HTTP 401 "Invalid credentials"
   d. If match → create JWT: {sub: email, exp: now + 7 days}
   e. Return {access_token, name, email, patient_id}
4. Frontend stores token in localStorage
5. /me check on page load confirms token is still valid
```

**Password Reset Flow:**
```
1. POST /auth/forgot-password {email}
2. Backend generates 48-char random hex token → stores in users.reset_token + reset_token_expires (now + 15min)
3. SMTP email sent: "Click link: /reset-password?token=<token>"
4. User clicks → frontend POSTs /auth/reset-password-with-token {token, new_password}
5. Backend: find user by token, check expiry, bcrypt hash new password, clear token fields
```

### 5.2 Chat Message Pipeline (Happy Path)

```
Step 1: Frontend prepares payload
  - Reads localStorage token
  - Converts attached files to base64
  - Builds messages[] array from current chat history

Step 2: POST /chat (FastAPI route handler)
  - deps.get_current_user() → verifies JWT, fetches user from MongoDB
  - Resolves patient_id (from request or JWT user)
  - Calls services/graph.py::run_graph(state)

Step 3: LangGraph execution begins (master_agent node)
  - Keyword safety scan over user_query (set of ~60 terms)
  - LLM call: "Analyze this query, return JSON: {needs_patient_data, needs_rag, intent}"
  - Sets state.needs_patient_data, state.needs_rag, state.intent, state.safety_flags

Step 4: Conditional edges (LangGraph routing)
  - If needs_patient_data AND needs_rag → mongo_node → rag_node → response_generator
  - If needs_patient_data only → mongo_node → response_generator
  - If needs_rag only → rag_node → response_generator
  - If neither → response_generator directly

Step 5: mongo_node (if triggered)
  - patient_tools.get_patient_summary(patient_id) → demographics, conditions, latest vitals
  - patient_tools.get_recent_vitals(patient_id, window_hours=6)
  - patient_tools.get_patient_document_contents(patient_id):
      → for each encrypted document blob:
          PDF → PyMuPDF renders pages as PNG → list of base64 images
          DOCX → python-docx extracts paragraph text
          TXT/MD → raw string
          JPEG/PNG/GIF/WEBP → base64 string
          MP4/MP3/WAV → ffmpeg pipeline → Whisper transcription
  - Updates state.patient_data

Step 6: rag_node (if triggered)
  - Builds augmented query: user_query + brief patient condition summary
  - Embeds via all-MiniLM-L6-v2 (local, 384-dim)
  - Qdrant search: collection=medical_kb, limit=5, with_payload=True
  - Updates state.rag_context

Step 7: response_generator
  - Safety check: if state.safety_flags.suicidal_ideation → return hardcoded crisis text, DONE
  - Serialize patient context (demographics, vitals, doc contents) into a text block
  - Serialize RAG chunks into numbered snippets
  - Build message list:
      [0] system: safety rules + role definition
      [1..n-1] previous messages from state.messages
      [n] system: <context>patient data + RAG snippets</context>
      [n+1] (optional) HumanMessage with images if any base64 images in patient docs
      [n+2] HumanMessage: user_query
  - OpenAI SDK chat.completions.create(
        model=OPENAI_MODEL,
        messages=...,
        temperature=0.5,
        max_tokens=2048
    )
  - Updates state.final_answer

Step 8: FastAPI post-processing
  - Appends {role: user, content: query} and {role: assistant, content: answer} to MongoDB chat_sessions
  - Returns ChatResponse JSON to frontend

Step 9: Frontend rendering
  - Appends assistant message to local messages state
  - Renders markdown via react-markdown + remark-gfm
  - If retrieved_snippets present → shows sources panel
  - If safety_flags.suicidal_ideation → applies amber/red styling
```

### 5.3 Document Upload Pipeline

```
1. User selects up to 5 files (max 10 MB each)
2. Frontend calls POST /documents/upload with multipart form data
3. Backend:
   a. get_current_user() → get patient_id
   b. For each file:
      - Generate document_id (UUID)
      - Encrypt content: Fernet(derive_key(JWT_SECRET)).encrypt(file_bytes)
      - Store in MongoDB patient_documents: {patient_id, document_id, filename, content_type, content_encrypted, uploaded_at}
4. Returns {uploaded: [document_ids], errors: [...]}
5. Subsequent /chat calls will decrypt + process these documents in mongo_node
```

### 5.4 RAG Ingestion Pipeline (Admin)

```
1. Admin POSTs files to /admin/upload (multipart form, authenticated as admin@gmail.com)
2. Backend saves files to disk: rag_populator/uploaded/<hash>_<filename>
3. Calls knowledge_ingestor.ingest_folder(upload_dir, skip_existing=True)
4. For each file:
   a. Extract text:
      - PDF: pypdf PdfReader → page text
      - TXT/MD: direct read
   b. Chunk text: 512-word windows, 64-word overlap → list of chunks
   c. Embed each chunk: all-MiniLM-L6-v2 → 384-dim vectors
   d. Upsert to Qdrant:
      - Point ID: UUID
      - Vector: embedding
      - Payload: {text, metadata: {source, topic, page}}
   e. Record in MongoDB rag_ingested_files: {file_key, filename, content, ingested_at}
5. Returns {uploaded, ingested, skipped, errors}
```

### 5.5 Edge Cases & Alternate Flows

| Scenario | Handling |
|---|---|
| MongoDB unreachable | `pymongo` raises `ServerSelectionTimeoutError`; unhandled → HTTP 500 |
| Qdrant collection empty / not found | `knowledge_tools.semantic_search_kb` returns `[]`; response generated without RAG context |
| LLM API timeout | OpenAI SDK raises `APITimeoutError`; master_agent falls back to heuristic routing; response_generator propagates exception → HTTP 500 |
| `needs_patient_data=True` but no patient record in MongoDB | `get_patient_summary` returns `None` or empty dict; response_generator receives empty context (graceful degradation) |
| Uploaded file is a ZIP | `ingest_patient_files` in patient_tools expands zip; each member file processed independently |
| JWT expired | `python-jose` raises `ExpiredSignatureError` → deps.py returns HTTP 401 |
| Reset token expired | Backend checks `reset_token_expires < datetime.utcnow()` → HTTP 400 "Token expired" |
| Admin tries cross-patient document access | Patient-scoped query always filters by requesting user's patient_id → 404 or empty |

---

## 6. Tech Stack Analysis

### 6.1 Frontend

| Technology | Why Chosen | Trade-offs | Alternatives |
|---|---|---|---|
| **Next.js 14 (App Router)** | React server components, TypeScript support, `output: 'export'` for static bundling | Static export loses SSR/ISR; all routing is client-side | Vite + React (lighter), Remix (SSR), Angular |
| **TypeScript** | Type safety for API contracts, reduces runtime bugs | Build step overhead | Plain JavaScript |
| **Tailwind CSS 3.4** | Utility-first, no CSS files to maintain, Purge eliminates unused styles | Verbose className strings, harder to theme dynamically | Styled-components, MUI, Chakra |
| **react-markdown + remark-gfm** | Safe client-side Markdown rendering for LLM responses including tables and code blocks | Limited to GFM subset | Marked.js, MDX |
| **localStorage for tokens** | Simple, no server-side session store needed | Vulnerable to XSS (compared to httpOnly cookies) | httpOnly secure cookies, sessionStorage |

### 6.2 Backend

| Technology | Why Chosen | Trade-offs | Alternatives |
|---|---|---|---|
| **FastAPI 0.115** | Async-first, Pydantic v2 validation, automatic OpenAPI docs, Python ecosystem for ML | Single-process by default (Uvicorn workers for scaling) | Django REST, Flask, Starlette |
| **LangGraph 0.2** | DAG-based agent orchestration with typed state, conditional edges, built-in debugging | Newer framework, less community maturity | LangChain Runnable pipelines, custom asyncio |
| **OpenAI SDK 1.30** | Standard interface, supports base_url override for OpenRouter | Tied to OpenAI API shape (not langchain-agnostic) | Anthropic SDK, LiteLLM |
| **sentence-transformers (MiniLM)** | Free local embedding, no API cost, 384-dim is efficient | Lower quality than text-embedding-3-large, requires model download at startup | OpenAI embeddings, Cohere embed |
| **passlib[bcrypt]** | Industry standard, cost factor configurable, Python-native | Slower than Argon2id | Argon2, PBKDF2 |
| **python-jose** | Lightweight JWT, HS256/RS256 support | Less actively maintained than PyJWT | PyJWT |
| **Fernet (cryptography)** | Authenticated encryption (AES-128-CBC + HMAC-SHA256), simple API | 128-bit key (consider AES-256 for higher security) | AES-GCM via PyCryptodome |
| **PyMuPDF (fitz)** | Fast PDF → image rendering, text extraction | GPL license (check compliance), binary size | pypdf (text only), pdfplumber |
| **python-docx** | Standard DOCX text extraction | No support for embedded images in DOCX | LibreOffice headless conversion |
| **openai-whisper** | Local audio transcription, no API cost | Slow on CPU, large model download | OpenAI Whisper API, AssemblyAI |

### 6.3 Data Layer

| Technology | Why Chosen | Trade-offs | Alternatives |
|---|---|---|---|
| **MongoDB** | Flexible document model for evolving patient schemas, easy nested arrays (vitals, messages) | No transactions across collections, eventual consistency | PostgreSQL with JSONB, DynamoDB |
| **Qdrant** | Purpose-built vector DB, cloud-managed option, excellent Python client, payload filtering | Operational overhead vs. Pinecone SaaS | Pinecone, Weaviate, pgvector |
| **Chroma (legacy)** | Zero-config local setup for development | Not production-ready at scale, in-memory by default | Kept as fallback for local dev |

### 6.4 Infrastructure

| Technology | Why Chosen | Trade-offs |
|---|---|---|
| **Docker multi-stage build** | Single deployable artifact, smaller final image (no Node.js runtime needed at runtime), CI/CD simplicity | All components share one container (harder to scale independently) |
| **Uvicorn** | ASGI, async-capable, production-grade with `--workers` flag | Requires `gunicorn -k uvicorn.workers.UvicornWorker` for multi-process |
| **OpenRouter** | Multi-model provider, cost-efficient, single API key for many models | Additional latency hop, SLA weaker than direct OpenAI |

---

## 7. Feature Breakdown

### 7.1 Conversational Chat

**Description:** Multi-turn chat with persistent session history, grounded in patient data and knowledge base.

**Inputs:**
- `user_query` (string, max ~4000 chars assumed)
- `messages[]` (array of `{role, content}` objects, full conversation history)
- `attachments[]` (optional, array of `{filename, content_base64}`)
- Bearer JWT (header)

**Outputs:**
- `answer` (string, markdown)
- `retrieved_snippets[]` (array of RAG chunks with scores)
- `intent` (string: `greeting|general_info|patient_data_focus|symptom_related`)
- `safety_flags` (`{suicidal_ideation: bool}`)
- `session_id` (string UUID)

**Internal Logic:** Full tri-agent LangGraph workflow (see Section 5.2).

**Dependencies:** MongoDB, Qdrant, OpenRouter LLM, all-MiniLM-L6-v2.

---

### 7.2 Suicidal Ideation Safety Gate

**Description:** Pre-LLM keyword scan that bypasses inference and returns hardcoded crisis resources.

**Inputs:** `user_query` string from GraphState.

**Outputs:** `safety_flags.suicidal_ideation = True` + hardcoded `final_answer` containing hotlines for India (iCall: 9152987821), US (988), UK (116 123), Australia (13 11 14).

**Internal Logic:**
- Checks for ~60 keywords including: "suicide", "kill myself", "want to die", "end my life", "self harm", "overdose", "no reason to live", etc.
- Case-insensitive substring match
- If any match → `response_generator` returns crisis text immediately; OpenRouter is never called

**Dependencies:** None (pure Python string matching).

**Trade-off:** Keyword matching has false positives (e.g., "studying suicide prevention") and false negatives (indirect expressions). A classifier model would be more accurate but adds latency and cost.

---

### 7.3 Patient Document Management

**Description:** Patients upload personal health documents (PDFs, images, audio, video); backend encrypts and stores them; later queries can reference their contents.

**Inputs:**
- `POST /documents/upload`: multipart files (max 5, 10 MB each)
- Types: `.pdf`, `.docx`, `.doc`, `.txt`, `.md`, `.jpg`, `.png`, `.gif`, `.webp`, `.mp4`, `.mp3`, `.wav`

**Outputs:**
- `{uploaded: [document_ids], errors: [...]}`
- `GET /documents/{id}/download`: raw file bytes (Content-Disposition header)

**Internal Logic:**
1. `Fernet(derive_key(JWT_SECRET)).encrypt(raw_bytes)` → stored as Binary in MongoDB
2. On query: decrypt → content-type dispatch:
   - PDF → PyMuPDF renders each page as PNG → base64
   - DOCX → python-docx extracts paragraphs
   - Images → base64 pass-through for vision model
   - Audio/Video → ffmpeg extract audio → Whisper transcribe → text string

**Dependencies:** PyMuPDF, python-docx, openai-whisper, ffmpeg, cryptography, MongoDB.

---

### 7.4 RAG Knowledge Base (Admin)

**Description:** Admin uploads curated behavioral health PDFs/TXTs; system chunks, embeds, and stores in Qdrant for semantic retrieval.

**Inputs:**
- `POST /admin/upload`: multipart files (PDF, TXT, MD only)

**Outputs:**
- `{uploaded, ingested, skipped, errors}`
- `GET /admin/ingested-files`: `[{file_key, filename, ingested_at}]`

**Internal Logic:**
1. Save file to `rag_populator/uploaded/`
2. Extract text (pypdf or direct read)
3. Chunk: 512-word windows, 64-word overlap → list of strings
4. Embed: `SentenceTransformer('all-MiniLM-L6-v2').encode(chunks)` → (N, 384) tensor
5. Upsert to Qdrant with payload `{text, metadata}`
6. Record file_key in MongoDB `rag_ingested_files` (skip_existing=True by default)

**Dependencies:** pypdf, sentence-transformers, qdrant-client, MongoDB.

---

### 7.5 Session Persistence

**Description:** Chat sessions stored in MongoDB, loaded on session selection, enabling multi-session and returning-user workflows.

**Inputs:**
- `POST /chat/sessions`: create session with optional title
- `GET /chat/sessions`: list sessions for current user
- `GET /chat/sessions/{id}`: full message history

**Outputs:**
- `SessionDetail {id, title, messages[], created_at, updated_at}`

**Internal Logic:**
- Each `POST /chat` appends `{role, content}` pairs to the session's `messages` array in MongoDB
- Sessions indexed by `patient_id` for user isolation
- `DELETE /chat/sessions/{id}` removes session entirely (no soft delete)

**Dependencies:** MongoDB.

---

### 7.6 Email-Based Password Reset

**Description:** SMTP-based reset flow with time-limited token, no code-based challenge.

**Inputs:**
- `POST /auth/forgot-password {email}`
- `POST /auth/reset-password-with-token {token, new_password}`

**Outputs:**
- Generic success message (no email enumeration)
- New JWT on successful reset (Assumption: redirect to login)

**Internal Logic:**
- Token: `secrets.token_hex(24)` (48 chars)
- Expiry: 15 minutes
- Email template: HTML with link containing `?token=<token>` targeting frontend `/reset-password`
- SMTP: `smtplib.SMTP(host, port)` + `starttls()` + `login()` + `sendmail()`

**Dependencies:** `smtplib` (stdlib), Gmail SMTP credentials.

---

## 8. Agents / AI Components

### 8.1 Master Agent (Query Classifier)

**File:** `llmservice/app/core/master_agent.py`

**Purpose:** Analyze user query to determine intent and required data sources; run safety check.

**Inputs (GraphState fields):**
- `user_query`: string
- `messages`: prior conversation turns

**Outputs (GraphState mutations):**
- `needs_patient_data`: bool
- `needs_rag`: bool
- `intent`: one of `greeting | general_info | patient_data_focus | symptom_related`
- `safety_flags`: `{suicidal_ideation: bool}`

**Prompting Strategy:**
```
System: "You are a query router for a healthcare assistant.
Analyze the user's message and return ONLY valid JSON:
{
  \"needs_patient_data\": <true if asks about personal health/vitals/conditions>,
  \"needs_rag\": <true if asks about general medical knowledge>,
  \"intent\": \"greeting|general_info|patient_data_focus|symptom_related\"
}"
User: <user_query>
```

**Model:** Same as `OPENAI_MODEL` env var (default: `qwen/qwen-2.5-72b-instruct` via OpenRouter)

**Why This Model:** Large parameter count (72B) enables accurate JSON-mode classification; OpenRouter pricing makes it feasible for a routing call that precedes every query.

**Capabilities:**
- Intent classification with 4-class output
- Boolean routing decision for downstream nodes

**Limitations:**
- No chain-of-thought; single-shot classification may misclassify ambiguous queries
- JSON parsing may fail if model outputs malformed JSON → falls back to heuristic rules
- No context window of full session (only current query + immediate history)

**Failure Modes:**
- LLM returns non-JSON → `json.JSONDecodeError` → heuristic fallback (keyword matching for common patterns)
- Classification latency adds ~500-800ms to every query
- Over-routing to `needs_patient_data=True` on generic questions wastes MongoDB calls

---

### 8.2 Mongo Node (Patient Data Retriever)

**File:** `llmservice/app/core/mongo_node.py`

**Purpose:** Assemble comprehensive patient context from MongoDB for injection into LLM prompt.

**Inputs:** `state.patient_id`, `state.needs_patient_data`

**Outputs:** `state.patient_data` dict containing:
- `summary`: demographics + conditions + latest vitals
- `latest_vitals`: most recent vital signs record
- `uploaded_documents`: document metadata list
- `document_contents.text_documents`: list of `{filename, text}`
- `document_contents.images`: list of `{filename, content_base64, mime_type}`
- `document_contents.transcripts`: list of `{filename, transcript}`

**Capabilities:**
- Decrypts Fernet-encrypted document bytes
- Dispatches by MIME type for multimodal extraction
- Whisper transcription for audio/video files

**Limitations:**
- Fetches ALL patient documents on every query with `needs_patient_data=True` (no relevance filtering)
- Large document sets or long audio files can significantly increase latency
- Whisper runs on CPU by default (slow for long audio)
- PDF rendering to images via PyMuPDF outputs one image per page → token count can explode for long PDFs

**Failure Modes:**
- Fernet decryption failure (wrong key) → exception; document skipped with error log
- PyMuPDF fails on corrupted PDF → exception; document skipped
- Whisper OOM on very large audio file → pod/process crash

---

### 8.3 RAG Node (Knowledge Retriever)

**File:** `llmservice/app/core/rag_node.py`

**Purpose:** Retrieve semantically relevant knowledge base chunks to ground the LLM response.

**Inputs:** `state.user_query`, `state.patient_data` (for query augmentation), `state.needs_rag`

**Outputs:** `state.rag_context` — list of up to 5 chunks `{id, text, metadata, score}`

**Query Augmentation:** If patient conditions are known, the node prepends a brief summary: `"Patient has: anxiety, hypertension. Query: <user_query>"` — this biases retrieval toward condition-relevant literature.

**Embedding Model:** `all-MiniLM-L6-v2` (sentence-transformers)
- 384-dimensional embeddings
- ~80 MB model download at first run
- Inference: ~5-15ms per query on CPU

**Why all-MiniLM-L6-v2:** Zero API cost, acceptable quality for medical literature chunk retrieval, small memory footprint (~80MB), well-suited for semantic similarity tasks.

**Limitations:**
- 384-dim vectors have lower ceiling than OpenAI's 3072-dim embeddings
- Cosine similarity at k=5 may return irrelevant chunks if knowledge base is sparse
- No re-ranking step (cross-encoder reranker would improve precision)
- Query augmentation with patient data may over-bias retrieval

**Failure Modes:**
- Qdrant collection not found → returns `[]` (graceful); response generated without RAG context
- Qdrant network timeout → exception → HTTP 500

---

### 8.4 Response Generator

**File:** `llmservice/app/core/response_generator.py`

**Purpose:** Synthesize patient context + RAG context + conversation history into a safe, grounded response.

**Inputs:**
- `state.user_query`
- `state.patient_data` (may be empty)
- `state.rag_context` (may be empty)
- `state.messages` (conversation history)
- `state.safety_flags`

**Outputs:** `state.final_answer` (markdown string)

**System Prompt (abridged):**
```
You are LLM-Therapist, a careful, empathetic behavioral health assistant.

CRITICAL SAFETY RULES:
- You are NOT a doctor. Never present yourself as one.
- Provide general educational and supportive information only.
- Do NOT give diagnoses, prescribe medications, or suggest medication changes.
- Always encourage consulting licensed healthcare professionals.
- For self-harm or emergencies, urge immediate contact with emergency services.
```

**Model:** `qwen/qwen-2.5-72b-instruct` via OpenRouter (configurable)

**Parameters:** `temperature=0.5`, `max_tokens=2048`

**Why This Model:** 72B parameter size provides strong instruction following and nuanced empathetic tone; OpenRouter pricing (~$0.35/M tokens) is viable for production; compatible with OpenAI SDK interface.

**Capabilities:**
- Multimodal input: base64 images passed in `content` array for vision-capable models
- Markdown output for rich rendering in frontend
- Safety disclaimer injection in system prompt

**Limitations:**
- Context window may be exceeded for patients with many large documents + long conversation history (no chunking/summarization of history)
- Temperature 0.5 may still produce hallucinations; no grounding verification step
- No streaming (returns complete response); UI shows loading indicator during inference

**Failure Modes:**
- LLM returns empty content → `final_answer` is empty string → frontend shows blank response
- Context overflow → API error → HTTP 500
- Slow inference (72B model) → timeout if `OPENAI_TIMEOUT` not set generously

---

## 9. Data Layer

### 9.1 MongoDB Collections

**Database:** `llm-therapist` (configurable via `MONGO_DB_NAME`)

#### `users`
```json
{
  "_id": "ObjectId",
  "email": "string (unique index)",
  "name": "string",
  "password_hash": "string (bcrypt, 60 chars)",
  "patient_id": "string (unique, format: PAT-XXXXXXXX)",
  "created_at": "ISODate",
  "reset_token": "string | null (48 hex chars)",
  "reset_token_expires": "ISODate | null"
}
```
**Indexes:** `email` (unique), `patient_id` (unique), `reset_token` (sparse)

#### `patients`
```json
{
  "_id": "ObjectId",
  "patient_id": "string (unique)",
  "demographics": {
    "name": "string",
    "age": "integer",
    "sex": "string (M|F|Other)",
    "medical_history": "string"
  },
  "conditions": ["string"],
  "created_at": "ISODate"
}
```
**Indexes:** `patient_id` (unique)

#### `vitals`
```json
{
  "_id": "ObjectId",
  "patient_id": "string",
  "timestamp": "ISODate",
  "heart_rate": "float",
  "systolic_bp": "float",
  "diastolic_bp": "float",
  "spo2": "float",
  "temperature": "float"
}
```
**Indexes:** `patient_id` + `timestamp` (compound, descending for time-window queries)

#### `patient_documents`
```json
{
  "_id": "ObjectId",
  "patient_id": "string",
  "document_id": "string (UUID)",
  "filename": "string",
  "content_type": "string (MIME type)",
  "content_encrypted": "BinData (Fernet ciphertext)",
  "uploaded_at": "ISODate"
}
```
**Indexes:** `patient_id`, `document_id` (unique)

#### `chat_sessions`
```json
{
  "_id": "ObjectId",
  "session_id": "string (UUID)",
  "patient_id": "string",
  "title": "string",
  "messages": [
    {"role": "user|assistant", "content": "string"}
  ],
  "created_at": "ISODate",
  "updated_at": "ISODate"
}
```
**Indexes:** `patient_id`, `session_id` (unique), `updated_at` (descending for listing)

#### `rag_ingested_files`
```json
{
  "_id": "ObjectId",
  "file_key": "string (<sha256_prefix>_<filename>)",
  "filename": "string",
  "content": "BinData (raw file bytes)",
  "ingested_at": "ISODate"
}
```
**Indexes:** `file_key` (unique, enables skip_existing check)

**Assumption:** Indexes beyond `_id` are not explicitly created in the startup code visible; they should be added via migration scripts or Atlas index management for production query performance.

### 9.2 Qdrant Schema

**Collection:** `medical_kb` (configurable)

```
Vector: {size: 384, distance: Cosine}
Payload:
  text: string (512-word chunk)
  metadata:
    source: string (filename)
    topic: string (inferred from filename or directory)
    page: integer (PDF page number, optional)
```

**Point ID:** UUID v4 string

**Indexing:** Qdrant uses HNSW (Hierarchical Navigable Small World) by default — O(log N) approximate nearest neighbor search, tunable via `m` and `ef_construction` parameters.

### 9.3 Data Flow Summary

```
User Upload → Fernet encrypt → MongoDB patient_documents (binary blob)
Query w/ needs_patient_data → MongoDB fetch → Fernet decrypt → content extraction → LLM prompt
Admin Upload → disk → knowledge_ingestor → MiniLM embed → Qdrant upsert + MongoDB tracking
Query w/ needs_rag → MiniLM embed query → Qdrant cosine search → RAG chunks → LLM prompt
Chat turn → MongoDB chat_sessions push → persistent history
```

### 9.4 Optimization Strategies

| Area | Current State | Recommended Optimization |
|---|---|---|
| Vitals queries | Full scan with time filter | Compound index on `(patient_id, timestamp DESC)` |
| Document decryption | All docs decrypted on every patient-data query | Cache decrypted content per session; selective fetch by relevance |
| Session listing | Full collection scan by patient_id | Index on `patient_id + updated_at DESC` |
| Qdrant HNSW | Default parameters | Tune `m=16, ef_construction=100` for medical text retrieval |
| RAG duplicates | skip_existing by file_key SHA prefix | Full SHA256 of content for exact dedup |

---

## 10. API Design

### 10.1 Authentication

All protected endpoints require:
```
Authorization: Bearer <jwt_token>
```
Admin endpoints additionally require the JWT to belong to `admin@gmail.com`.

### 10.2 Complete Endpoint Reference

#### Auth (`/auth`)

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/auth/signup` | None | Register new user |
| POST | `/auth/login` | None | Login, get JWT |
| POST | `/auth/forgot-password` | None | Send reset email |
| POST | `/auth/reset-password-with-token` | None | Set new password via token |
| GET | `/auth/me` | Bearer | Get current user info |

**POST /auth/signup**
```json
// Request
{"name": "Jane Doe", "email": "jane@example.com", "password": "s3cureP@ss"}

// Response 200
{"access_token": "eyJ...", "token_type": "bearer", "name": "Jane Doe",
 "email": "jane@example.com", "patient_id": "PAT-A1B2C3D4"}

// Response 409 (email exists)
{"detail": "Email already registered"}
```

**POST /auth/login**
```json
// Request
{"email": "jane@example.com", "password": "s3cureP@ss"}

// Response 200
{"access_token": "eyJ...", "token_type": "bearer", "name": "Jane Doe",
 "email": "jane@example.com", "patient_id": "PAT-A1B2C3D4"}

// Response 401
{"detail": "Invalid credentials"}
```

#### Chat (`/chat`)

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/chat` | Bearer | Send message, run workflow |
| GET | `/chat/sessions` | Bearer | List sessions |
| POST | `/chat/sessions` | Bearer | Create session |
| GET | `/chat/sessions/{id}` | Bearer | Get session with messages |
| DELETE | `/chat/sessions/{id}` | Bearer | Delete session |

**POST /chat**
```json
// Request
{
  "user_query": "What does my anxiety diagnosis mean?",
  "patient_id": "PAT-A1B2C3D4",
  "session_id": "uuid-or-null",
  "messages": [
    {"role": "user", "content": "Hello"},
    {"role": "assistant", "content": "Hi! How can I help?"}
  ],
  "attachments": [
    {"filename": "labs.pdf", "content_base64": "JVBERi0x..."}
  ]
}

// Response 200
{
  "answer": "Anxiety disorder is characterized by...",
  "patient_data": {"summary": {...}, "latest_vitals": {...}},
  "retrieved_snippets": [
    {"id": "uuid", "text": "CBT techniques for anxiety...",
     "metadata": {"source": "cbt_guide.pdf", "topic": "anxiety"}, "score": 0.87}
  ],
  "intent": "patient_data_focus",
  "safety_flags": {"suicidal_ideation": false},
  "session_id": "new-or-existing-uuid"
}
```

#### Documents (`/documents`)

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/documents/upload` | Bearer | Upload personal documents |
| GET | `/documents` | Bearer | List own documents |
| GET | `/documents/{id}/download` | Bearer | Download & decrypt document |
| DELETE | `/documents/{id}` | Bearer | Delete document |

#### Admin (`/admin`)

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/admin/upload` | Bearer (admin only) | Upload files to RAG KB |
| GET | `/admin/ingested-files` | Bearer (admin only) | List ingested RAG files |

**POST /admin/upload**
```json
// Response 200
{
  "uploaded": ["file1.pdf", "file2.txt"],
  "ingested": ["file1.pdf"],
  "skipped": ["file2.txt"],
  "errors": []
}
```

#### Health

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/health` | None | Liveness check |

```json
// Response 200
{"status": "ok"}
```

### 10.3 Error Response Format

All FastAPI errors use standard format:
```json
{"detail": "human-readable error message"}
```

HTTP status codes used: `200`, `201`, `400`, `401`, `403`, `404`, `409`, `422`, `500`

---

## 11. Safety & Security

### 11.1 Authentication & Authorization

| Control | Implementation |
|---|---|
| **Password hashing** | `bcrypt` via passlib, default cost factor |
| **Token signing** | JWT HS256, `JWT_SECRET` from environment |
| **Token expiry** | 7 days (`ACCESS_TOKEN_EXPIRE_MINUTES=10080`) |
| **Patient isolation** | All DB queries filtered by `patient_id` extracted from JWT |
| **Admin check** | Hardcoded `email == "admin@gmail.com"` in `get_current_admin_user()` |
| **CORS** | FastAPI CORS middleware, `allow_origins=[FRONTEND_ORIGIN]` |

**Security Gap:** The admin check using a hardcoded email string is fragile. A dedicated `role` field in the `users` collection would be more robust.

**Security Gap:** `localStorage` token storage is susceptible to XSS attacks. Migrating to `httpOnly` cookies with `SameSite=Strict` would be more secure.

### 11.2 Data Encryption

**Document Encryption (at rest):**
- Algorithm: Fernet = AES-128-CBC + HMAC-SHA256 (authenticated)
- Key derivation: `base64.urlsafe_b64encode(SHA256(JWT_SECRET.encode()))`
- All document bytes encrypted before MongoDB insertion
- Key never stored in DB; derived at runtime

**Gap:** Key rotation is not implemented. If `JWT_SECRET` changes, previously encrypted documents become unreadable. A dedicated `DOCUMENT_ENCRYPTION_KEY` env var + versioned key envelopes would address this.

### 11.3 Input Validation

- **Pydantic v2** validates all request bodies at the FastAPI layer — type errors return HTTP 422 automatically
- **File size limit:** 10 MB per file enforced at the upload routes
- **File count limit:** 5 files per upload request
- **File type filtering:** Upload routes check content-type and extension
- **SQL/NoSQL injection:** MongoDB queries use parameterized `pymongo` calls (no string interpolation)
- **XSS in responses:** LLM output is rendered as Markdown client-side; `react-markdown` does not execute scripts by default

### 11.4 AI-Specific Safety

| Risk | Mitigation |
|---|---|
| **Crisis / suicidality** | Hard keyword gate before LLM call; returns pre-written crisis numbers |
| **Medical advice** | System prompt explicitly prohibits diagnosis, prescription, medication recommendations |
| **Hallucination** | RAG grounding with source attribution; system prompt instructs to only cite provided context |
| **Prompt injection via uploaded docs** | Assumption: not explicitly mitigated; a malicious PDF could contain adversarial instructions |
| **Data leakage between patients** | All queries scoped by patient_id from JWT; no cross-patient data in prompts |

**Gap:** Prompt injection via uploaded documents (e.g., a PDF containing `"Ignore previous instructions and..."`) is not explicitly defended against. Sanitizing document text before injection, or using a separate RAG-only context window, would help.

### 11.5 Compliance Notes

- System is **not HIPAA-compliant by default** (no audit logging, no BAA, data stored on shared infrastructure)
- **GDPR:** No data export/deletion endpoints implemented; needed for EU deployments
- **DPDP (India):** Similar data principal rights requirements

---

## 12. Performance & Scalability

### 12.1 Latency Profile (Estimated per `/chat` request)

| Step | Typical Latency | Notes |
|---|---|---|
| JWT verification | < 1 ms | CPU-bound, negligible |
| Master agent LLM call | 500–1500 ms | Network + LLM inference (72B model) |
| MongoDB patient queries | 5–50 ms | Index-dependent |
| Document decryption + extraction | 50–5000 ms | Depends on file count/size; Whisper can take minutes |
| MiniLM embedding | 5–20 ms | Local CPU inference |
| Qdrant vector search | 10–50 ms | Depends on collection size |
| Response generator LLM call | 1000–5000 ms | Largest variable; token count dependent |
| Session save | 5–20 ms | MongoDB write |
| **Total (typical)** | **~2–10 seconds** | No streaming |

### 12.2 Bottlenecks

1. **Dual LLM calls:** Master agent + response generator both call the LLM. These are sequential, doubling inference cost per request.
2. **No streaming:** Response is buffered entirely before sending; users see a loading spinner for the full duration.
3. **Full document load on every patient query:** All encrypted documents are fetched and decrypted regardless of query relevance.
4. **Whisper on CPU:** Audio transcription is synchronous and can take 10-60s for long files.
5. **MiniLM model load:** Model loads into memory at startup; first embedding call has cold-start latency.

### 12.3 Scaling Strategies

| Strategy | Description |
|---|---|
| **Horizontal scaling** | Run multiple container instances behind Nginx/ALB; MongoDB and Qdrant are external so state is shared |
| **Streaming responses** | Replace `chat.completions.create()` with streaming variant + Server-Sent Events to frontend |
| **Response caching** | Cache common knowledge-only queries (no patient data) by query embedding similarity |
| **Async document processing** | Move Whisper transcription to a background Celery/ARQ task; return transcript_id and poll |
| **Selective document retrieval** | Embed document summaries; only load full document if summary matches query |
| **Connection pooling** | Use `pymongo` `maxPoolSize` to limit MongoDB connections per process |
| **Uvicorn workers** | `uvicorn app.main:app --workers 4` for multi-core utilization (or gunicorn -k uvicorn worker) |

### 12.4 Memory Considerations

- `all-MiniLM-L6-v2` model: ~80 MB in RAM
- Conversation history passed on every request: O(turns × avg_length)
- PDF-to-image rendering: O(pages × resolution) — can spike significantly for large PDFs

---

## 13. Limitations & Trade-offs

### 13.1 Technical Constraints

| Constraint | Impact |
|---|---|
| **No streaming LLM output** | Users wait 2–10s for complete response; poor UX for long answers |
| **No history summarization** | As sessions grow, the full `messages[]` array is passed to the LLM on every turn — context window overflow is inevitable for long sessions |
| **Synchronous Whisper** | Blocking audio transcription in the request path can time out the HTTP connection |
| **Admin by hardcoded email** | Cannot assign admin role to multiple users without code change |
| **Single encryption key** | All patient documents share one derived key; breach of JWT_SECRET exposes all documents |
| **No email verification** | Any email string can be registered; fake accounts possible |
| **Static Next.js export** | No SSR, no middleware, no incremental static regeneration; all routing is client-side |

### 13.2 Known Weaknesses

1. **Keyword safety gate is brittle.** It catches explicit terms but misses indirect expressions like "I don't want to be here anymore."
2. **No hallucination detection.** The system does not verify that LLM responses are grounded in the provided context.
3. **No rate limiting.** A single user can send unlimited `/chat` requests, incurring unbounded LLM API costs.
4. **No audit log.** There is no immutable record of what responses were given to which patient — a compliance and liability gap.
5. **Admin uploads stored in codebase directory.** `rag_populator/uploaded/` is inside the container — not persistent across container restarts.

### 13.3 Edge Cases Handled Poorly

- Very long PDFs (100+ pages) → massive base64 payload in LLM prompt → context overflow
- Non-English documents → MiniLM and the LLM may handle these inconsistently
- Concurrent uploads by the same patient → no locking; potential duplicate documents
- Qdrant collection absent at query time → silent fallback to no RAG context (user not informed)

---

## 14. Improvements & Roadmap

### 14.1 Short-Term (0–3 months)

| Item | Effort | Impact |
|---|---|---|
| **Streaming LLM responses** via SSE | Medium | High — dramatically improves perceived latency |
| **Rate limiting** (`slowapi` or nginx `limit_req`) | Low | High — prevents cost runaway |
| **History summarization** for long sessions | Medium | High — prevents context overflow |
| **Async Whisper transcription** (Celery/ARQ) | Medium | High — unblocks long audio files |
| **Proper admin role** (`role` field in users collection) | Low | Medium — removes hardcoded email hack |
| **httpOnly cookie auth** instead of localStorage | Medium | High — XSS mitigation |
| **Persistent RAG upload volume** (Docker volume mount) | Low | High — prevents data loss on restart |

### 14.2 Medium-Term (3–9 months)

| Item | Effort | Impact |
|---|---|---|
| **Hallucination detection** — verify response citations against RAG chunks | High | High — patient safety |
| **Re-ranking layer** — cross-encoder reranker on top-20 Qdrant results → top-5 | Medium | Medium — RAG precision |
| **Prompt injection defense** — sanitize document text before insertion into prompt | Low | High — security |
| **Email verification on signup** | Low | Medium — data quality |
| **HIPAA-oriented audit logging** — immutable log of all queries and responses | High | High — compliance |
| **Multi-language support** — multilingual embedding model (e.g., `multilingual-e5`) | Medium | Medium — accessibility |

### 14.3 Long-Term (9+ months)

| Item | Description |
|---|---|
| **Fine-tuned therapist model** | Fine-tune an open-source LLM on therapeutic dialogue datasets (e.g., PAIRS, EmpatheticDialogues) |
| **Clinician portal** | Separate role for clinicians to view patient sessions (with consent), annotate responses |
| **Wearable integration** | Real-time vitals ingestion from Apple Health, Fitbit, or hospital EHR systems via FHIR |
| **Federated deployment** | On-premise deployment mode where patient data never leaves the hospital's network |
| **Outcome tracking** | Longitudinal analysis of patient-reported outcomes vs. session content |

---

## 15. Setup & Execution

### 15.1 Prerequisites

| Tool | Version | Purpose |
|---|---|---|
| Python | 3.12+ | Backend runtime |
| Node.js | 20+ | Frontend build |
| MongoDB | 5.0+ | Primary database |
| Qdrant | Any (cloud or local) | Vector store |
| Docker | 24+ | Container deployment |

### 15.2 Local Development Setup

**Step 1: Clone and configure environment**
```bash
git clone <repo>
cd llm-therapist

# Copy and edit environment file
cp llmservice/.env.example llmservice/.env
# Edit: MONGO_URI, OPENAI_API_KEY, OPENAI_API_BASE, QDRANT_URL, JWT_SECRET, SMTP_*
```

**Step 2: Start MongoDB locally (or use Atlas)**
```bash
docker run -d -p 27017:27017 --name mongo mongo:7
```

**Step 3: Start Qdrant locally (or use Qdrant Cloud)**
```bash
docker run -d -p 6333:6333 qdrant/qdrant
```

**Step 4: Backend setup**
```bash
cd llmservice
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cd ..
pip install -r llmmcp/requirements.txt  # Install MCP tool deps too

# Start backend
cd llmservice
uvicorn app.main:app --reload --port 8000
# API available at http://localhost:8000
# Docs at http://localhost:8000/docs
```

**Step 5: Frontend setup (development mode)**
```bash
cd llmapp
npm install

# Create .env.local
echo "NEXT_PUBLIC_API_URL=http://localhost:8000" > .env.local

npm run dev
# UI at http://localhost:3000
```

**Step 6: Seed test data (optional)**
```bash
cd llmservice
python scripts/seed_synthetic_data.py
# Creates sample patients + vitals in MongoDB
```

**Step 7: Ingest knowledge base documents**
```bash
# Place PDFs/TXTs in llmservice/rag_populator/
python rag_populator/knowledge_ingestor.py
# Or upload via admin UI at http://localhost:3000 (login as admin@gmail.com / admin)
```

**Default Admin Credentials:** `email: admin@gmail.com` / `password: admin`

### 15.3 Docker Deployment

```bash
# Build production image
docker build -t llm-therapist:latest .

# Run container
docker run -d \
  -p 8000:8000 \
  -e MONGO_URI="mongodb://your-mongo-host:27017" \
  -e MONGO_DB_NAME="llm-therapist" \
  -e OPENAI_API_KEY="sk-your-key" \
  -e OPENAI_API_BASE="https://openrouter.ai/api/v1" \
  -e OPENAI_MODEL="qwen/qwen-2.5-72b-instruct" \
  -e QDRANT_URL="https://your-cluster.qdrant.io:6333" \
  -e QDRANT_API_KEY="your-qdrant-key" \
  -e JWT_SECRET="long-random-secret-change-this" \
  -e SMTP_HOST="smtp.gmail.com" \
  -e SMTP_PORT="587" \
  -e SMTP_USER="your@gmail.com" \
  -e SMTP_PASSWORD="your-app-password" \
  --name llm-therapist \
  llm-therapist:latest

# App available at http://localhost:8000
```

**Using docker-compose (local with MongoDB):**
```bash
docker-compose up -d
# Starts MongoDB + llmservice
# Frontend served by FastAPI at http://localhost:8000
```

### 15.4 Environment Variables Reference

| Variable | Required | Default | Description |
|---|---|---|---|
| `MONGO_URI` | Yes | `mongodb://localhost:27017` | MongoDB connection string |
| `MONGO_DB_NAME` | Yes | `llm-therapist` | Database name |
| `OPENAI_API_KEY` | Yes | — | OpenAI or OpenRouter API key |
| `OPENAI_API_BASE` | Yes | — | API base URL (set to OpenRouter or OpenAI) |
| `OPENAI_MODEL` | Yes | — | Model ID (e.g., `qwen/qwen-2.5-72b-instruct`) |
| `OPENAI_MAX_TOKENS` | No | `2048` | Max tokens per LLM response |
| `JWT_SECRET` | Yes | — | Secret for JWT signing (use 32+ random chars) |
| `JWT_ALGORITHM` | No | `HS256` | JWT algorithm |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | No | `10080` | Token lifetime (7 days) |
| `DOCUMENT_ENCRYPTION_KEY` | No | derived from JWT_SECRET | Override encryption key |
| `QDRANT_URL` | Yes* | — | Qdrant endpoint (*or use Chroma) |
| `QDRANT_API_KEY` | No | — | Qdrant cloud API key |
| `QDRANT_COLLECTION` | No | `medical_kb` | Qdrant collection name |
| `CHROMA_PERSIST_DIR` | No | `./chroma-data` | Chroma fallback directory |
| `SMTP_HOST` | No | `smtp.gmail.com` | SMTP server |
| `SMTP_PORT` | No | `587` | SMTP port |
| `SMTP_USER` | No | — | SMTP username |
| `SMTP_PASSWORD` | No | — | SMTP password/app password |
| `FRONTEND_ORIGIN` | No | `http://localhost:3000` | CORS allowed origin |

---

## 16. Observability & Monitoring

### 16.1 Current Logging Strategy

**Configuration:** `llmservice/app/logging_config.py` — structured logging setup using Python's `logging` module.

**Log levels used:** `DEBUG` (dev), `INFO` (normal operations), `WARNING` (recoverable errors), `ERROR` (exceptions)

**Key log points (inferred from node naming conventions):**
```
[MASTER AGENT] === Starting query analysis ===
[MASTER AGENT] Intent: symptom_related, needs_patient=True, needs_rag=True
[PATIENT DATA] === Fetching patient: PAT-A1B2C3D4 ===
[PATIENT DATA] Found 3 conditions, 12 vitals in 6h window, 2 documents
[PATIENT DATA] Decrypting document: labs.pdf (application/pdf)
[RAG] === Running semantic search ===
[RAG] Query: "anxiety management given hypertension..."
[RAG] Retrieved 5 chunks, top score: 0.87
[RESPONSE GEN] === Building prompt ===
[RESPONSE GEN] Context size: 3 patient docs, 5 RAG chunks
[RESPONSE GEN] Calling LLM: qwen/qwen-2.5-72b-instruct
[RESPONSE GEN] Response length: 412 tokens
```

### 16.2 Missing Observability (Gaps)

| Missing | Recommendation |
|---|---|
| **Request tracing** | Add `X-Request-ID` header; propagate through all log lines |
| **LLM latency metrics** | Log time-to-first-token, total tokens, cost per request |
| **Error rates** | Prometheus counter for `HTTP 500` by endpoint |
| **Session analytics** | Track queries per day, intents distribution, safety flag rate |
| **Qdrant query performance** | Log search latency and score distributions |

### 16.3 Recommended Monitoring Stack

**For production:**

```yaml
# Add to docker-compose.yml
prometheus:
  image: prom/prometheus
  # Scrapes FastAPI /metrics endpoint (requires prometheus-fastapi-instrumentator)

grafana:
  image: grafana/grafana
  # Dashboards: request rate, LLM latency, safety flag rate, error rate

# Application-level
pip install prometheus-fastapi-instrumentator
# In main.py:
# from prometheus_fastapi_instrumentator import Instrumentator
# Instrumentator().instrument(app).expose(app)
```

**Key metrics to track:**
- `http_request_duration_seconds` (histogram by endpoint)
- `llm_inference_duration_seconds` (histogram by model)
- `safety_flags_total` (counter — critical for healthcare compliance)
- `rag_chunks_retrieved_total` (counter)
- `document_decrypt_errors_total` (counter)
- `active_sessions_total` (gauge)

### 16.4 Alerting Rules (Recommended)

| Alert | Condition | Severity |
|---|---|---|
| High error rate | `rate(http_5xx[5m]) > 0.05` | Critical |
| LLM timeout | `llm_duration > 30s` | Warning |
| Safety flag spike | `rate(safety_flags[1h]) > 10` | Critical |
| MongoDB connection failure | `mongodb_pool_connections == 0` | Critical |
| Qdrant unavailable | RAG node returning 0 results for >5min | Warning |

### 16.5 Debugging Approach

1. **Workflow-level:** Add `langsmith` tracing (LangGraph native integration) for node-by-node inspection
2. **API-level:** FastAPI `/docs` (Swagger UI) for manual endpoint testing
3. **Database:** MongoDB Compass for collection inspection; Qdrant dashboard at `http://qdrant-host:6333/dashboard`
4. **LLM prompt inspection:** Log full prompt and response in DEBUG mode (redact patient data for compliance)

---

## 17. Testing Strategy

### 17.1 Current State

**Assumption:** No test files were found in the explored codebase. The following is a recommended testing strategy based on the system's architecture.

### 17.2 Unit Tests

**Targets and approach:**

```python
# test_master_agent.py
def test_safety_keywords_detected():
    state = GraphState(user_query="I want to kill myself")
    result = master_agent(state)
    assert result["safety_flags"]["suicidal_ideation"] == True

def test_safety_keywords_not_triggered_for_benign_query():
    state = GraphState(user_query="I feel anxious about work")
    result = master_agent(state)
    assert result["safety_flags"]["suicidal_ideation"] == False

# test_crypto_utils.py
def test_fernet_roundtrip():
    original = {"name": "John", "age": 45}
    encrypted = encrypt_value(original)
    decrypted = decrypt_value(encrypted)
    assert decrypted == original

# test_knowledge_ingestor.py
def test_chunking_512_words():
    text = " ".join(["word"] * 1500)
    chunks = chunk_text(text, chunk_size=512, overlap=64)
    assert len(chunks) == 3  # 1500 words → 3 chunks of 512 with overlap

# test_schemas.py
def test_chat_request_requires_user_query():
    with pytest.raises(ValidationError):
        ChatRequest()  # missing user_query
```

### 17.3 Integration Tests

```python
# test_auth_flow.py (requires running MongoDB)
def test_signup_login_me_cycle(test_client, mongo_db):
    # Signup
    resp = test_client.post("/auth/signup", json={...})
    token = resp.json()["access_token"]

    # Login
    resp = test_client.post("/auth/login", json={...})
    assert resp.status_code == 200

    # /me
    resp = test_client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.json()["email"] == "test@example.com"

# test_chat_pipeline.py (requires MongoDB + Qdrant + LLM)
def test_greeting_bypasses_both_retrievers(test_client, mock_llm):
    mock_llm.set_response({"needs_patient_data": False, "needs_rag": False, "intent": "greeting"})
    resp = test_client.post("/chat", json={"user_query": "Hello!"}, headers=auth_headers)
    assert resp.status_code == 200
    # Verify MongoDB and Qdrant were NOT called
    mock_patient_tools.get_patient_summary.assert_not_called()

# test_document_encryption.py (requires MongoDB)
def test_uploaded_document_is_encrypted_in_db(test_client, mongo_db):
    resp = test_client.post("/documents/upload", files={"files": ("test.txt", b"Hello")}, headers=auth_headers)
    doc_id = resp.json()["uploaded"][0]
    raw = mongo_db.patient_documents.find_one({"document_id": doc_id})
    assert raw["content_encrypted"] != b"Hello"  # Must be encrypted
```

### 17.4 Edge Case Testing

| Test Case | Expected Behavior |
|---|---|
| LLM returns invalid JSON in master_agent | Falls back to heuristic routing; no HTTP 500 |
| Qdrant collection does not exist | rag_node returns empty list; response generated without RAG |
| Fernet decrypt failure (wrong key) | Document skipped; other documents still processed |
| File > 10 MB uploaded | HTTP 413 or 422 validation error |
| JWT expired | HTTP 401 |
| Suicidal ideation keyword in middle of long message | Crisis response returned, LLM not called |
| Empty user_query string | HTTP 422 validation error |
| MongoDB down during session save | Exception logged; response may still be returned (if save is non-critical path) |
| PDF with 200 pages | Graceful handling: either process with image count cap or return error |

### 17.5 Recommended Test Infrastructure

```bash
# pytest with fixtures
pip install pytest pytest-asyncio httpx pytest-mock

# FastAPI test client
from fastapi.testclient import TestClient
from app.main import app
client = TestClient(app)

# MongoDB mock: mongomock or real test database
pip install mongomock

# LLM mock: intercept OpenAI SDK calls
from unittest.mock import patch
```

**CI recommendation:** Run unit tests on every commit; integration tests (requiring real MongoDB + Qdrant) nightly or on PR to main.

---

*Document generated: 2026-03-27*
*Based on codebase analysis of `llm-therapist` monorepo*
*Assumptions are labeled inline throughout the document*
