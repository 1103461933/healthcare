import logging
import re
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException

from app.agents.clinical_rag import ClinicalRAGAgent
from app.database import cache_clinical_trial_records, save_trial_match_run
from app.dependencies import get_fhir_client
from app.routers.chat import verify_chat_api_key
from app.schemas.real_trial_matching import (
    RealClinicalTrialMatchRequest,
    RealClinicalTrialMatchResponse,
)
from app.trials.clinicaltrials_client import ClinicalTrialsAPIError, ClinicalTrialsClient
from app.trials.eligibility_parser import parse_eligibility_criteria
from app.trials.matching import ClinicalTrialMatchingAgent

logger = logging.getLogger(__name__)


def _count_parser_leaves(criteria: list[dict]) -> tuple[int, int]:
    """Count supported and unsupported atomic leaves, including compound children."""
    supported = 0
    unsupported = 0
    for criterion in criteria:
        kind = criterion.get("type")
        if kind in {"all_of", "any_of"}:
            child_supported, child_unsupported = _count_parser_leaves(
                criterion.get("components", [])
            )
            supported += child_supported
            unsupported += child_unsupported
        elif kind == "unsupported":
            unsupported += 1
        else:
            supported += 1
    return supported, unsupported


router = APIRouter(
    prefix="/api/v1/clinical/trial-matches",
    tags=["clinical-trial-matching"],
    dependencies=[Depends(verify_chat_api_key)],
)


@router.post("/real", response_model=RealClinicalTrialMatchResponse)
async def match_patient_to_real_trial(
    request: RealClinicalTrialMatchRequest,
    fhir_client=Depends(get_fhir_client),
):
    """Match one patient against one real ClinicalTrials.gov study (research support only)."""
    client = ClinicalTrialsClient()
    try:
        # Fetch the full current study record. Search responses may be field-limited.
        study = await client.get_study(request.nct_id)
        await cache_clinical_trial_records([study])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ClinicalTrialsAPIError as exc:
        status_code = 404 if "HTTP 404" in str(exc) else 503
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc

    protocol = study.get("protocolSection") or {}
    identification = protocol.get("identificationModule") or {}
    status_module = protocol.get("statusModule") or {}
    description = protocol.get("descriptionModule") or {}
    conditions_module = protocol.get("conditionsModule") or {}
    design = protocol.get("designModule") or {}
    eligibility = protocol.get("eligibilityModule") or {}
    sponsor_module = protocol.get("sponsorCollaboratorsModule") or {}
    lead_sponsor = sponsor_module.get("leadSponsor") or {}
    locations_module = protocol.get("contactsLocationsModule") or {}
    locations = locations_module.get("locations") or []
    nct_id = identification.get("nctId", request.nct_id)

    parsed = parse_eligibility_criteria(eligibility.get("eligibilityCriteria"))
    phase_values = design.get("phases") or []

    # The registry also supplies structured age limits. Use each structured
    # bound only when the text parser did not already extract that bound.
    def _collect_age_types(criteria: list[dict]) -> set[str]:
        found: set[str] = set()
        for item in criteria:
            if item.get("type") in {"age_range", "age_min", "age_max"}:
                found.add(item["type"])
            found.update(_collect_age_types(item.get("components", [])))
        return found

    parsed_age_types = _collect_age_types(parsed["inclusion_criteria"])
    has_age_range = "age_range" in parsed_age_types
    min_age_match = re.search(r"(\d+)\s*Years?", str(eligibility.get("minimumAge") or ""), re.I)
    max_age_match = re.search(r"(\d+)\s*Years?", str(eligibility.get("maximumAge") or ""), re.I)
    if min_age_match and not (has_age_range or "age_min" in parsed_age_types):
        parsed["inclusion_criteria"].append({
            "id": "INC-STRUCT-AGE-MIN", "type": "age_min",
            "min": int(min_age_match.group(1)),
            "description": "Structured registry minimum age",
        })
    if max_age_match and not (has_age_range or "age_max" in parsed_age_types):
        parsed["inclusion_criteria"].append({
            "id": "INC-STRUCT-AGE-MAX", "type": "age_max",
            "max": int(max_age_match.group(1)),
            "description": "Structured registry maximum age",
        })

    trial = {
        "trial_id": nct_id,
        "title": identification.get("briefTitle") or identification.get("officialTitle") or nct_id,
        "phase": ", ".join(phase_values) if phase_values else design.get("studyType"),
        "status": status_module.get("overallStatus"),
        "condition": "; ".join(conditions_module.get("conditions") or []),
        "summary": description.get("briefSummary"),
        "source_url": f"https://clinicaltrials.gov/study/{nct_id}",
        "study_metadata": {
            "study_type": design.get("studyType"),
            "lead_sponsor": lead_sponsor.get("name"),
            "minimum_age": eligibility.get("minimumAge"),
            "maximum_age": eligibility.get("maximumAge"),
            "sex": eligibility.get("sex"),
            "healthy_volunteers": eligibility.get("healthyVolunteers"),
            "last_update_date": (status_module.get("lastUpdatePostDateStruct") or {}).get("date"),
            "locations": locations,
        },
        "inclusion_criteria": parsed["inclusion_criteria"],
        "exclusion_criteria": parsed["exclusion_criteria"],
    }

    rag_agent = ClinicalRAGAgent()
    try:
        agent = ClinicalTrialMatchingAgent(
            fhir_client=fhir_client,
            rag_agent=rag_agent,
        )
        result = await agent.match(
            request.patient_reference,
            top_k=1,
            catalog=[trial],
            catalog_type="clinicaltrials.gov",
        )
        result.update({
            "nct_id": nct_id,
            "trial_source": "ClinicalTrials.gov API v2",
            "trial_source_url": trial["source_url"],
            "eligibility_parser_version": parsed["parser_version"],
            "unsupported_criteria": parsed["unsupported_criteria"],
            "original_eligibility_criteria": eligibility.get("eligibilityCriteria"),
            "supported_criteria_count": _count_parser_leaves(
                parsed["inclusion_criteria"] + parsed["exclusion_criteria"]
            )[0],
            "unsupported_criteria_count": _count_parser_leaves(
                parsed["inclusion_criteria"] + parsed["exclusion_criteria"]
            )[1],
            "human_review_required": True,
            "disclaimer": (
                "Research support only. This is not a clinical eligibility determination or medical advice. "
                "Only explicitly supported criteria were evaluated; unsupported criteria remain unknown. "
                "A qualified research team must verify the original registry record and all patient evidence."
            ),
        })
        run_id = uuid4()
        await save_trial_match_run(
            match_run_id=run_id,
            patient_reference=request.patient_reference,
            result=result,
        )
        return RealClinicalTrialMatchResponse(
            match_run_id=run_id,
            patient_reference=request.patient_reference,
            nct_id=nct_id,
            status="completed",
            result=result,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception:
        logger.exception("Real clinical trial matching failed.")
        raise HTTPException(
            status_code=503,
            detail="Real clinical trial matching is temporarily unavailable.",
        ) from None
    finally:
        await rag_agent.close()
