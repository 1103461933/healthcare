from app.trials.eligibility_parser import parse_eligibility_criteria


def _criteria(text):
    return parse_eligibility_criteria(text)


def test_adults_aged_18_or_older_is_age_min():
    parsed = _criteria(
        "Inclusion Criteria:\n"
        "Adults aged 18 years or older\n"
        "\nExclusion Criteria:\nNone"
    )
    assert parsed["parser_version"] == "8.1.7"
    assert parsed["inclusion_criteria"][0]["type"] == "age_min"
    assert parsed["inclusion_criteria"][0]["min"] == 18
    assert parsed["unsupported_criteria"] == []


def test_none_is_not_an_exclusion_criterion():
    parsed = _criteria(
        "Inclusion Criteria:\nAge >= 18 years\n"
        "\nExclusion Criteria:\nNone"
    )
    assert parsed["exclusion_criteria"] == []
    assert parsed["unsupported_criteria"] == []


def test_not_specified_is_not_an_exclusion_criterion():
    parsed = _criteria(
        "Inclusion Criteria:\nAdults aged 18 years or older\n"
        "\nExclusion Criteria:\nNot specified"
    )
    assert parsed["exclusion_criteria"] == []
    assert parsed["unsupported_criteria"] == []


def test_both_sections_can_explicitly_have_no_criteria():
    parsed = _criteria(
        "Inclusion Criteria:\nNone\n"
        "\nExclusion Criteria:\nNone"
    )
    assert parsed["inclusion_criteria"] == []
    assert parsed["exclusion_criteria"] == []
    assert parsed["unsupported_criteria"] == []


def test_age_numeric_bounds_still_parse():
    parsed = _criteria(
        "Inclusion Criteria:\nAge >= 18 years\nAge < 75 years\n"
        "\nExclusion Criteria:\nNone"
    )
    assert [item["type"] for item in parsed["inclusion_criteria"]] == [
        "age_min", "age_lt"
    ]
    assert parsed["inclusion_criteria"][0]["min"] == 18
    assert parsed["inclusion_criteria"][1]["value"] == 75


def test_diabetes_exclusion_keeps_any_of_or_semantics():
    parsed = _criteria(
        "Inclusion Criteria:\nAdults aged 18 years or older\n"
        "\nExclusion Criteria:\n"
        "Have Type 1 Diabetes Mellitus or any other types of diabetes "
        "except Type 2 Diabetes Mellitus."
    )
    exclusion = parsed["exclusion_criteria"][0]
    assert exclusion["type"] == "any_of"
    assert exclusion["operator"] == "OR"
    assert len(exclusion["components"]) == 2


def test_unsupported_clinical_requirement_is_still_retained():
    parsed = _criteria(
        "Inclusion Criteria:\nAdults aged 18 years or older\n"
        "\nExclusion Criteria:\nPregnant or breastfeeding"
    )
    assert any(
        item["type"] == "unsupported"
        for item in parsed["unsupported_criteria"]
    )
