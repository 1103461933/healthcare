import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.database import get_clinical_workflow
from app.dependencies import (
    get_clinical_rag_agent,
    get_fhir_client,
    get_llm_provider,
)
from app.orchestrator.clinical_orchestrator import ClinicalOrchestrator
from app.schemas.clinical_workflow import (
    ClinicalWorkflowRecordResponse,
    ClinicalWorkflowRequest,
    ClinicalWorkflowResponse,
)
from app.routers.chat import verify_chat_api_key


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/clinical/workflows",
    tags=["clinical-workflows"],
)


@router.post(
    "",
    response_model=ClinicalWorkflowResponse,
    dependencies=[Depends(verify_chat_api_key)],
)
async def execute_clinical_workflow(
    request: ClinicalWorkflowRequest,
    llm=Depends(get_llm_provider),
    fhir_client=Depends(get_fhir_client),
    rag_agent=Depends(get_clinical_rag_agent),
):
    """Run abstraction, FHIR synchronization, persistence and RAG indexing."""

    orchestrator = ClinicalOrchestrator(
        llm=llm,
        fhir_client=fhir_client,
        rag_agent=rag_agent,
    )

    try:
        result = await orchestrator.execute(
            patient_reference=request.patient_reference.strip(),
            clinical_text=request.clinical_text,
            document_title=request.document_title.strip(),
            document_type=request.document_type.strip(),
            workflow_id=request.workflow_id,
        )
        return ClinicalWorkflowResponse(**result.model_dump())
    except Exception:
        logger.exception("Clinical workflow request failed.")
        raise HTTPException(
            status_code=503,
            detail="Clinical workflow is temporarily unavailable.",
        ) from None
    finally:
        await rag_agent.close()


@router.get(
    "/{workflow_id}",
    response_model=ClinicalWorkflowRecordResponse,
    dependencies=[Depends(verify_chat_api_key)],
)
async def get_clinical_workflow_status(workflow_id: UUID):
    record = await get_clinical_workflow(workflow_id)
    if record is None:
        raise HTTPException(
            status_code=404,
            detail="Clinical workflow was not found.",
        )

    return ClinicalWorkflowRecordResponse(
        workflow_id=record["id"],
        patient_reference=record["patient_reference"],
        status=record["status"],
        stages=record["stages"],
        result=record.get("result"),
        errors=record.get("errors") or [],
        created_at=(
            record["created_at"].isoformat()
            if record.get("created_at")
            else None
        ),
        updated_at=(
            record["updated_at"].isoformat()
            if record.get("updated_at")
            else None
        ),
    )
