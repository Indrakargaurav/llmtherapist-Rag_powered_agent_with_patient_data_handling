# LLM-Therapist — Project Context

This file summarizes the full architecture and implementation so any future session (or human) can resume without losing context.

---

## 1. Project goal

**LLM-Therapist** is a RAG-based behavioral health assistant (from the paper "LLM-Therapist: A RAG-Based Multimodal Behavioral Therapist as Healthcare Assistant"). It uses:

- **Query Analyzer** → understands the user query and decides what data to fetch
- **Function Selector** → selects and calls tools to get patient data from MongoDB
- **RAG component** → retrieves knowledge from a vector DB to augment the answer
- **Master** → orchestrates the flow and generates the final response

Implementation is a **tri-agent** backend (Master, Retriever, RAG) plus a Next.js frontend, with tools in two FastMCP files. All three repos can be run as a **single Docker container** for deployment on one EC2 instance.

---

## 2. Repo layout (three “repos” in one monorepo)

| Repo      | Role | Tech |
|-----------|------|------|
| **llmapp** | Frontend | Next.js 14, TypeScript, Tailwind; static export for Docker |
| **llmservice** | Backend + agents | FastAPI, LangGraph, OpenAI chat completions |
| **llmmcp** | Tools only | FastMCP (patientmcp.py, knowledgemcp.py); used in-process by llmservice |

- **Config**: Single source of truth is **llmservice/.env** (no .env.example). All settings (Mongo, OpenAI, Qdrant) are read from there; llmservice startup pushes them into `os.environ` so llmmcp sees the same values.

---

## 3. Tri-agent architecture (LangGraph)

All agents live in **llmservice**. The graph is in `llmservice/app/services/graph.py`.

| Role | LangGraph node | File | What it does |
|------|----------------|------|----------------|
| **Master Agent (Query Analyzer)** | `master_agent` | `llmservice/app/core/master_agent.py` | Receives query, sets `needs_patient_data` and `needs_rag` (heuristic), sets safety flags (e.g. suicidality). Does **not** call DB or tools. |
| **Retriever Agent (Function Selector)** | `mongo_data` | `llmservice/app/core/mongo_node.py` | Invoked when patient data is needed. Calls **llmmcp.patient_tools** only: `get_patient_summary(patient_id)`, `get_recent_vitals(patient_id, window_hours)`. Writes `patient_data` into state. |
| **RAG Agent (Knowledge / RAG component)** | `rag` | `llmservice/app/core/rag_node.py` | Invoked when knowledge-base context is needed. Calls **llmmcp.knowledge_tools** only: `semantic_search_kb(query, k)`. Writes `rag_context` into state. |
| **Response (Master’s answer step)** | `response_generator` | `llmservice/app/core/response_generator.py` | Uses `patient_data` + `rag_context` + user query; one OpenAI chat completion with safety rules and disclaimers; writes `final_answer` to state. |

**Flow:**  
`master_agent` → (conditional) → `mongo_data` and/or `rag` → `response_generator` → END.

**State** (`llmservice/app/models/state.py`): `user_query`, `patient_id`, `needs_patient_data`, `needs_rag`, `patient_data`, `rag_context`, `final_answer`, `intent`, `safety_flags`.

**Entry from frontend:** `POST /chat` with `{ user_query, patient_id?, patient_name?, attachments? }` → when `attachments` present, **patient_id** and **patient_name** are required; files are ingested via **ingest_patient_files** into MongoDB, then `run_workflow(initial_state)` → returns `ChatResponse(answer, patient_data, retrieved_snippets, intent, safety_flags)`.

---

## 4. llmmcp — Tools (FastMCP)

Two FastMCP **files** (not separate server processes in the single-container setup). Tool **logic** is in shared modules; the MCP files expose that logic as FastMCP tools (for when running as MCP servers elsewhere).

| File | Purpose | Tools |
|------|---------|--------|
| **patientmcp.py** | Mongo retriever (patient data) | `get_patient_summary(patient_id)`, `get_recent_vitals(patient_id, window_hours=6)`, `ingest_patient_files(patient_id, patient_name, files)` |
| **knowledgemcp.py** | RAG / vector search | `semantic_search_kb(query, k=5)`, `get_document_by_id(id)` |

**Shared logic (used in-process by llmservice):**

- **patient_tools.py** — MongoDB access; reads `MONGO_URI`, `MONGO_DB_NAME` from env. Uses **crypto_utils.py** to decrypt patient data when `ENCRYPTION_KEY` is set. **ingest_patient_files(patient_id, patient_name, files)** stores files (and zip contents) in collection `patient_files`; **patient_id** and **patient_name** are required for every file/patient record.
- **knowledge_tools.py** — Vector search: if `QDRANT_URL` and `QDRANT_API_KEY` are set, uses **Qdrant** (OpenAI `text-embedding-3-small` for query); otherwise uses **Chroma** (local `CHROMA_PERSIST_DIR`, `CHROMA_COLLECTION`).
- **crypto_utils.py** — Application-level encryption (Fernet) for patient data at rest; decrypt in patient_tools when reading.

**Imports:** llmservice adds repo root to `sys.path` in `main.py` so it can `from llmmcp.patient_tools import ...` and `from llmmcp.knowledge_tools import ...`. Patient/Knowledge tools use `try/except` to import either `llmmcp.*` (when run from llmservice) or same-dir modules (when running MCP scripts from llmmcp folder).

---

## 5. Data stores

- **MongoDB**  
  - Patient and vitals data; **patient_files** collection for ingested files (patient_id, patient_name, filename, content, uploaded_at).  
  - **Connection:** Set in **llmservice/.env**: `MONGO_URI`, `MONGO_DB_NAME`.  
  - **Current intent:** Use **local MongoDB** (`mongodb://localhost:27017`) for now; switch to **Mongo Atlas** later by changing `MONGO_URI` in `.env` (e.g. `mongodb+srv://user:pass@cluster0.xxx.mongodb.net/llm_therapist?appName=Cluster0`).  
  - Only **patient_tools.py** (and thus Retriever Agent) talks to Mongo; **ingest_patient_files** requires **patient_id** and **patient_name** for every file record.

- **Vector store (RAG)**  
  - **Qdrant (cluster):** If `QDRANT_URL` and `QDRANT_API_KEY` are set in `.env`, knowledge_tools uses Qdrant; collection name `QDRANT_COLLECTION` (default `medical_kb`). Query is embedded with OpenAI `text-embedding-3-small`.  
  - **Chroma (local):** If Qdrant is not configured, Chroma is used; `CHROMA_PERSIST_DIR`, `CHROMA_COLLECTION` in env.  
  - Only **knowledge_tools.py** (and thus RAG Agent) talks to the vector store.

- **LLM**  
  - **OpenAI chat completions** for the final answer.  
  - Set in `.env`: `OPENAI_API_KEY`, optionally `OPENAI_API_BASE`, `OPENAI_MODEL` (default `gpt-4o-mini`).

---

## 6. Configuration (env)

**Single source:** `llmservice/.env`. No `.env.example`; all keys and URLs go in `.env`.

**Important variables:**

- `MONGO_URI` — Local: `mongodb://localhost:27017`. Atlas: `mongodb+srv://...`
- `MONGO_DB_NAME` — e.g. `llm_therapist`
- `OPENAI_API_KEY` — Required for chat (and for Qdrant embeddings when using Qdrant)
- `OPENAI_API_BASE`, `OPENAI_MODEL` — Optional overrides
- `QDRANT_URL`, `QDRANT_API_KEY` — When both set, RAG uses Qdrant cluster; otherwise Chroma
- `QDRANT_COLLECTION` — Default `medical_kb`
- `CHROMA_PERSIST_DIR`, `CHROMA_COLLECTION` — Used when not using Qdrant
- `ENCRYPTION_KEY` — Optional; when set, patient_tools decrypts sensitive fields (Fernet)
- `FRONTEND_ORIGIN` — CORS, e.g. `http://localhost:3000`

**Config class:** `llmservice/app/config.py` — `Settings` with `env_file = ".env"`. Startup in `main.py` copies these into `os.environ` so llmmcp reads the same values.

---

## 7. Frontend (llmapp)

- Next.js 14, TypeScript, Tailwind, App Router, `src/` layout.
- **Chat UI:** `llmapp/src/app/page.tsx` — message list, input, optional patient ID and patient name (required when attaching files), file/zip attachment support (max 5 files, 10MB each), “Check backend” (health), send to `POST /chat`, show answer and optional sources/safety.
- **API base URL:** `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`).
- **Build:** `output: 'export'` in `next.config.js` → static export in `out/` for the single-container image.

---

## 8. Single-container deployment

- **Dockerfile** at repo root: multi-stage build → Node builds llmapp static → Python stage with llmservice + llmmcp → final image with `/app/static` (frontend), `PYTHONPATH=/app`, `WORKDIR /app/llmservice`, `STATIC_DIR=/app/static`.  
- **Run:** `uvicorn app.main:app --host 0.0.0.0 --port 8000`. FastAPI serves API routes and mounts `StaticFiles` at `/` when `STATIC_DIR` is set.
- **docker-compose.yml** — Optional: mongo + llmservice; currently references `.env.example` (which was removed); for local Docker, point `env_file` at `./llmservice/.env` and set `MONGO_URI=mongodb://mongo:27017` if using the compose Mongo service.

---

## 9. Key file paths (quick reference)

```
llm-therapist/
├── context.md                 # This file
├── README.md
├── Dockerfile                 # Single-container image
├── docker-compose.yml
├── .dockerignore
├── llmapp/                    # Next.js frontend
│   ├── src/app/page.tsx       # Chat UI
│   ├── next.config.js         # output: 'export'
│   └── package.json
├── llmservice/
│   ├── .env                   # Only env file; local Mongo, OpenAI, Qdrant, etc.
│   ├── app/
│   │   ├── main.py            # FastAPI app; path setup; static mount; startup env
│   │   ├── config.py          # Settings from .env
│   │   ├── api/
│   │   │   ├── routes_chat.py # POST /chat → run_workflow
│   │   │   ├── routes_health.py
│   │   │   └── routes_patients.py
│   │   ├── core/
│   │   │   ├── master_agent.py    # Query Analyzer
│   │   │   ├── mongo_node.py      # Retriever Agent (patient_tools)
│   │   │   ├── rag_node.py        # RAG Agent (knowledge_tools)
│   │   │   └── response_generator.py
│   │   ├── services/graph.py  # LangGraph: master → mongo_data | rag → response_generator
│   │   ├── models/state.py    # GraphState
│   │   ├── models/schemas.py  # ChatRequest, ChatResponse, etc.
│   │   └── db/                # chroma.py, mongo.py (legacy/direct; agents use llmmcp)
│   └── requirements.txt
└── llmmcp/
    ├── patientmcp.py          # FastMCP server (patient tools)
    ├── patient_tools.py       # Mongo + decryption
    ├── knowledgemcp.py        # FastMCP server (knowledge tools)
    ├── knowledge_tools.py     # Chroma or Qdrant
    ├── crypto_utils.py        # Fernet encrypt/decrypt for patient data
    ├── __init__.py
    └── requirements.txt
```

---

## 10. Virtual environments

- **llmservice** and **llmmcp** each use a venv named **.venv**. Create with `python -m venv .venv` in each directory; see `llmservice/README_VENV.md` and `llmmcp/README_VENV.md`. Root `.gitignore` excludes `.venv/`.

## 11. Out of scope / later

- Auth/login (to be discussed).
- Multimodal input (images/video) beyond file/zip attachments.
- Fine-tuning the LLM.
- Replacing heuristic routing in the Master with LLM-based function-calling for tool selection (optional; documented in master_agent.py).

---

*Last context capture: tri-agent backend, llmapp + llmservice + llmmcp, .venv per repo, file/zip ingestion via ingest_patient_files (patient_id + patient_name required), local Mongo + optional Atlas, OpenAI chat, Qdrant or Chroma for RAG, single-container Docker, config via llmservice/.env only.*
