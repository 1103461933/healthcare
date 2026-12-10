
from uuid import UUID

from pydantic import BaseModel, Field


class ClinicalDocumentUploadResponse(BaseModel):
    document_id: str
    patient_reference: str

    filename: str
    file_type: str

    page_count: int | None = None
    extraction_method: str
    extracted_characters: int

    chunks_indexed: int
    collection: str

    # Original document storage
    storage_uri: str
    sha256: str

    # Unified Clinical AI workflow
    workflow_id: UUID
    workflow_status: str
    workflow_stages: dict[str, str]
    workflow_errors: list[str] = Field(default_factory=list)

    # FHIR synchronization
    fhir_resources_synchronized: int | None = None
    fhir_sync_warnings: list[str] = Field(default_factory=list)

    # PostgreSQL persistence
    abstraction_id: str | None = None
