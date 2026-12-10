from app.trials.eligibility_parser import parse_eligibility_criteria


def _parse_exclusion(text: str) -> dict:
    parsed = parse_eligibility_criteria("Exclusion Criteria:\n" + text)
    assert parsed["parser_version"] == "8.1.7"
    assert len(parsed["exclusion_criteria"]) == 1
    return parsed["exclusion_criteria"][0]


def test_short_diabetes_exclusion_is_any_of_or():
    criterion = _parse_exclusion(
        "Have Type 1 Diabetes Mellitus or any other types of diabetes "
        "except Type 2 Diabetes Mellitus."
    )
    assert criterion["type"] == "any_of"
    assert criterion["operator"] == "OR"
    assert [x["type"] for x in criterion["components"]] == [
        "diagnosis_present", "diagnosis_present"
    ]
    assert [x["description"] for x in criterion["components"]] == [
        "Type 1 diabetes mellitus",
        "Other diabetes types besides Type 2 diabetes mellitus",
    ]


def test_full_diabetes_exclusion_keeps_only_explicit_alternatives():
    criterion = _parse_exclusion(
        "Have Type 1 Diabetes Mellitus, history of ketoacidosis or "
        "hyperosmolar state/coma or any other types of diabetes except "
        "Type 2 Diabetes Mellitus (T2DM)."
    )
    assert criterion["type"] == "any_of"
    assert criterion["operator"] == "OR"
    assert len(criterion["components"]) == 4
    assert [x["description"] for x in criterion["components"]] == [
        "Type 1 diabetes mellitus",
        "History of ketoacidosis",
        "History of hyperosmolar state or coma",
        "Other diabetes types besides Type 2 diabetes mellitus",
    ]


def test_unrelated_type1_exclusion_does_not_trigger_special_parser():
    parsed = parse_eligibility_criteria(
        "Exclusion Criteria:\nHave Type 1 Diabetes Mellitus."
    )
    criterion = parsed["exclusion_criteria"][0]
    assert criterion["type"] == "diagnosis_present"
    assert criterion["value"] == "type 1 diabetes mellitus"
