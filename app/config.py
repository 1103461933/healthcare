
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
    )

    # =========================================================
    # Google Cloud / Vertex AI
    # =========================================================

    google_cloud_project: str | None = None
    google_cloud_location: str = "global"
    gemini_model: str = "gemini-3.8-flash"

    # =========================================================
    # Google Cloud Storage - Original Clinical Documents
    # =========================================================

    gcs_documents_bucket: str | None = None

    # =========================================================
    # Google Document AI - OCR
    # =========================================================

    document_ai_location: str = "us"
    document_ai_processor_id: str | None = None

    # =========================================================
    # Google Cloud Healthcare API - FHIR
    # =========================================================

    fhir_backend: Literal["hapi", "gcp"] = "hapi"

    hapi_fhir_base_url: str = "http://localhost:8081/fhir"

    google_cloud_fhir_base_url: str | None = None

    # =========================================================
    # API Security
    # =========================================================

    chat_api_key: str | None = None

    # =========================================================
    # PostgreSQL
    # =========================================================

    # DATABASE_URL is configured through Docker Compose.
    # Keep database connection configuration in the existing
    # database module.

    # =========================================================
    # Qdrant - Vector Database
    # =========================================================

    qdrant_url: str = "http://localhost:6333"

    qdrant_collection: str = "clinical_documents"

    # =========================================================
    # Vertex AI Embeddings
    # =========================================================

    embedding_model: str = "gemini-embedding-001"

    embedding_dimensions: int = 768

    embedding_location: str = "us-central1"


settings = Settings()
