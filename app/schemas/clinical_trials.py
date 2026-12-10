from typing import Any
from pydantic import BaseModel, Field, field_validator


class ClinicalTrialsSearchRequest(BaseModel):
    condition: str = Field(min_length=2, max_length=160)
    intervention: str | None = Field(default=None, max_length=160)
    location: str | None = Field(default=None, max_length=120)
    status: str | None = Field(default="RECRUITING", max_length=40)
    page_size: int = Field(default=10, ge=1, le=50)
    page_token: str | None = Field(default=None, max_length=2048)

    @field_validator("condition", "intervention", "location")
    @classmethod
    def strip_values(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("status")
    @classmethod
    def validate_status(cls, value):
        if value is None or not value.strip():
            return None
        allowed = {
            "RECRUITING", "NOT_YET_RECRUITING", "ACTIVE_NOT_RECRUITING",
            "ENROLLING_BY_INVITATION", "SUSPENDED", "TERMINATED", "COMPLETED",
            "WITHDRAWN", "UNKNOWN",
        }
        normalized = value.strip().upper()
        if normalized not in allowed:
            raise ValueError("Unsupported ClinicalTrials.gov overall status.")
        return normalized


class ClinicalTrialsSearchResponse(BaseModel):
    source: str = "ClinicalTrials.gov API v2"
    total_count: int | None = None
    returned_count: int
    next_page_token: str | None = None
    studies: list[dict[str, Any]]
    disclaimer: str


class ClinicalTrialDetailResponse(BaseModel):
    source: str = "ClinicalTrials.gov API v2"
    study: dict[str, Any]
    disclaimer: str
