import asyncio
import sys
from pathlib import Path

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1])
)

from app.fhir.client import HAPIFHIRClient
from app.fhir.mapper import map_diagnosis


async def main():

    fhir = HAPIFHIRClient()

    patient_reference = "PAT-SYN-004"

    print("\n1. Searching synthetic patient...")

    patient = await fhir.find_patient(patient_reference)

    if not patient:
        raise RuntimeError("Patient not found in HAPI FHIR.")

    patient_id = patient["id"]

    print("Patient found:", patient_reference)
    print("FHIR Patient ID:", patient_id)

    print("\n2. Mapping diagnosis to FHIR Condition...")

    condition = map_diagnosis(
        {
            "name": "Asthma",
            "evidence": "Synthetic patient history",
            "confidence": 0.95,
        },
        patient_id,
    )

    condition["identifier"] = [
        {
            "system": "https://healthcare-ai-platform.dev/fhir-condition-id",
            "value": "COND-SYN-004-ASTHMA-001",
        }
    ]

    print("Resource type:", condition["resourceType"])

    print("\n3. Creating Condition in HAPI FHIR...")

    created = await fhir.create_resource(
        condition,
        if_none_exist=(
            "identifier=https://healthcare-ai-platform.dev/"
            "fhir-condition-id|COND-SYN-004-ASTHMA-001"
        ),
    )

    condition_id = created["id"]

    print("Condition created or already exists.")
    print("FHIR Condition ID:", condition_id)

    print("\n4. Retrieving Condition from HAPI FHIR...")

    verified = await fhir.get_resource(
        "Condition",
        condition_id,
    )

    print("Resource type:", verified["resourceType"])
    print("Condition ID:", verified["id"])
    print("Patient reference:", verified["subject"]["reference"])
    print("Diagnosis:", verified["code"]["text"])

    print("\nSUCCESS: FHIR Condition persisted and verified.")


if __name__ == "__main__":
    asyncio.run(main())
