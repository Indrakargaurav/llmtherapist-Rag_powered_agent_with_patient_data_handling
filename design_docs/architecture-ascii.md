# LLM-Therapist — Architecture Diagram

```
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
│                   LangGraph  TRI-AGENT  WORKFLOW                            │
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
```
