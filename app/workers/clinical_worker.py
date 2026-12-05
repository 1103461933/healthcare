import asyncio
import json
import logging
import os
from concurrent.futures import TimeoutError as FutureTimeoutError
from urllib.parse import urlencode
from uuid import UUID

from google.cloud import pubsub_v1

from app.agents.clinical_abstraction import ClinicalAbstractionAgent
from app.database import (
    engine,
    get_abstraction_by_event_id,
    save_clinical_abstraction,
)
from app.config import settings
from app.fhir.client import HAPIFHIRClient, GoogleCloudFHIRClient
from app.fhir.mapper import map_clinical_abstraction
from app.llm.vertex_gemini import VertexGeminiProvider


logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)

logger = logging.getLogger("clinical-worker")

PROJECT_ID = os.getenv("PUBSUB_PROJECT_ID")

SUBSCRIPTION_ID = os.getenv(
    "PUBSUB_SUBSCRIPTION_ID",
    "clinical-records-sub",
)

if not PROJECT_ID:
    raise RuntimeError("PUBSUB_PROJECT_ID is not configured.")

subscriber = pubsub_v1.SubscriberClient()

subscription_path = subscriber.subscription_path(
    PROJECT_ID,
    SUBSCRIPTION_ID,
)

llm_provider = VertexGeminiProvider()
agent = ClinicalAbstractionAgent(llm_provider)


def create_fhir_client():
    backend = settings.fhir_backend

    if backend == "hapi":
        logger.info("FHIR backend selected: HAPI FHIR")
        return HAPIFHIRClient()

    if backend == "gcp":
        if not settings.google_cloud_fhir_base_url:
            raise RuntimeError(
                "GOOGLE_CLOUD_FHIR_BASE_URL is not configured."
            )

        logger.info(
            "FHIR backend selected: Google Cloud Healthcare API"
        )

        return GoogleCloudFHIRClient(
            base_url=settings.google_cloud_fhir_base_url
        )

    raise RuntimeError(
        f"Unsupported FHIR backend: {backend}"
    )


fhir_client = create_fhir_client()


async def sync_abstraction_to_fhir(
    result,
    event_id: UUID,
) -> int:
    """
    Synchronize an abstraction with HAPI FHIR.

    Conditional creation uses a deterministic identifier based on
    event_id, resource type and resource index. This makes retries
    idempotent at the FHIR resource level.
    """

    patient_reference = result.patient_reference

    if not patient_reference:
        raise ValueError(
            "Clinical abstraction has no patient reference."
        )

    patient = await fhir_client.find_patient(patient_reference)

    if not patient:
        raise RuntimeError(
            f"FHIR Patient not found: {patient_reference}"
        )

    patient_id = patient["id"]

    resources = map_clinical_abstraction(
        result.model_dump(mode="json"),
        patient_id,
    )

    identifier_system = (
        "https://healthcare-ai-platform.dev/"
        "fhir-event-resource-id"
    )

    logger.info(
        "FHIR synchronization started. event_id=%s "
        "patient_id=%s resources=%s",
        event_id,
        patient_id,
        len(resources),
    )

    for index, resource in enumerate(resources):

        resource_type = resource["resourceType"]

        identifier_value = (
            f"{event_id}-{resource_type.lower()}-{index}"
        )

        resource.setdefault("identifier", []).append(
            {
                "system": identifier_system,
                "value": identifier_value,
            }
        )

        conditional_query = urlencode(
            {
                "identifier": (
                    f"{identifier_system}|{identifier_value}"
                )
            }
        )

        persisted_resource = await fhir_client.create_resource(
            resource,
            if_none_exist=conditional_query,
        )

        logger.info(
            "FHIR resource synchronized. event_id=%s "
            "resource_type=%s resource_id=%s",
            event_id,
            resource_type,
            persisted_resource.get("id"),
        )

    return len(resources)


async def process_event(event: dict):
    event_id = UUID(event["event_id"])

    if event.get("event_type") != "clinical.record.received":
        raise ValueError("Unsupported event type.")

    # The database record is written only after FHIR synchronization.
    # Therefore, an existing record means the complete workflow
    # previously succeeded.
    existing = await get_abstraction_by_event_id(event_id)

    if existing:
        logger.info(
            "Event already fully processed. event_id=%s "
            "abstraction_id=%s",
            event_id,
            existing["id"],
        )
        return

    patient_reference = event.get("patient_reference")
    clinical_text = event.get("clinical_text")

    if not patient_reference or not clinical_text:
        raise ValueError(
            "Event is missing required clinical fields."
        )

    result, usage = await agent.execute(
        patient_reference=patient_reference,
        clinical_text=clinical_text,
    )

    # Step 1: synchronize FHIR resources.
    resource_count = await sync_abstraction_to_fhir(
        result,
        event_id,
    )

    # Step 2: persist abstraction only after FHIR succeeds.
    abstraction_id = await save_clinical_abstraction(
        patient_reference=result.patient_reference,
        result=result.model_dump(mode="json"),
        usage=usage,
        event_id=event_id,
    )

    logger.info(
        "Clinical workflow completed. event_id=%s "
        "abstraction_id=%s fhir_resources=%s",
        event_id,
        abstraction_id,
        resource_count,
    )


def callback(message: pubsub_v1.subscriber.message.Message):
    try:
        event = json.loads(message.data.decode("utf-8"))

        logger.info(
            "Received Pub/Sub message. message_id=%s",
            message.message_id,
        )

        future = asyncio.run_coroutine_threadsafe(
            process_event(event),
            main_loop,
        )

        future.result(timeout=300)

        message.ack()

        logger.info(
            "Message acknowledged. message_id=%s",
            message.message_id,
        )

    except FutureTimeoutError:
        logger.exception("Message processing timed out.")
        message.nack()

    except Exception:
        logger.exception("Message processing failed.")
        message.nack()


main_loop = None


async def main():
    global main_loop

    main_loop = asyncio.get_running_loop()

    streaming_future = subscriber.subscribe(
        subscription_path,
        callback=callback,
        flow_control=pubsub_v1.types.FlowControl(
            max_messages=1,
        ),
    )

    logger.info(
        "Clinical Worker started. subscription=%s",
        subscription_path,
    )

    try:
        await asyncio.to_thread(streaming_future.result)

    except asyncio.CancelledError:
        streaming_future.cancel()
        raise

    except Exception:
        streaming_future.cancel()
        raise

    finally:
        subscriber.close()
        await engine.dispose()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Clinical Worker stopped.")
