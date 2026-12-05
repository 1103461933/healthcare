from typing import Literal

from pydantic import BaseModel, Field


class Diagnosis(BaseModel):
    name: str
    evidence: str | None = None
    confidence: float = Field(ge=0, le=1)


class Medication(BaseModel):
    name: str
    dosage: str | None = None
    frequency: str | None = None
    evidence: str | None = None


class Allergy(BaseModel):
    substance: str
    clinical_status: Literal["active", "inactive", "resolved"] | None = None
    reaction: str | None = None
    evidence: str | None = None


class LaboratoryResult(BaseModel):
    test_name: str
    value: str | None = None
    unit: str | None = None
    reference_range: str | None = None
    evidence: str | None = None


class ClinicalAbstraction(BaseModel):
    patient_reference: str | None = None
    clinical_summary: str
    diagnoses: list[Diagnosis] = Field(default_factory=list)
    medications: list[Medication] = Field(default_factory=list)
    allergies: list[Allergy] = Field(default_factory=list)
    laboratory_results: list[LaboratoryResult] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    requires_human_review: bool = True
