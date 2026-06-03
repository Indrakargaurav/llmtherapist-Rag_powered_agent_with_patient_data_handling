import sys
from pathlib import Path

# Allow importing llmmcp (sibling of llmservice) for Retriever/RAG tool calls
_repo_root = Path(__file__).resolve().parents[2]
if _repo_root.exists() and str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

import os
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api import routes_admin, routes_auth, routes_chat, routes_documents, routes_health, routes_patients, routes_sessions
from app.config import get_settings
from app.logging_config import configure_logging
from app.services.graph import get_graph_app


def create_app() -> FastAPI:
    configure_logging()
    settings = get_settings()

    app = FastAPI(
        title="LLM‑Therapist Service",
        version="0.1.0",
        description="Backend service (FastAPI + LangGraph) for LLM‑Therapist.",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_origin, "http://localhost:8000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Log 422 validation errors so we can debug upload issues
    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        logger = logging.getLogger("app.validation")
        logger.error(f"422 Validation Error on {request.method} {request.url.path}: {exc.errors()}")
        return JSONResponse(status_code=422, content={"detail": exc.errors()})

    app.include_router(routes_health.router)
    app.include_router(routes_auth.router)
    app.include_router(routes_admin.router)
    app.include_router(routes_chat.router)
    app.include_router(routes_documents.router)
    app.include_router(routes_sessions.router)
    app.include_router(routes_patients.router)

    # Serve frontend static export (single-container deployment)
    static_dir = os.environ.get("STATIC_DIR", "")
    if static_dir and os.path.isdir(static_dir):
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")

    @app.on_event("startup")
    def _on_startup() -> None:
        # So llmmcp.patient_tools / knowledge_tools use same config as llmservice
        s = get_settings()
        os.environ.setdefault("MONGO_URI", s.mongo_uri)
        os.environ.setdefault("MONGO_DB_NAME", s.mongo_db_name)
        os.environ.setdefault("CHROMA_PERSIST_DIR", s.chroma_persist_dir)
        if s.qdrant_url:
            os.environ.setdefault("QDRANT_URL", s.qdrant_url)
        if s.qdrant_api_key:
            os.environ.setdefault("QDRANT_API_KEY", s.qdrant_api_key)
        os.environ.setdefault("QDRANT_COLLECTION", s.qdrant_collection)
        if s.openai_api_key:
            os.environ.setdefault("OPENAI_API_KEY", s.openai_api_key)
        get_graph_app()
        from app.db.users import ensure_indexes, ensure_admin_user
        ensure_indexes()
        ensure_admin_user()

    return app


app = create_app()

