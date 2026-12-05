
import logging
from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.agents.clinical_abstraction import ClinicalAbstractionAgent
from app.database import (
    save_clinical_abstraction,
    get_clinical_abstraction,
)
from app.dependencies import get_llm_provider
from app.llm.base import StructuredLLM
from app.messaging.pubsub_publisher import PubSubPublisher
from app.schemas.clinical import ClinicalAbstraction


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/clinical",
    tags=["clinical-ai"],
)


class AbstractionRequest(BaseModel):
    patient_reference: str | None = None
    clinical_text: str = Field(
        min_length=20,
        max_length=30000,
    )


class AbstractionResponse(BaseModel):
    id: UUID
    result: ClinicalAbstraction
    usage: dict[str, int | str | None]
    status: str


class AbstractionRecord(BaseModel):
    id: UUID
    patient_reference: str | None
    result: ClinicalAbstraction
    usage: dict[str, int | str | None]
    status: str
    created_at: datetime


class ClinicalEventRequest(BaseModel):
    patient_reference: str = Field(min_length=1, max_length=128)
    clinical_text: str = Field(min_length=20, max_length=30000)


class ClinicalEventResponse(BaseModel):
    event_id: UUID
    message_id: str
    event_type: str
    status: str


@router.post(
    "/abstraction",
    response_model=AbstractionResponse,
)
async def create_clinical_abstraction(
    request: AbstractionRequest,
    llm: StructuredLLM = Depends(get_llm_provider),
):

    try:
        result, usage = await ClinicalAbstractionAgent(llm).execute(
            patient_reference=request.patient_reference,
            clinical_text=request.clinical_text,
        )

        abstraction_id = await save_clinical_abstraction(
            patient_reference=result.patient_reference,
            result=result.model_dump(mode="json"),
            usage=usage,
        )

        return AbstractionResponse(
            id=abstraction_id,
            result=result,
            usage=usage,
            status="completed",
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except RuntimeError as exc:
        logger.exception("Clinical abstraction runtime error")
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        ) from exc

    except Exception:
        logger.exception("Clinical abstraction provider or persistence failed")
        raise HTTPException(
            status_code=502,
            detail="Clinical abstraction execution failed. Check application logs.",
        ) from None


@router.get(
    "/abstraction/{abstraction_id}",
    response_model=AbstractionRecord,
)
async def retrieve_clinical_abstraction(
    abstraction_id: UUID,
):

    record = await get_clinical_abstraction(abstraction_id)

    if record is None:
        raise HTTPException(
            status_code=404,
            detail="Clinical abstraction not found.",
        )

    return record


@router.post(
    "/events",
    response_model=ClinicalEventResponse,
    status_code=202,
)
async def publish_clinical_event(
    request: ClinicalEventRequest,
):

    event_id = uuid4()

    event = {
        "event_id": str(event_id),
        "event_type": "clinical.record.received",
        "patient_reference": request.patient_reference,
        "clinical_text": request.clinical_text,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    try:
        publisher = PubSubPublisher()
        message_id = await publisher.publish(event)

        return ClinicalEventResponse(
            event_id=event_id,
            message_id=message_id,
            event_type=event["event_type"],
            status="published",
        )

    except Exception:
        logger.exception("Failed to publish clinical event")

        raise HTTPException(
            status_code=503,
            detail="Could not publish clinical event to Pub/Sub.",
        ) from None
