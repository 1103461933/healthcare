from app.trials.eligibility_parser import parse_eligibility_criteria


def test_parser_extracts_common_inclusion_and_exclusion_criteria():
    raw = """Inclusion Criteria:
    1. Age >=18 years of age at the time of signing the informed consent.
    2. Have Type 2 Diabetes Mellitus, with HbA1c >= 7% to <= 11% at screening, on stable therapy for the last 3 months.

    Exclusion Criteria:
    1. Have Type 1 Diabetes Mellitus.
    2. Age <18 years.
    3. Known hypersensitivity to Metformin.
    """
    parsed = parse_eligibility_criteria(raw)
    inclusion_types = [item["type"] for item in parsed["inclusion_criteria"]]
    exclusion_types = [item["type"] for item in parsed["exclusion_criteria"]]

    assert inclusion_types == ["age_min", "all_of"]
    age_criterion = parsed["inclusion_criteria"][0]
    assert age_criterion["type"] == "age_min"
    assert age_criterion["min"] == 18

    second_components = parsed["inclusion_criteria"][1]["components"]
    assert {"diagnosis_present", "lab_range", "treatment_duration"} <= {
        item["type"] for item in second_components
    }
    lab = next(item for item in second_components if item["type"] == "lab_range")
    assert (lab["min"], lab["max"], lab["unit"]) == (7.0, 11.0, "%")

    assert "diagnosis_present" in exclusion_types
    assert "age_lt" in exclusion_types
    age_exclusion = next(
        item for item in parsed["exclusion_criteria"] if item["type"] == "age_lt"
    )
    assert age_exclusion["value"] == 18
    assert "allergy_present" in exclusion_types
    # Consent timing is attached to the age criterion, not retained as an unsupported atom.


def test_parser_keeps_unrecognized_criteria_as_unknown():
    parsed = parse_eligibility_criteria(
        "Inclusion Criteria:\nBMI >= 27 kg/m2.\n"
        "Exclusion Criteria:\nPregnancy or breastfeeding."
    )
    assert any(item["type"] == "bmi_min" for item in parsed["inclusion_criteria"])
    assert all(item["type"] == "unsupported" for item in parsed["exclusion_criteria"])


def test_parser_handles_missing_eligibility_text():
    parsed = parse_eligibility_criteria(None)
    assert parsed["inclusion_criteria"][0]["type"] == "unsupported"
    assert parsed["unsupported_criteria"]


def test_parser_does_not_misread_type_two_exception_as_exclusion():
    parsed = parse_eligibility_criteria(
        "Exclusion Criteria:\nHave Type 1 Diabetes Mellitus or any other types of diabetes except Type 2 Diabetes Mellitus."
    )
    composite = parsed["exclusion_criteria"][0]
    assert composite["type"] == "any_of"
    assert composite["operator"] == "OR"
    diagnoses = [
        item.get("value")
        for item in composite.get("components", [])
        if item["type"] == "diagnosis_present"
    ]
    assert diagnoses == ["type 1 diabetes mellitus", "other diabetes type"]


def test_parser_816_deduplicates_subtype_diagnosis_and_keeps_only_unparsed_residual():
    raw = """Inclusion Criteria:
    1. Age ≥18 years of age at the time of signing the informed consent.
    2. Have Type 2 Diabetes Mellitus according to the American Diabetes Association, with HbA1c ≥ 7% to ≤ 11% at screening, on stable therapy for the last 3 months. Type 2 Diabetes Mellitus may be treated with oral agents EXCEPT DPP-4 inhibitors.
    Exclusion Criteria:
    1. Have Type 1 Diabetes Mellitus.
    """
    parsed = parse_eligibility_criteria(raw)
    assert parsed["parser_version"] == "8.1.7"

    inclusion = parsed["inclusion_criteria"]
    compound_components = inclusion[1]["components"]
    diagnoses = [x for x in compound_components if x["type"] == "diagnosis_present"]
    labs = [x for x in compound_components if x["type"] == "lab_range"]
    unsupported = parsed["unsupported_criteria"]

    assert inclusion[0]["type"] == "age_min"
    assert inclusion[1]["type"] == "all_of"
    assert len(diagnoses) == 1
    assert diagnoses[0]["value"] == "type 2 diabetes mellitus"
    assert len(labs) == 1
    assert any(x["type"] == "medication_not_present" for x in compound_components)
    assert len(unsupported) >= 1
    assert len({x["id"] for x in unsupported}) == len(unsupported)


def test_parser_deduplicates_repeated_supported_criteria_across_lines():
    parsed = parse_eligibility_criteria(
        "Inclusion Criteria:\n"
        "1. Type 2 diabetes mellitus.\n"
        "2. Type 2 diabetes mellitus.\n"
        "Exclusion Criteria:\n"
        "1. Type 1 diabetes mellitus."
    )
    diagnoses = [x for x in parsed["inclusion_criteria"] if x["type"] == "diagnosis_present"]
    assert len(diagnoses) == 1


def test_parser_does_not_turn_surgery_for_obesity_into_obesity_diagnosis():
    parsed = parse_eligibility_criteria(
        "Exclusion Criteria:\n"
        "1. Have a prior or planned surgical treatment for obesity such as gastric sleeve."
    )
    diagnoses = [x for x in parsed["exclusion_criteria"] if x["type"] == "diagnosis_present"]
    assert diagnoses == []
    assert any(x["type"] == "unsupported" for x in parsed["exclusion_criteria"])


def test_parser_uses_globally_unique_unsupported_ids_across_sections():
    parsed = parse_eligibility_criteria(
        "Inclusion Criteria:\nBMI >= 27 kg/m2.\n"
        "Exclusion Criteria:\nHistory of pancreatitis."
    )
    ids = [x["id"] for x in parsed["unsupported_criteria"]]
    assert len(ids) == len(set(ids))


def test_parser_groups_compound_hba1c_and_stable_therapy_into_one_all_of_criterion():
    parsed = parse_eligibility_criteria(
        "Inclusion Criteria:\n"
        "Have Type 2 Diabetes Mellitus with HbA1c >= 7% to <= 11%, "
        "on stable therapy for the last 3 months."
    )
    criterion = parsed["inclusion_criteria"][0]
    assert criterion["type"] == "all_of"
    component_types = {item["type"] for item in criterion["components"]}
    assert {"diagnosis_present", "lab_range", "treatment_duration"} <= component_types
    assert parsed["parser_version"] == "8.1.7"


def test_parser_extracts_bmi_and_stable_treatment_as_atomic_requirements():
    parsed = parse_eligibility_criteria(
        "Inclusion Criteria:\n"
        "Body mass index (BMI) >= 27 kg/m2.\n"
        "Have Type 2 Diabetes Mellitus with HbA1c >= 7% to <= 11%, "
        "on stable therapy for the last 3 months."
    )
    bmi = next(x for x in parsed["inclusion_criteria"] if x["type"] == "bmi_min")
    assert bmi["value"] == 27.0
    compound = next(x for x in parsed["inclusion_criteria"] if x["type"] == "all_of")
    duration = next(x for x in compound["components"] if x["type"] == "treatment_duration")
    assert duration["min_months"] == 3


def test_parser_extracts_strict_and_inclusive_age_bounds():
    parsed = parse_eligibility_criteria(
        "Inclusion Criteria:\nAge >=18 years.\n"
        "Exclusion Criteria:\nAge <18 years; Age >80 years; Age <=90 years."
    )
    exclusion = parsed["exclusion_criteria"]
    assert [(x["type"], x.get("value", x.get("max"))) for x in exclusion] == [
        ("age_lt", 18), ("age_gt", 80), ("age_max", 90)
    ]
