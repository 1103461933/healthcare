from uuid import uuid4

from pydantic import BaseModel, Field, field_validator


class ClinicalDocumentIngestRequest(BaseModel):
    patient_reference: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=200)
    document_type: str = Field(min_length=1, max_length=80)
    source: str | None = Field(default=None, max_length=200)
    document_id: str = Field(default_factory=lambda: str(uuid4()), max_length=128)
    content: str = Field(min_length=20, max_length=20000)

    @field_validator("patient_reference", "title", "document_type", "content")
    @classmethod
    def reject_blank_values(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("This field cannot be blank.")
        return value


class ClinicalDocumentIngestResponse(BaseModel):
    document_id: str
    patient_reference: str
    chunks_indexed: int
    collection: str
