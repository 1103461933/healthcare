from uuid import UUID
from pydantic import BaseModel, Field, field_validator


class RealClinicalTrialMatchRequest(BaseModel):
    patient_reference: str = Field(min_length=1, max_length=128)
    nct_id: str = Field(min_length=11, max_length=11, pattern=r"(?i)^NCT\d{8}$")

    @field_validator("patient_reference")
    @classmethod
    def clean_patient_reference(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("patient_reference cannot be blank.")
        return value

    @field_validator("nct_id")
    @classmethod
    def normalize_nct_id(cls, value: str) -> str:
        return value.strip().upper()


class RealClinicalTrialMatchResponse(BaseModel):
    match_run_id: UUID
    patient_reference: str
    nct_id: str
    status: str
    result: dict
