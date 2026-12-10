from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class ClinicalWorkflowRequest(BaseModel):
    patient_reference: str = Field(min_length=1, max_length=128)
    clinical_text: str = Field(min_length=20, max_length=30000)
    document_title: str = Field(
        default="Clinical workflow document",
        min_length=1,
        max_length=200,
    )
    document_type: str = Field(
        default="clinical_workflow",
        min_length=1,
        max_length=80,
    )
    workflow_id: UUID | None = None

    @field_validator(
        "patient_reference",
        "clinical_text",
        "document_title",
        "document_type",
    )
    @classmethod
    def reject_blank_values(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("This field cannot be blank.")
        return value


class ClinicalWorkflowResponse(BaseModel):
    workflow_id: UUID
    patient_reference: str
    status: str
    stages: dict[str, str]
    result: dict[str, Any] | None = None
    errors: list[str] = Field(default_factory=list)


class ClinicalWorkflowRecordResponse(ClinicalWorkflowResponse):
    created_at: str | None = None
    updated_at: str | None = None
