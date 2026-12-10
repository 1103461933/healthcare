from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class ClinicalWorkflowExecution(BaseModel):
    workflow_id: UUID
    patient_reference: str
    status: str
    stages: dict[str, str]
    result: dict[str, Any] | None = None
    errors: list[str] = Field(default_factory=list)
