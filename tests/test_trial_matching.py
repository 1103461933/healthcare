import pytest

from app.trials.matching import (
    ClinicalTrialMatchingAgent,
    _collect_clinical_facts,
    _evaluate_criterion,
    _dedupe_rag_results,
)


class FakeFHIR:
    async def find_patient(self, patient_reference):
        return {"resourceType": "Patient", "id": "patient-1", "birthDate": "1980-01-01"}

    async def search_patient_resources(self, resource_type, patient_id, count=100):
        records = {
            "Condition": [
                {"resourceType": "Condition", "code": {"text": "Type 2 diabetes mellitus"}},
                {"resourceType": "Condition", "code": {"text": "Type 2 diabetes mellitus"}},
            ],
            "MedicationStatement": [
                {"resourceType": "MedicationStatement", "medicationCodeableConcept": {"text": "Metformin 500 mg"}},
                {"resourceType": "MedicationStatement", "medicationCodeableConcept": {"text": "Metformin 500 mg"}},
            ],
            "AllergyIntolerance": [],
            "Observation": [],
        }
        return records.get(resource_type, [])


class FakeRAG:
    async def search_documents(self, **kwargs):
        return {"results": [
            {
                "document_id": "doc-1",
                "title": "Synthetic progress note",
                "source": "synthetic-note.txt",
                "text": "Patient has Type 2 diabetes. Metformin 500 mg twice daily. HbA1c is recorded as 7.2 percent. The note does not document a previous adverse reaction to Metformin.",
                "score": 0.9,
            },
            {
                "document_id": "doc-2",
                "title": "Synthetic lab report",
                "source": "synthetic-lab.txt",
                "text": "Test: HbA1c Result: 7.2 percent.",
                "score": 0.8,
            },
        ], "result_count": 2}


@pytest.mark.asyncio
async def test_trial_matching_uses_rag_lab_evidence_and_deduplicates_fhir_facts():
    agent = ClinicalTrialMatchingAgent(fhir_client=FakeFHIR(), rag_agent=FakeRAG())
    result = await agent.match("PAT-SYN-005")

    assert result["patient_found"] is True
    assert result["patient_age"] is not None
    assert result["human_review_required"] is True
    assert result["clinical_facts"]["diagnoses"] == ["type 2 diabetes mellitus"]
    assert result["clinical_facts"]["medications"] == ["metformin 500 mg"]
    assert len(result["clinical_facts"]["labs"]) == 1
    assert result["clinical_facts"]["labs"][0]["value"] == 7.2
    assert result["clinical_facts"]["labs"][0]["source"] == "clinical_document_rag"

    dm_trial = next(x for x in result["matches"] if x["trial_id"] == "SYN-DM-001")
    hba1c = next(x for x in dm_trial["inclusion_criteria"] if x["criterion_id"] == "INC-002")
    assert hba1c["status"] == "met"
    assert dm_trial["assessment"] == "requires_more_information"  # Age and explicit negative diagnosis evidence remain unknown.


@pytest.mark.asyncio
async def test_absent_allergy_is_unknown_without_explicit_negative_statement():
    facts = _collect_clinical_facts([])
    criterion = {"id": "ALLERGY", "type": "allergy_absent", "value": "metformin", "description": "No explicit Metformin allergy"}
    context = [{"document_id": "doc", "text": "The note does not document a previous adverse reaction to Metformin."}]
    result = _evaluate_criterion(criterion, facts, None, context)
    assert result["status"] == "unknown"


@pytest.mark.asyncio
async def test_explicit_negative_allergy_statement_can_satisfy_absence_criterion():
    facts = _collect_clinical_facts([])
    criterion = {"id": "ALLERGY", "type": "allergy_absent", "value": "metformin", "description": "No known Metformin allergy"}
    context = [{"document_id": "doc", "text": "The patient reports no known allergy to Metformin."}]
    result = _evaluate_criterion(criterion, facts, None, context)
    assert result["status"] == "met"


@pytest.mark.asyncio
async def test_trial_matching_handles_unknown_lab_and_age():
    facts = _collect_clinical_facts([])
    age_result = _evaluate_criterion({"id": "AGE", "type": "age_range", "min": 18, "max": 75}, facts, None)
    lab_result = _evaluate_criterion({"id": "LAB", "type": "lab_range", "test": "hba1c", "min": 6.5, "max": 10}, facts, None)
    assert age_result["status"] == "unknown"
    assert lab_result["status"] == "unknown"


@pytest.mark.asyncio
async def test_trial_matching_rejects_missing_patient():
    class MissingFHIR(FakeFHIR):
        async def find_patient(self, patient_reference):
            return None

    agent = ClinicalTrialMatchingAgent(fhir_client=MissingFHIR(), rag_agent=FakeRAG())
    with pytest.raises(LookupError):
        await agent.match("PAT-UNKNOWN")


@pytest.mark.asyncio
async def test_real_trial_catalog_can_be_matched_without_replacing_synthetic_catalog():
    trial = {
        "trial_id": "NCT00000001",
        "title": "Synthetic API-shaped study",
        "status": "RECRUITING",
        "condition": "Type 2 diabetes mellitus",
        "summary": "Test only",
        "source_url": "https://clinicaltrials.gov/study/NCT00000001",
        "inclusion_criteria": [
            {"id": "INC-001", "type": "diagnosis_present", "value": "type 2 diabetes mellitus", "description": "Type 2 diabetes"},
            {"id": "INC-002", "type": "lab_range", "test": "hba1c", "min": 6.5, "max": 10.0, "unit": "%", "description": "HbA1c range"},
        ],
        "exclusion_criteria": [
            {"id": "EXC-001", "type": "diagnosis_present", "value": "type 1 diabetes mellitus", "description": "Type 1 diabetes"},
        ],
    }
    agent = ClinicalTrialMatchingAgent(fhir_client=FakeFHIR(), rag_agent=FakeRAG())
    result = await agent.match("PAT-SYN-005", catalog=[trial], catalog_type="clinicaltrials.gov")

    assert result["catalog_type"] == "clinicaltrials.gov"
    assert result["matches"][0]["trial_id"] == "NCT00000001"
    assert result["matches"][0]["source_url"] == trial["source_url"]
    assert result["matches"][0]["inclusion_criteria"][1]["status"] == "met"
    assert result["matches"][0]["exclusion_criteria"][0]["status"] == "unknown"
    assert result["matches"][0]["assessment"] == "requires_more_information"


def test_exclusion_diagnosis_can_be_cleared_by_explicit_negative_evidence():
    facts = _collect_clinical_facts([])
    criterion = {
        "id": "EXC-T1D",
        "type": "diagnosis_present",
        "value": "type 1 diabetes mellitus",
        "description": "Type 1 diabetes mellitus",
    }
    context = [{
        "document_id": "doc-negative",
        "text": "The patient has no history of type 1 diabetes mellitus.",
    }]
    result = _evaluate_criterion(criterion, facts, None, context)
    assert result["status"] == "not_met"


def test_structured_age_maximum_is_evaluated():
    facts = _collect_clinical_facts([])
    result = _evaluate_criterion(
        {"id": "AGE-MAX", "type": "age_max", "max": 75},
        facts,
        46,
    )
    assert result["status"] == "met"


def test_rag_deduplication_merges_provenance_for_identical_text():
    text = "Patient has Type 2 diabetes mellitus."
    results = _dedupe_rag_results([
        {"document_id": "doc-a", "title": "Note A", "source": "a.txt", "text": text, "score": 0.8},
        {"document_id": "doc-b", "title": "Note B", "source": "b.txt", "text": text, "score": 0.9},
    ])
    assert len(results) == 1
    assert results[0]["score"] == 0.9
    assert {x["document_id"] for x in results[0]["source_documents"]} == {"doc-a", "doc-b"}


@pytest.mark.asyncio
async def test_matching_score_uses_unique_semantic_criteria_and_exposes_breakdown():
    trial = {
        "trial_id": "NCT00000002",
        "title": "Duplicate criteria test",
        "inclusion_criteria": [
            {"id": "INC-1", "type": "diagnosis_present", "value": "type 2 diabetes mellitus", "description": "T2D"},
            {"id": "INC-2", "type": "diagnosis_present", "value": "type 2 diabetes mellitus", "description": "Repeated T2D wording"},
            {"id": "INC-3", "type": "lab_range", "test": "hba1c", "min": 7, "max": 11, "unit": "%", "description": "HbA1c range"},
        ],
        "exclusion_criteria": [],
    }
    agent = ClinicalTrialMatchingAgent(fhir_client=FakeFHIR(), rag_agent=FakeRAG())
    result = await agent.match("PAT-SYN-005", catalog=[trial], catalog_type="clinicaltrials.gov")
    match = result["matches"][0]
    assert len(match["inclusion_criteria"]) == 2
    assert match["criteria_summary"]["criteria_total"] == 2
    assert match["criteria_summary"]["evidence_coverage_numerator"] == 2
    assert match["criteria_summary"]["evidence_coverage_denominator"] == 2
    assert match["matching_score"] == 100


def test_compound_criterion_remains_unknown_when_only_hba1c_and_diagnosis_are_known():
    facts = {
        "diagnoses": ["type 2 diabetes mellitus"],
        "medications": ["metformin 500 mg twice daily"],
        "allergies": [],
        "labs": [{"name": "hba1c", "value": 7.2, "unit": "%", "source": "clinical_document_rag"}],
    }
    criterion = {
        "id": "INC-COMPOUND",
        "type": "all_of",
        "description": "T2D, HbA1c 7-11%, stable therapy for 3 months",
        "components": [
            {"id": "INC-COMPOUND.1", "type": "diagnosis_present", "value": "type 2 diabetes mellitus", "description": "T2D"},
            {"id": "INC-COMPOUND.2", "type": "lab_range", "test": "hba1c", "min": 7, "max": 11, "unit": "%", "description": "HbA1c 7-11%"},
            {"id": "INC-COMPOUND.3", "type": "unsupported", "description": "stable therapy for the last 3 months"},
        ],
    }
    result = _evaluate_criterion(criterion, facts, 46, [])
    assert result["status"] == "unknown"
    assert [component["status"] for component in result["components"]] == ["met", "met", "unknown"]
    assert "stable therapy" in result["reason"]


def test_bmi_min_requires_explicit_patient_measurement():
    facts = {"diagnoses": [], "medications": [], "allergies": [], "labs": []}
    criterion = {"id": "BMI", "type": "bmi_min", "value": 27, "unit": "kg/m2"}
    assert _evaluate_criterion(criterion, facts, None, [])["status"] == "unknown"
    facts["labs"] = [{"name": "bmi", "value": 29.1, "unit": ""}]
    assert _evaluate_criterion(criterion, facts, None, [])["status"] == "unknown"
    facts["labs"] = [{"name": "bmi", "value": 29.1, "unit": "kg/m2"}]
    assert _evaluate_criterion(criterion, facts, None, [])["status"] == "met"


def test_treatment_duration_requires_explicit_documentation():
    facts = {"diagnoses": [], "medications": ["metformin"], "allergies": [], "labs": []}
    criterion = {"id": "DURATION", "type": "treatment_duration", "min_months": 3}
    assert _evaluate_criterion(criterion, facts, None, [])["status"] == "unknown"
    context = [{"document_id": "note-1", "text": "Stable therapy for the last 4 months."}]
    assert _evaluate_criterion(criterion, facts, None, context)["status"] == "met"


def test_any_of_compound_is_met_when_one_exclusion_component_is_confirmed():
    facts = {"diagnoses": ["type 1 diabetes mellitus"], "medications": [], "allergies": [], "labs": []}
    criterion = {
        "id": "EXC-OR", "type": "all_of", "operator": "OR",
        "components": [
            {"id": "T1D", "type": "diagnosis_present", "value": "type 1 diabetes mellitus"},
            {"id": "KETO", "type": "unsupported", "description": "history of ketoacidosis"},
        ],
    }
    assert _evaluate_criterion(criterion, facts, None, [])["status"] == "met"


def test_rag_bmi_extraction_keeps_explicit_unit():
    from app.trials.matching import _extract_rag_labs
    facts = _extract_rag_labs([{
        "document_id": "bmi-note",
        "text": "Patient BMI is 29.1 kg/m2.",
        "score": 0.8,
    }])
    assert facts == [{
        "name": "bmi",
        "value": 29.1,
        "unit": "kg/m2",
        "source": "clinical_document_rag",
        "document_id": "bmi-note",
        "title": None,
        "source_documents": [{
            "document_id": "bmi-note", "title": None, "source": None
        }],
        "evidence_text": "BMI is 29.1 kg/m2",
    }]
