import asyncio
import sys
from pathlib import Path

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1])
)

from app.fhir.client import HAPIFHIRClient


async def main():
    fhir = HAPIFHIRClient()

    patient = await fhir.find_patient("PAT-SYN-004")

    if patient:
        print("Patient found successfully")
        print("FHIR ID:", patient["id"])
        print("Resource type:", patient["resourceType"])
    else:
        print("Patient not found")


if __name__ == "__main__":
    asyncio.run(main())
