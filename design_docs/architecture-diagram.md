# LLM-Therapist — Architecture Diagrams

---

## 1. System Overview

```mermaid
flowchart TB
    subgraph Client["Browser  —  llmapp  (Next.js 14 · TypeScript · Tailwind)"]
        UI["Chat UI · /login · /signup · /forgot-password · /reset-password\nJWT stored in localStorage · File attachments (base64, max 5 × 10 MB)"]
    end

    subgraph Container["Single Docker Container"]

        subgraph API["FastAPI Backend  —  llmservice"]
            R_AUTH["/auth/*\nSignup · Login · Forgot/Reset Password · /me"]
            R_CHAT["/chat\nMain workflow entry-point"]
            R_DOCS["/documents/*\nEncrypted patient file upload/download"]
            R_SESS["/chat/sessions\nPersistent conversation history"]
            R_ADM["/admin/*\nRAG knowledge-base upload"]
            R_HEALTH["/health\nLiveness probe"]
        end

        subgraph Workflow["LangGraph Tri-Agent Workflow  (graph.py)"]
            MA["① Master Agent\nClassify intent\nSet needs_patient_data / needs_rag\nDetect suicidal ideation (60+ keywords)"]
            MN["② Mongo Node\nFetch patient summary + vitals\nExtract document content\n(PDF→image, DOCX→text, audio→Whisper)"]
            RN["③ RAG Node\nEmbed augmented query\nVector search  k=5"]
            RG["④ Response Generator\nBuild context window\nCall LLM  (vision-capable)\nApply safety overrides"]

            MA -->|"needs_patient_data=T\nneeds_rag=T"| MN
            MN -->|"mongo_and_rag path"| RN
            MA -->|"needs_patient_data=T\nneeds_rag=F"| MN
            MN -->|"mongo_only path"| RG
            MA -->|"needs_patient_data=F\nneeds_rag=T"| RN
            RN --> RG
            MA -->|"neither"| RG
        end

        subgraph MCP["llmmcp  —  In-Process Tool Modules"]
            PT["patient_tools.py\nget_patient_summary()\nget_recent_vitals()\nget_patient_documents()\nget_patient_document_contents()\ningest_patient_files()"]
            KT["knowledge_tools.py\nsemantic_search_kb()\nget_document_by_id()"]
            CU["crypto_utils.py\nFernet decrypt on read\n(AES-128-CBC + HMAC)"]
        end

        R_CHAT --> Workflow
        MN --> PT
        RN --> KT
        PT --> CU
    end

    subgraph External["External Services"]
        MONGO[("MongoDB\nusers · patients · vitals\nchat_sessions · patient_documents\npatient_files · rag_ingested_files")]
        VS[("Qdrant  or  Chroma\nCollection: medical_kb\n384-dim vectors")]
        LLM["OpenRouter / OpenAI API\nqwen/qwen-2.5-72b-instruct\nChat Completions  (vision-capable)"]
        SMTP["SMTP / Gmail\nPassword-reset emails"]
        EMB["Sentence Transformers (local)\nall-MiniLM-L6-v2  384-dim\nNo API key required"]
        WHISPER["OpenAI Whisper (local)\nAudio / Video transcription"]
    end

    Client <-->|"HTTP/REST   Bearer JWT"| API
    R_AUTH <--> MONGO
    R_AUTH --> SMTP
    R_DOCS <--> MONGO
    R_SESS <--> MONGO
    R_ADM --> VS
    PT <--> MONGO
    KT <--> VS
    KT --> EMB
    MA -.->|"LLM routing (primary)\nKeyword heuristic (fallback)"| LLM
    RG --> LLM
    PT --> WHISPER
```

---

## 2. LangGraph Tri-Agent Workflow

```mermaid
flowchart TD
    START(["POST /chat\nuser_query · patient_id\nattachments? · conversation_history?"])

    START --> MA

    MA["① MASTER AGENT\napp/core/master_agent.py\n─────────────────────────\nLLM routing call → intent label\nFallback: keyword heuristics\nSuicidal ideation keyword scan\n─────────────────────────\nOUT: needs_patient_data · needs_rag\n      intent · safety_flags"]

    MA -->|"suicidal_ideation = True"| CRISIS
    CRISIS["CRISIS OVERRIDE\nReturn hardcoded hotlines\n(India · US · UK · AU · CA)\nLLM is never called"]
    CRISIS --> END

    MA -->|"Route decision"| COND{{"Routing\nCondition"}}

    COND -->|"both"| MN
    COND -->|"patient only"| MN2
    COND -->|"rag only"| RN2
    COND -->|"neither"| RG

    MN["② MONGO NODE\napp/core/mongo_node.py\n─────────────────────\nget_patient_summary()\nget_recent_vitals(window=24h)\nget_patient_document_contents()\n  PDF → PyMuPDF → PNG images\n  DOCX → paragraph text\n  Audio/Video → Whisper transcript\n─────────────────────\nOUT: patient_data"]
    MN --> RN

    RN["③ RAG NODE\napp/core/rag_node.py\n──────────────────────\nAugment query with patient context\nsemantic_search_kb(query, k=5)\nall-MiniLM-L6-v2 embedding (local)\nQdrant / Chroma vector search\n──────────────────────\nOUT: rag_context (id · text · score)"]
    RN --> RG

    MN2["② MONGO NODE\n(patient data only)"]
    MN2 --> RG

    RN2["③ RAG NODE\n(knowledge only)"]
    RN2 --> RG

    RG["④ RESPONSE GENERATOR\napp/core/response_generator.py\n────────────────────────────\nBuild system prompt + safety rules\nInject patient_data block\nInject rag_context snippets\nInject conversation history\nInline base64 images (vision model)\nCall OpenRouter / OpenAI completions\n────────────────────────────\nOUT: final_answer"]

    RG --> END(["ChatResponse\nanswer · patient_data\nretrieved_snippets · intent\nsafety_flags · session_id"])
```

---

## 3. Data & Auth Flow

```mermaid
sequenceDiagram
    actor User
    participant FE as Frontend (Next.js)
    participant API as FastAPI
    participant DB as MongoDB
    participant WF as LangGraph Workflow
    participant MCP as llmmcp Tools
    participant VS as Vector Store (Qdrant/Chroma)
    participant LLM as OpenRouter / OpenAI

    Note over User,LLM: Authentication
    User->>FE: Enter email + password
    FE->>API: POST /auth/login
    API->>DB: Lookup user, verify bcrypt hash
    DB-->>API: User record + patient_id
    API-->>FE: JWT (7-day) + name + patient_id
    FE->>FE: Store JWT in localStorage

    Note over User,LLM: Chat Request
    User->>FE: Type message (+ optional files)
    FE->>API: POST /chat {user_query, patient_id, attachments?, conversation_history?}
    API->>API: Validate Bearer JWT

    API->>WF: run_workflow(GraphState)

    WF->>LLM: Master Agent — route query
    LLM-->>WF: needs_patient_data, needs_rag, intent

    alt needs_patient_data
        WF->>MCP: get_patient_summary(patient_id)
        MCP->>DB: Query patients collection
        DB-->>MCP: Patient record (encrypted)
        MCP->>MCP: Fernet decrypt
        MCP-->>WF: patient_data

        WF->>MCP: get_recent_vitals(patient_id, 24h)
        MCP->>DB: Query vitals collection
        DB-->>MCP: Vitals time-series
        MCP-->>WF: vitals records
    end

    alt needs_rag
        WF->>MCP: semantic_search_kb(query, k=5)
        MCP->>MCP: Embed with all-MiniLM-L6-v2 (local)
        MCP->>VS: Vector similarity search
        VS-->>MCP: Top-5 chunks + scores
        MCP-->>WF: rag_context
    end

    WF->>LLM: Response Generator — chat completion\n(system prompt + patient_data + rag_context + history + images)
    LLM-->>WF: Generated answer

    WF-->>API: final_answer + metadata
    API->>DB: Persist to chat_sessions
    API-->>FE: ChatResponse {answer, sources, intent, safety_flags}
    FE-->>User: Display answer (+ collapsible Sources)
```

---

## 4. MongoDB Collections

```mermaid
erDiagram
    USERS {
        string email PK
        string name
        string password_hash
        string patient_id FK
        string reset_token
        datetime reset_code_expires
    }
    PATIENTS {
        string patient_id PK
        object demographics
        array conditions
    }
    VITALS {
        string patient_id FK
        datetime timestamp
        string blood_pressure
        int heart_rate
        float spo2
        float temperature
    }
    PATIENT_DOCUMENTS {
        string document_id PK
        string patient_id FK
        string filename
        string content_type
        binary content_encrypted
        datetime uploaded_at
    }
    CHAT_SESSIONS {
        string session_id PK
        string patient_id FK
        string title
        array messages
        datetime created_at
        datetime updated_at
    }
    RAG_INGESTED_FILES {
        string file_key PK
        string filename
        datetime ingested_at
    }

    USERS ||--|| PATIENTS : "has patient_id"
    PATIENTS ||--o{ VITALS : "has vitals"
    PATIENTS ||--o{ PATIENT_DOCUMENTS : "has documents"
    PATIENTS ||--o{ CHAT_SESSIONS : "has sessions"
```

---

## 5. Deployment Architecture

```mermaid
flowchart LR
    subgraph Build["Multi-Stage Docker Build"]
        S1["Stage 1: Node 20\nnpm run build → /out/\n(Next.js static export)"]
        S2["Stage 2: Python 3.12\npip install llmservice\npip install llmmcp"]
        S3["Final Image\n/app/static  ← Next.js out/\n/app/llmservice\n/app/llmmcp\nCMD: uvicorn app.main:app\n      --host 0.0.0.0 --port 8000"]
        S1 --> S3
        S2 --> S3
    end

    subgraph Runtime["Runtime (single container)"]
        PORT["Port 8000"]
        FASTAPI["FastAPI process\n├── /api/* → backend logic\n└── /* → static Next.js files"]
        PORT --> FASTAPI
    end

    subgraph Ext["External (managed separately)"]
        MONGO2[("MongoDB\natlas or self-hosted")]
        QDRANT2[("Qdrant Cloud\nor local Chroma")]
        OR["OpenRouter / OpenAI"]
        GM["Gmail SMTP"]
    end

    S3 --> Runtime
    FASTAPI <--> MONGO2
    FASTAPI <--> QDRANT2
    FASTAPI --> OR
    FASTAPI --> GM
```
