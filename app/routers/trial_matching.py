import logging
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException

from app.agents.clinical_rag import ClinicalRAGAgent
from app.trials.matching import ClinicalTrialMatchingAgent
from app.database import get_trial_match_run, save_trial_match_run
from app.dependencies import get_fhir_client
from app.routers.chat import verify_chat_api_key
from app.schemas.trial_matching import (
    ClinicalTrialMatchRecordResponse,
    ClinicalTrialMatchRequest,
    ClinicalTrialMatchResponse,
)

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/api/v1/clinical/trial-matches",
    tags=["clinical-trial-matching"],
)


@router.post(
    "",
    response_model=ClinicalTrialMatchResponse,
    dependencies=[Depends(verify_chat_api_key)],
)
async def create_trial_matches(
    request: ClinicalTrialMatchRequest,
    fhir_client=Depends(get_fhir_client),
):
    rag_agent = ClinicalRAGAgent()
    try:
        agent = ClinicalTrialMatchingAgent(
            fhir_client=fhir_client,
            rag_agent=rag_agent,
        )
        result = await agent.match(
            request.patient_reference,
            top_k=request.top_k,
        )
        run_id = uuid4()
        await save_trial_match_run(
            match_run_id=run_id,
            patient_reference=request.patient_reference,
            result=result,
        )
        return ClinicalTrialMatchResponse(
            match_run_id=run_id,
            patient_reference=request.patient_reference,
            status="completed",
            result=result,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception:
        logger.exception("Clinical trial matching failed.")
        raise HTTPException(
            status_code=503,
            detail="Clinical trial matching is temporarily unavailable.",
        ) from None
    finally:
        await rag_agent.close()


@router.get(
    "/{match_run_id}",
    response_model=ClinicalTrialMatchRecordResponse,
    dependencies=[Depends(verify_chat_api_key)],
)
async def get_trial_match(match_run_id: UUID):
    record = await get_trial_match_run(match_run_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Trial match run was not found.")
    return ClinicalTrialMatchRecordResponse(
        match_run_id=record["id"],
        patient_reference=record["patient_reference"],
        status=record["status"],
        result=record["result"],
        created_at=record["created_at"].isoformat() if record.get("created_at") else None,
    )
