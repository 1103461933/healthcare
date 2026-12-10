import logging
from fastapi import APIRouter, Depends, HTTPException, Query

from app.routers.chat import verify_chat_api_key
from app.database import cache_clinical_trial_records, get_cached_clinical_trial
from app.schemas.clinical_trials import (
    ClinicalTrialDetailResponse,
    ClinicalTrialsSearchRequest,
    ClinicalTrialsSearchResponse,
)
from app.trials.clinicaltrials_client import ClinicalTrialsAPIError, ClinicalTrialsClient

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/api/v1/clinical/trials",
    tags=["clinical-trials"],
    dependencies=[Depends(verify_chat_api_key)],
)
DISCLAIMER = (
    "Registry information is provided for research support only. Study status and "
    "eligibility criteria must be verified on ClinicalTrials.gov and with the study team. "
    "This service does not determine patient eligibility."
)


@router.post("/search", response_model=ClinicalTrialsSearchResponse)
async def search_clinical_trials(request: ClinicalTrialsSearchRequest):
    client = ClinicalTrialsClient()
    try:
        payload = await client.search(
            condition=request.condition,
            intervention=request.intervention,
            location=request.location,
            status=request.status,
            page_size=request.page_size,
            page_token=request.page_token,
        )
        studies = payload.get("studies", [])
        await cache_clinical_trial_records(studies)
        return ClinicalTrialsSearchResponse(
            total_count=payload.get("totalCount"),
            returned_count=len(studies),
            next_page_token=payload.get("nextPageToken"),
            studies=studies,
            disclaimer=DISCLAIMER,
        )
    except ClinicalTrialsAPIError as exc:
        logger.warning("ClinicalTrials.gov search unavailable: %s", exc)
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/{nct_id}", response_model=ClinicalTrialDetailResponse)
async def get_clinical_trial(nct_id: str):
    client = ClinicalTrialsClient()
    try:
        study = await client.get_study(nct_id)
        await cache_clinical_trial_records([study])
        return ClinicalTrialDetailResponse(study=study, disclaimer=DISCLAIMER)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ClinicalTrialsAPIError as exc:
        message = str(exc)
        status_code = 404 if "HTTP 404" in message else 503
        raise HTTPException(status_code=status_code, detail=message) from exc


@router.get("/cache/{nct_id}")
async def get_cached_trial(nct_id: str):
    normalized = nct_id.strip().upper()
    if not normalized.startswith("NCT") or not normalized[3:].isdigit():
        raise HTTPException(status_code=422, detail="nct_id must use the NCT######## format.")
    record = await get_cached_clinical_trial(normalized)
    if record is None:
        raise HTTPException(status_code=404, detail="Study is not present in the local registry cache.")
    return {
        "source": "ClinicalTrials.gov API v2 (local PostgreSQL cache)",
        "nct_id": normalized,
        "record": record["record"],
        "cached_at": record["updated_at"].isoformat() if record.get("updated_at") else None,
        "disclaimer": DISCLAIMER,
    }
