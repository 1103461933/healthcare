from datetime import datetime
from typing import Any

async def _load_patient_abstractions(patient_reference: str, limit: int):
    # Lazy import keeps retrieval projection tests independent from the DB driver.
    from app.database import get_patient_abstractions
    return await get_patient_abstractions(
        patient_reference=patient_reference,
        limit=limit,
    )


RESOURCE_TYPES = (
    "Condition",
    "MedicationStatement",
    "AllergyIntolerance",
    "Observation",
)

# Return only clinically relevant, allowlisted fields to the language model.
FHIR_FIELDS = (
    "resourceType",
    "id",
    "clinicalStatus",
    "verificationStatus",
    "code",
    "subject",
    "patient",
    "medicationCodeableConcept",
    "medicationReference",
    "dosage",
    "effectiveDateTime",
    "effectivePeriod",
    "issued",
    "valueQuantity",
    "valueString",
    "interpretation",
    "reaction",
    "onsetDateTime",
    "recordedDate",
)


def _compact_resource(resource: dict[str, Any]) -> dict[str, Any]:
    return {
        key: resource[key]
        for key in FHIR_FIELDS
        if key in resource
    }


def _json_safe(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_safe(v) for v in value]
    return value


class ClinicalDataRetriever:
    """Backend-owned retrieval. Patient scope is fixed by the API request."""

    def __init__(self, *, fhir_client, patient_reference: str):
        self.fhir_client = fhir_client
        self.patient_reference = patient_reference
        self.patient_id: str | None = None

    async def get_fhir_clinical_records(self) -> dict:
        patient = await self.fhir_client.find_patient(self.patient_reference)
        if not patient:
            return {
                "patient_found": False,
                "patient_reference": self.patient_reference,
                "records": [],
            }

        self.patient_id = str(patient["id"])
        records: list[dict] = []
        for resource_type in RESOURCE_TYPES:
            resources = await self.fhir_client.search_patient_resources(
                resource_type=resource_type,
                patient_id=self.patient_id,
                count=100,
            )
            records.extend(_compact_resource(item) for item in resources)

        return {
            "patient_found": True,
            "patient_reference": self.patient_reference,
            "fhir_patient_id": self.patient_id,
            "records": records,
            "record_count": len(records),
        }

    async def get_saved_abstractions(self) -> dict:
        records = await _load_patient_abstractions(
            patient_reference=self.patient_reference,
            limit=5,
        )
        return {
            "patient_reference": self.patient_reference,
            "abstractions": [
                {
                    "id": str(record["id"]),
                    "created_at": _json_safe(record["created_at"]),
                    "status": record["status"],
                    "result": _json_safe(record["result"]),
                }
                for record in records
            ],
            "count": len(records),
        }
