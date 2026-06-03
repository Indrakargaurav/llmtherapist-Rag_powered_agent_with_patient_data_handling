from functools import lru_cache
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application configuration loaded from environment variables or .env."""

    # Local MongoDB — single DB "llm-therapist" with: users, rag_ingested_files, patients, chat_sessions
    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db_name: str = "llm-therapist"

    # Response generator LLM (via OpenRouter — OpenAI-compatible)
    openai_api_key: str = ""
    openai_api_base: str = "https://openrouter.ai/api/v1"
    openai_model: str = "qwen/qwen-2.5-72b-instruct"
    openai_max_tokens: int = 2048

    frontend_origin: str = "http://localhost:3000"

    # Auth (JWT + email for forgot password)
    jwt_secret: str = "change-me-in-production-use-long-secret"
    jwt_algorithm: str = "HS256"
    # Patient document encryption (optional; if unset, derived from jwt_secret). Use a 32-byte base64url key for Fernet.
    document_encryption_key: str = ""
    access_token_expire_minutes: int = 60 * 24 * 7  # 7 days
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""

    # Vector store: Chroma (local) or Qdrant (cluster)
    chroma_persist_dir: str = "./chroma-data"
    qdrant_url: str = ""  # Qdrant cluster endpoint, e.g. https://xxx.qdrant.io or https://xxx.qdrant.io:6333
    qdrant_api_key: str = ""
    qdrant_collection: str = "medical_kb"

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        env_prefix = ""


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""

    return Settings()

