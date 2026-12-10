from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class ClinicalTrialMatchRequest(BaseModel):
    patient_reference: str = Field(min_length=1, max_length=128)
    top_k: int = Field(default=10, ge=1, le=20)

    @field_validator("patient_reference")
    @classmethod
    def reject_blank_patient(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("patient_reference cannot be blank.")
        return value.strip()


class ClinicalTrialMatchResponse(BaseModel):
    match_run_id: UUID
    patient_reference: str
    status: str
    result: dict[str, Any]


class ClinicalTrialMatchRecordResponse(ClinicalTrialMatchResponse):
    created_at: str | None = None
