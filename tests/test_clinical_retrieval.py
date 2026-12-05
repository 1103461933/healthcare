import pytest

from app.services import clinical_retrieval
from app.services.clinical_retrieval import ClinicalDataRetriever, _compact_resource


class FakeFHIRClient:
    async def find_patient(self, patient_reference):
        assert patient_reference == "PAT-SYN-005"
        return {"resourceType": "Patient", "id": "patient-123"}

    async def search_patient_resources(self, resource_type, patient_id, count):
        assert patient_id == "patient-123"
        assert count == 100
        if resource_type == "Condition":
            return [{
                "resourceType": "Condition",
                "id": "condition-1",
                "code": {"text": "Type 2 diabetes mellitus"},
                "subject": {"reference": "Patient/patient-123"},
                "text": {"div": "must not be returned"},
            }]
        return []


@pytest.mark.asyncio
async def test_get_fhir_clinical_records_is_scoped_to_patient():
    retriever = ClinicalDataRetriever(
        fhir_client=FakeFHIRClient(),
        patient_reference="PAT-SYN-005",
    )

    result = await retriever.get_fhir_clinical_records()

    assert result["patient_found"] is True
    assert result["patient_reference"] == "PAT-SYN-005"
    assert result["fhir_patient_id"] == "patient-123"
    assert result["record_count"] == 1
    assert result["records"][0]["id"] == "condition-1"
    assert "text" not in result["records"][0]


@pytest.mark.asyncio
async def test_missing_patient_returns_no_records():
    class MissingPatientFHIR:
        async def find_patient(self, patient_reference):
            return None

    retriever = ClinicalDataRetriever(
        fhir_client=MissingPatientFHIR(),
        patient_reference="PAT-UNKNOWN",
    )

    result = await retriever.get_fhir_clinical_records()

    assert result == {
        "patient_found": False,
        "patient_reference": "PAT-UNKNOWN",
        "records": [],
    }


@pytest.mark.asyncio
async def test_saved_abstractions_are_limited_and_patient_scoped(monkeypatch):
    async def fake_get_patient_abstractions(patient_reference, limit):
        assert patient_reference == "PAT-SYN-005"
        assert limit == 5
        return [{
            "id": "abc",
            "created_at": "2026-12-05T10:00:00+00:00",
            "status": "completed",
            "result": {"clinical_summary": "Synthetic summary"},
        }]

    monkeypatch.setattr(
        clinical_retrieval,
        "_load_patient_abstractions",
        fake_get_patient_abstractions,
    )

    retriever = ClinicalDataRetriever(
        fhir_client=FakeFHIRClient(),
        patient_reference="PAT-SYN-005",
    )
    result = await retriever.get_saved_abstractions()

    assert result["count"] == 1
    assert result["abstractions"][0]["result"]["clinical_summary"] == "Synthetic summary"


def test_fhir_resource_projection_excludes_unapproved_fields():
    result = _compact_resource({
        "resourceType": "Observation",
        "id": "obs-1",
        "valueString": "7.2",
        "text": {"div": "narrative should be omitted"},
        "meta": {"versionId": "3"},
    })

    assert result == {
        "resourceType": "Observation",
        "id": "obs-1",
        "valueString": "7.2",
    }
