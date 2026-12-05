import pytest

from app.fhir.mapper import map_clinical_abstraction


def test_maps_diagnosis_to_condition():
    abstraction = {
        "diagnoses": [
            {
                "name": "Asthma",
                "evidence": "Synthetic patient history",
                "confidence": 0.95,
            }
        ]
    }

    resources = map_clinical_abstraction(abstraction, "1000")

    assert len(resources) == 1
    assert resources[0]["resourceType"] == "Condition"
    assert resources[0]["subject"]["reference"] == "Patient/1000"
    assert resources[0]["code"]["text"] == "Asthma"


def test_maps_medication_to_medication_statement():
    abstraction = {
        "medications": [
            {
                "name": "Albuterol",
                "dosage": "90 mcg",
                "frequency": "As needed",
            }
        ]
    }

    resources = map_clinical_abstraction(abstraction, "1000")

    medication = resources[0]

    assert medication["resourceType"] == "MedicationStatement"
    assert medication["status"] == "unknown"
    assert medication["subject"]["reference"] == "Patient/1000"
    assert medication["medicationCodeableConcept"]["text"] == "Albuterol"
    assert "90 mcg" in medication["dosage"][0]["text"]


def test_maps_allergy_to_allergy_intolerance():
    abstraction = {
        "allergies": [
            {
                "substance": "Penicillin",
                "clinical_status": "active",
                "reaction": "Rash",
            }
        ]
    }

    resources = map_clinical_abstraction(abstraction, "1000")

    allergy = resources[0]

    assert allergy["resourceType"] == "AllergyIntolerance"
    assert allergy["patient"]["reference"] == "Patient/1000"
    assert allergy["code"]["text"] == "Penicillin"

    assert (
        allergy["clinicalStatus"]["coding"][0]["system"]
        == "http://terminology.hl7.org/CodeSystem/"
        "allergyintolerance-clinical"
    )

    assert allergy["clinicalStatus"]["coding"][0]["code"] == "active"

    assert (
        allergy["reaction"][0]["manifestation"][0]["text"]
        == "Rash"
    )


def test_allergy_without_clinical_status_is_rejected():
    abstraction = {
        "allergies": [
            {
                "substance": "Penicillin",
                "reaction": "Rash",
            }
        ]
    }

    with pytest.raises(ValueError, match="clinical_status"):
        map_clinical_abstraction(abstraction, "1000")


def test_maps_laboratory_result_to_observation():
    abstraction = {
        "laboratory_results": [
            {
                "test_name": "Hemoglobin",
                "value": "14",
                "unit": "g/dL",
                "reference_range": "12-16 g/dL",
            }
        ]
    }

    resources = map_clinical_abstraction(abstraction, "1000")

    observation = resources[0]

    assert observation["resourceType"] == "Observation"
    assert observation["status"] == "unknown"
    assert observation["subject"]["reference"] == "Patient/1000"
    assert observation["code"]["text"] == "Hemoglobin"
    assert observation["valueString"] == "14 g/dL"


def test_maps_all_four_resource_types():
    abstraction = {
        "diagnoses": [
            {"name": "Asthma", "confidence": 0.95}
        ],
        "medications": [
            {"name": "Albuterol"}
        ],
        "allergies": [
            {
                "substance": "Penicillin",
                "clinical_status": "active",
            }
        ],
        "laboratory_results": [
            {"test_name": "Hemoglobin"}
        ],
    }

    resources = map_clinical_abstraction(abstraction, "1000")

    resource_types = [
        resource["resourceType"] for resource in resources
    ]

    assert resource_types == [
        "Condition",
        "MedicationStatement",
        "AllergyIntolerance",
        "Observation",
    ]


def test_empty_abstraction_returns_empty_list():
    resources = map_clinical_abstraction({}, "1000")

    assert resources == []


def test_optional_fields_can_be_missing():
    abstraction = {
        "diagnoses": [
            {"name": "Asthma", "confidence": 0.8}
        ],
        "medications": [
            {"name": "Albuterol"}
        ],
        "allergies": [
            {
                "substance": "Penicillin",
                "clinical_status": "active",
            }
        ],
        "laboratory_results": [
            {"test_name": "Hemoglobin"}
        ],
    }

    resources = map_clinical_abstraction(abstraction, "1000")

    assert len(resources) == 4
    assert "evidence" not in resources[0]
    assert "dosage" not in resources[1]
    assert "reaction" not in resources[2]
    assert "valueString" not in resources[3]
