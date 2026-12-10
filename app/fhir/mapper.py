from typing import Any


def map_diagnosis(
    diagnosis: dict[str, Any],
    patient_id: str,
) -> dict:
    resource = {
        "resourceType": "Condition",
        "subject": {
            "reference": f"Patient/{patient_id}"
        },
        "code": {
            "text": diagnosis["name"]
        },
    }

    if diagnosis.get("evidence"):
        resource["note"] = [
            {"text": diagnosis["evidence"]}
        ]

    return resource


def map_medication(
    medication: dict[str, Any],
    patient_id: str,
) -> dict:
    resource = {
        "resourceType": "MedicationStatement",
        "status": "unknown",
        "subject": {
            "reference": f"Patient/{patient_id}"
        },
        "medicationCodeableConcept": {
            "text": medication["name"]
        },
    }

    dosage_parts = [
        medication.get("dosage"),
        medication.get("frequency"),
    ]

    dosage_text = ", ".join(
        part for part in dosage_parts if part
    )

    if dosage_text:
        resource["dosage"] = [
            {"text": dosage_text}
        ]

    if medication.get("evidence"):
        resource["note"] = [
            {"text": medication["evidence"]}
        ]

    return resource


def map_allergy(
    allergy: dict[str, Any],
    patient_id: str,
) -> dict:
    clinical_status = allergy.get("clinical_status")

    allowed_statuses = {
        "active",
        "inactive",
        "resolved",
    }

    if clinical_status not in allowed_statuses:
        raise ValueError(
            "Allergy clinical_status must be explicitly provided "
            "as active, inactive, or resolved."
        )

    resource = {
        "resourceType": "AllergyIntolerance",
        "clinicalStatus": {
            "coding": [
                {
                    "system": (
                        "http://terminology.hl7.org/"
                        "CodeSystem/allergyintolerance-clinical"
                    ),
                    "code": clinical_status,
                    "display": clinical_status.capitalize(),
                }
            ]
        },
        "patient": {
            "reference": f"Patient/{patient_id}"
        },
        "code": {
            "text": allergy["substance"]
        },
    }

    if allergy.get("reaction"):
        resource["reaction"] = [
            {
                "manifestation": [
                    {"text": allergy["reaction"]}
                ]
            }
        ]

    if allergy.get("evidence"):
        resource["note"] = [
            {"text": allergy["evidence"]}
        ]

    return resource


def map_laboratory_result(
    laboratory_result: dict[str, Any],
    patient_id: str,
) -> dict:
    resource = {
        "resourceType": "Observation",
        "status": "unknown",
        "subject": {
            "reference": f"Patient/{patient_id}"
        },
        "code": {
            "text": laboratory_result["test_name"]
        },
    }

    value = laboratory_result.get("value")
    unit = laboratory_result.get("unit")

    if value is not None:
        value_text = str(value)

        if unit:
            value_text = f"{value_text} {unit}"

        resource["valueString"] = value_text

    if laboratory_result.get("reference_range"):
        resource["referenceRange"] = [
            {
                "text": laboratory_result["reference_range"]
            }
        ]

    if laboratory_result.get("evidence"):
        resource["note"] = [
            {"text": laboratory_result["evidence"]}
        ]

    return resource


def map_clinical_abstraction_with_warnings(
    abstraction: dict[str, Any],
    patient_id: str,
) -> tuple[list[dict], list[str]]:
    resources: list[dict] = []
    warnings: list[str] = []

    for diagnosis in abstraction.get("diagnoses", []):
        resources.append(
            map_diagnosis(diagnosis, patient_id)
        )

    for medication in abstraction.get("medications", []):
        resources.append(
            map_medication(medication, patient_id)
        )

    for allergy in abstraction.get("allergies", []):
        clinical_status = allergy.get("clinical_status")

        if clinical_status not in {
            "active",
            "inactive",
            "resolved",
        }:
            substance = allergy.get(
                "substance",
                "Unknown substance",
            )

            warnings.append(
                f"Allergy '{substance}' was not synchronized "
                "to FHIR because its clinical status was not "
                "explicitly documented as active, inactive, "
                "or resolved. Human review is required."
            )
            continue

        resources.append(
            map_allergy(allergy, patient_id)
        )

    for laboratory_result in abstraction.get(
        "laboratory_results", []
    ):
        resources.append(
            map_laboratory_result(
                laboratory_result,
                patient_id,
            )
        )

    return resources, warnings


def map_clinical_abstraction(
    abstraction: dict[str, Any],
    patient_id: str,
) -> list[dict]:
    resources, _ = map_clinical_abstraction_with_warnings(
        abstraction,
        patient_id,
    )

    return resources
