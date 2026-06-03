# Single-container image: llmapp (static) + llmservice (FastAPI) + llmmcp (in-process tools)
# Deploy on one EC2; MongoDB via MONGO_URI (sibling container or Atlas).

# ---- Stage 1: Build frontend ----
FROM node:20-alpine AS frontend
WORKDIR /build
COPY llmapp/package.json llmapp/package-lock.json* ./
RUN npm ci --omit=dev 2>/dev/null || npm install --omit=dev
COPY llmapp/ ./
RUN npm run build

# ---- Stage 2: Backend + MCP tools ----
FROM python:3.12-slim AS backend
WORKDIR /app
# llmservice
COPY llmservice/requirements.txt llmservice/
RUN pip install --no-cache-dir -r llmservice/requirements.txt
COPY llmservice/ ./llmservice/
# llmmcp (patient_tools, knowledge_tools, crypto_utils, patientmcp, knowledgemcp)
COPY llmmcp/requirements.txt llmmcp/
RUN pip install --no-cache-dir -r llmmcp/requirements.txt
COPY llmmcp/ ./llmmcp/

# ---- Final ----
FROM python:3.12-slim
WORKDIR /app
# Python deps (llmservice + llmmcp)
COPY --from=backend /app/llmservice/requirements.txt ./llmservice/
COPY --from=backend /app/llmmcp/requirements.txt ./llmmcp/
RUN pip install --no-cache-dir -r llmservice/requirements.txt -r llmmcp/requirements.txt
# App code: llmservice and llmmcp at /app so PYTHONPATH=/app works
COPY --from=backend /app/llmservice/ ./llmservice/
COPY --from=backend /app/llmmcp/ ./llmmcp/
# Frontend static export (Next.js out/)
COPY --from=frontend /build/out ./static

ENV PYTHONPATH=/app
ENV STATIC_DIR=/app/static

EXPOSE 8000
WORKDIR /app/llmservice
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
