from app.trials.eligibility_parser import parse_eligibility_criteria
from app.trials.matching import _evaluate_criterion


SUNRISE_TEXT = """
Inclusion Criteria:
1. Age ≥18 years of age at the time of signing the informed consent.
2. Body mass index (BMI) ≥ 27 kg/m2
3. Have Type 2 Diabetes Mellitus according to the American Diabetes Association (See Section 12.5), with HbA1c ≥ 7% to ≤ 11% at screening, on stable therapy for the last 3 months prior to Screening. Participants with HbA1c between 6.5%-6.9% or 11.0%-11.5% are allowed to have a single HbA1c retesting to confirm eligibility. Type 2 Diabetes Mellitus may be treated with diet/exercise alone or any oral glycemic-lowering agent (as per local labeling), EXCEPT for amylin analogues or dipeptidyl peptidase 4 (DPP-4) inhibitors or GLP-1R agonists or dual GLP-1/ glucose-dependent insulinotropic polypeptide (GIP) receptor agonists.
Exclusion Criteria:
1. Have Type 1 Diabetes Mellitus, history of ketoacidosis or hyperosmolar state/coma or any other types of diabetes except Type 2 Diabetes Mellitus (T2DM)
"""


def _by_description(criteria, prefix):
    return next(item for item in criteria if item["description"].startswith(prefix))


def test_parser_version_and_age_consent_is_not_separate_unknown():
    parsed = parse_eligibility_criteria(SUNRISE_TEXT)
    assert parsed["parser_version"] == "8.1.7"
    age = _by_description(parsed["inclusion_criteria"], "Age at least")
    assert age["type"] == "age_min"
    assert age["min"] == 18
    assert not any("informed consent" in item["description"].lower()
                   for item in parsed["unsupported_criteria"])


def test_bmi_requirement_is_parsed_as_atomic_criterion():
    parsed = parse_eligibility_criteria(SUNRISE_TEXT)
    bmi = _by_description(parsed["inclusion_criteria"], "Body mass index")
    assert bmi["type"] == "bmi_min"
    assert bmi["value"] == 27.0
    assert bmi["unit"] == "kg/m2"


def test_inclusion_compound_contains_atomic_components():
    parsed = parse_eligibility_criteria(SUNRISE_TEXT)
    compound = next(
        item for item in parsed["inclusion_criteria"]
        if item["type"] == "all_of"
    )
    component_types = [item["type"] for item in compound["components"]]
    assert "treatment_duration" in component_types
    assert "medication_not_present" in component_types
    assert "lab_range" in component_types
    assert "diagnosis_present" in component_types
    assert all(len(item["description"]) < len(compound["description"])
               for item in compound["components"] if item["type"] != "unsupported")


def test_prohibited_medication_classes_are_extracted():
    parsed = parse_eligibility_criteria(SUNRISE_TEXT)
    compound = next(item for item in parsed["inclusion_criteria"] if item["type"] == "all_of")
    medication = next(item for item in compound["components"] if item["type"] == "medication_not_present")
    assert set(medication["prohibited_classes"]) == {
        "amylin analogue", "DPP-4 inhibitor", "GLP-1 agonist", "dual GLP-1/GIP agonist"
    }


def test_diabetes_exclusion_uses_any_of_semantics_and_atomic_descriptions():
    parsed = parse_eligibility_criteria(SUNRISE_TEXT)
    exclusion = parsed["exclusion_criteria"][0]
    assert exclusion["type"] == "any_of"
    assert exclusion["operator"] == "OR"
    assert len(exclusion["components"]) == 4
    assert all(item["type"] == "diagnosis_present" for item in exclusion["components"])
    assert all(len(item["description"]) < len(exclusion["description"])
               for item in exclusion["components"])


def test_any_of_triggers_if_one_exclusion_alternative_is_documented():
    criterion = {
        "id": "EXC-001",
        "description": "Type 1 diabetes or ketoacidosis",
        "type": "any_of",
        "operator": "OR",
        "components": [
            {"id": "EXC-001.1", "description": "Type 1 diabetes",
             "type": "diagnosis_present", "value": "type 1 diabetes mellitus"},
            {"id": "EXC-001.2", "description": "Ketoacidosis",
             "type": "diagnosis_present", "value": "ketoacidosis"},
        ],
    }
    facts = {"diagnoses": ["type 1 diabetes mellitus"], "medications": [],
             "allergies": [], "labs": []}
    result = _evaluate_criterion(criterion, facts, None, [])
    assert result["status"] == "met"


def test_any_of_is_not_cleared_by_missing_records():
    criterion = {
        "id": "EXC-001",
        "description": "Type 1 diabetes or ketoacidosis",
        "type": "any_of",
        "operator": "OR",
        "components": [
            {"id": "EXC-001.1", "description": "Type 1 diabetes",
             "type": "diagnosis_present", "value": "type 1 diabetes mellitus"},
            {"id": "EXC-001.2", "description": "Ketoacidosis",
             "type": "diagnosis_present", "value": "ketoacidosis"},
        ],
    }
    facts = {"diagnoses": ["type 2 diabetes mellitus"], "medications": [],
             "allergies": [], "labs": []}
    result = _evaluate_criterion(criterion, facts, None, [])
    assert result["status"] == "unknown"


def test_any_of_clears_only_when_every_alternative_has_explicit_negative_evidence():
    criterion = {
        "id": "EXC-001",
        "description": "Type 1 diabetes or ketoacidosis",
        "type": "any_of",
        "operator": "OR",
        "components": [
            {"id": "EXC-001.1", "description": "Type 1 diabetes",
             "type": "diagnosis_present", "value": "type 1 diabetes mellitus"},
            {"id": "EXC-001.2", "description": "Ketoacidosis",
             "type": "diagnosis_present", "value": "ketoacidosis"},
        ],
    }
    facts = {"diagnoses": ["type 2 diabetes mellitus"], "medications": [],
             "allergies": [], "labs": []}
    context = [{"text": "No history of type 1 diabetes mellitus. No history of ketoacidosis."}]
    result = _evaluate_criterion(criterion, facts, None, context)
    assert result["status"] == "not_met"


def test_prohibited_medication_inclusion_condition_fails_when_drug_is_documented():
    criterion = {
        "id": "INC-004",
        "description": "No DPP-4 inhibitor",
        "type": "medication_not_present",
        "prohibited_classes": ["DPP-4 inhibitor"],
    }
    facts = {"diagnoses": [], "medications": ["sitagliptin 100 mg"],
             "allergies": [], "labs": []}
    result = _evaluate_criterion(criterion, facts, None, [])
    assert result["status"] == "not_met"


def test_absence_of_prohibited_drug_remains_unknown_if_medication_list_incomplete():
    criterion = {
        "id": "INC-004",
        "description": "No DPP-4 inhibitor",
        "type": "medication_not_present",
        "prohibited_classes": ["DPP-4 inhibitor"],
    }
    facts = {"diagnoses": [], "medications": ["metformin 500 mg"],
             "allergies": [], "labs": []}
    result = _evaluate_criterion(criterion, facts, None, [])
    assert result["status"] == "unknown"


def test_all_of_requires_every_required_component():
    criterion = {
        "id": "INC-001",
        "description": "T2D and HbA1c range",
        "type": "all_of",
        "operator": "AND",
        "components": [
            {"id": "INC-001.1", "description": "T2D",
             "type": "diagnosis_present", "value": "type 2 diabetes mellitus"},
            {"id": "INC-001.2", "description": "HbA1c range",
             "type": "lab_range", "test": "hba1c", "min": 7, "max": 11, "unit": "%"},
        ],
    }
    facts = {"diagnoses": ["type 2 diabetes mellitus"], "medications": [],
             "allergies": [], "labs": []}
    result = _evaluate_criterion(criterion, facts, None, [])
    assert result["status"] == "unknown"


def test_positive_rag_diagnosis_evidence_is_used_without_overriding_negation():
    criterion = {
        "id": "EXC-002.1",
        "description": "History of ketoacidosis",
        "type": "diagnosis_present",
        "value": "ketoacidosis",
    }
    facts = {"diagnoses": [], "medications": [], "allergies": [], "labs": []}
    positive = _evaluate_criterion(
        criterion, facts, None,
        [{"text": "The patient has a documented history of diabetic ketoacidosis."}],
    )
    negative = _evaluate_criterion(
        criterion, facts, None,
        [{"text": "The patient has no history of ketoacidosis."}],
    )
    assert positive["status"] == "met"
    assert negative["status"] == "not_met"
