from app.fhir.mapper import (
    map_clinical_abstraction,
    map_clinical_abstraction_with_warnings,
    map_diagnosis,
    map_medication,
    map_allergy,
    map_laboratory_result,
)


def test_maps_diagnosis_to_condition():
    diagnosis = {
        "name": "Type 2 Diabetes",
        "evidence": "Patient has elevated glucose levels.",
    }

    resource = map_diagnosis(diagnosis, "patient-123")

    assert resource["resourceType"] == "Condition"
    assert resource["subject"]["reference"] == "Patient/patient-123"
    assert resource["code"]["text"] == "Type 2 Diabetes"
    assert resource["note"][0]["text"] == (
        "Patient has elevated glucose levels."
    )


def test_maps_medication_to_medication_statement():
    medication = {
        "name": "Metformin",
        "dosage": "500 mg",
        "frequency": "Twice daily",
        "evidence": "Prescribed by physician.",
    }

    resource = map_medication(medication, "patient-123")

    assert resource["resourceType"] == "MedicationStatement"
    assert resource["status"] == "unknown"
    assert resource["subject"]["reference"] == "Patient/patient-123"
    assert resource["medicationCodeableConcept"]["text"] == "Metformin"
    assert resource["dosage"][0]["text"] == "500 mg, Twice daily"
    assert resource["note"][0]["text"] == "Prescribed by physician."


def test_maps_allergy_to_allergy_intolerance():
    allergy = {
        "substance": "Penicillin",
        "clinical_status": "active",
        "reaction": "Skin rash",
        "evidence": "Patient reported allergic reaction.",
    }

    resource = map_allergy(allergy, "patient-123")

    assert resource["resourceType"] == "AllergyIntolerance"
    assert resource["patient"]["reference"] == "Patient/patient-123"
    assert resource["code"]["text"] == "Penicillin"
    assert resource["clinicalStatus"]["coding"][0]["code"] == "active"
    assert (
        resource["reaction"][0]["manifestation"][0]["text"]
        == "Skin rash"
    )
    assert resource["note"][0]["text"] == (
        "Patient reported allergic reaction."
    )


def test_allergy_without_clinical_status_is_skipped_with_warning():
    abstraction = {
        "allergies": [
            {
                "substance": "Penicillin",
                "reaction": "Rash",
            }
        ]
    }

    resources, warnings = map_clinical_abstraction_with_warnings(
        abstraction,
        "patient-123",
    )

    assert resources == []
    assert len(warnings) == 1
    assert "Penicillin" in warnings[0]
    assert "Human review is required" in warnings[0]


def test_maps_laboratory_result_to_observation():
    laboratory_result = {
        "test_name": "Blood Glucose",
        "value": 120,
        "unit": "mg/dL",
        "reference_range": "70-100 mg/dL",
        "evidence": "Laboratory report.",
    }

    resource = map_laboratory_result(
        laboratory_result,
        "patient-123",
    )

    assert resource["resourceType"] == "Observation"
    assert resource["status"] == "unknown"
    assert resource["subject"]["reference"] == "Patient/patient-123"
    assert resource["code"]["text"] == "Blood Glucose"
    assert resource["valueString"] == "120 mg/dL"
    assert resource["referenceRange"][0]["text"] == "70-100 mg/dL"
    assert resource["note"][0]["text"] == "Laboratory report."


def test_maps_all_four_resource_types():
    abstraction = {
        "diagnoses": [
            {"name": "Type 2 Diabetes"}
        ],
        "medications": [
            {"name": "Metformin"}
        ],
        "allergies": [
            {
                "substance": "Penicillin",
                "clinical_status": "active",
            }
        ],
        "laboratory_results": [
            {
                "test_name": "Blood Glucose",
                "value": 120,
            }
        ],
    }

    resources = map_clinical_abstraction(
        abstraction,
        "patient-123",
    )

    resource_types = [
        resource["resourceType"]
        for resource in resources
    ]

    assert len(resources) == 4
    assert resource_types == [
        "Condition",
        "MedicationStatement",
        "AllergyIntolerance",
        "Observation",
    ]


def test_empty_abstraction_returns_empty_list():
    resources = map_clinical_abstraction(
        {},
        "patient-123",
    )

    assert resources == []


def test_optional_fields_can_be_missing():
    abstraction = {
        "diagnoses": [
            {"name": "Hypertension"}
        ],
        "medications": [
            {"name": "Lisinopril"}
        ],
        "allergies": [
            {
                "substance": "Latex",
                "clinical_status": "active",
            }
        ],
        "laboratory_results": [
            {"test_name": "Cholesterol"}
        ],
    }

    resources = map_clinical_abstraction(
        abstraction,
        "patient-123",
    )

    assert len(resources) == 4
    assert "note" not in resources[0]
    assert "dosage" not in resources[1]
    assert "reaction" not in resources[2]
    assert "valueString" not in resources[3]


def test_invalid_allergy_does_not_block_other_resources():
    abstraction = {
        "medications": [
            {
                "name": "Metformin",
                "dosage": "500 mg",
                "frequency": "Twice daily",
            }
        ],
        "allergies": [
            {
                "substance": "Penicillin",
                "reaction": "Rash",
            }
        ],
    }

    resources, warnings = map_clinical_abstraction_with_warnings(
        abstraction,
        "patient-123",
    )

    assert len(resources) == 1
    assert resources[0]["resourceType"] == "MedicationStatement"
    assert (
        resources[0]["medicationCodeableConcept"]["text"]
        == "Metformin"
    )
    assert len(warnings) == 1
    assert "Penicillin" in warnings[0]
