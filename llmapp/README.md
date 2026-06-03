# llmapp — LLM-Therapist Frontend

Next.js + TypeScript frontend for LLM-Therapist. All requests go to llmservice; the Master Agent handles them.

## Setup

```bash
npm install
cp .env.local.example .env.local
# Edit .env.local: set NEXT_PUBLIC_API_URL to your backend URL (default http://localhost:8000)
```

## Run

- **Dev:** `npm run dev` — app at http://localhost:3000; ensure llmservice is at `NEXT_PUBLIC_API_URL`.
- **Build (static export):** `npm run build` — output in `out/` for serving by FastAPI in single-container deployment.

## Endpoints used

- `POST /chat` — send `{ user_query, patient_id? }`, get `{ answer, retrieved_snippets?, safety_flags? }`.
- `GET /patients/{id}` — patient profile (optional).
- `GET /health` — backend health check.
