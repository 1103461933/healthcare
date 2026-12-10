
import logging
from typing import Any
from urllib.parse import urlencode
from uuid import UUID, uuid4

from app.agents.clinical_abstraction import ClinicalAbstractionAgent
from app.database import (
    get_clinical_workflow,
    save_clinical_abstraction,
    upsert_clinical_workflow,
)
from app.fhir.mapper import map_clinical_abstraction_with_warnings
from app.orchestrator.workflow_models import ClinicalWorkflowExecution
from app.orchestrator.workflow_status import (
    StageStatus,
    WorkflowStatus,
    initial_stages,
)


logger = logging.getLogger(__name__)

FHIR_IDENTIFIER_SYSTEM = (
    "https://healthcare-ai-platform.dev/fhir-workflow-resource-id"
)


class ClinicalOrchestrator:
    """Coordinates clinical abstraction, FHIR, PostgreSQL and RAG."""

    def __init__(self, *, llm, fhir_client, rag_agent):
        self.llm = llm
        self.fhir_client = fhir_client
        self.rag_agent = rag_agent

    async def _sync_fhir(
        self,
        *,
        workflow_id: UUID,
        patient_reference: str,
        abstraction: dict[str, Any],
    ) -> tuple[int, list[str]]:
        """
        Synchronize eligible clinical resources to FHIR.

        Allergies without an explicitly documented clinical status
        are skipped by the mapper and returned as warnings.

        Returns:
            Tuple containing:
                - Number of FHIR resources synchronized.
                - Warnings requiring human review.
        """
        patient = await self.fhir_client.find_patient(patient_reference)

        if not patient:
            raise RuntimeError(
                f"FHIR Patient was not found for reference {patient_reference}."
            )

        resources, warnings = map_clinical_abstraction_with_warnings(
            abstraction,
            str(patient["id"]),
        )

        for index, resource in enumerate(resources):
            resource_type = resource["resourceType"]

            identifier_value = (
                f"{workflow_id}-{resource_type.lower()}-{index}"
            )

            resource.setdefault("identifier", []).append(
                {
                    "system": FHIR_IDENTIFIER_SYSTEM,
                    "value": identifier_value,
                }
            )

            conditional_query = urlencode(
                {
                    "identifier": (
                        f"{FHIR_IDENTIFIER_SYSTEM}|{identifier_value}"
                    )
                }
            )

            await self.fhir_client.create_resource(
                resource,
                if_none_exist=conditional_query,
            )

        if warnings:
            for warning in warnings:
                logger.warning(
                    "FHIR resource skipped. workflow_id=%s warning=%s",
                    workflow_id,
                    warning,
                )

        return len(resources), warnings

    async def execute(
        self,
        *,
        patient_reference: str,
        clinical_text: str,
        document_title: str,
        document_type: str,
        workflow_id: UUID | None = None,
        document_id: str | None = None,
        source: str = "clinical-workflow-api",
        document_metadata: dict[str, Any] | None = None,
    ) -> ClinicalWorkflowExecution:
        resolved_workflow_id = workflow_id or uuid4()

        resolved_document_id = (
            document_id or f"workflow-{resolved_workflow_id}"
        )

        existing = await get_clinical_workflow(resolved_workflow_id)

        if existing and existing["status"] == WorkflowStatus.COMPLETED.value:
            return ClinicalWorkflowExecution(
                workflow_id=resolved_workflow_id,
                patient_reference=existing["patient_reference"],
                status=existing["status"],
                stages=existing["stages"],
                result=existing.get("result"),
                errors=existing.get("errors") or [],
            )

        stages = initial_stages()
        errors: list[str] = []
        result_summary: dict[str, Any] = {}

        abstraction = None
        abstraction_data = None
        usage: dict[str, Any] = {}

        await upsert_clinical_workflow(
            workflow_id=resolved_workflow_id,
            patient_reference=patient_reference,
            status=WorkflowStatus.RUNNING.value,
            stages=stages,
            result=result_summary,
            errors=errors,
        )

        # Stage 1: structured clinical abstraction.
        stages["clinical_abstraction"] = StageStatus.RUNNING.value

        await upsert_clinical_workflow(
            workflow_id=resolved_workflow_id,
            patient_reference=patient_reference,
            status=WorkflowStatus.RUNNING.value,
            stages=stages,
            result=result_summary,
            errors=errors,
        )

        try:
            abstraction, usage = await ClinicalAbstractionAgent(
                self.llm
            ).execute(
                patient_reference=patient_reference,
                clinical_text=clinical_text,
            )

            abstraction_data = abstraction.model_dump(mode="json")

            stages["clinical_abstraction"] = StageStatus.COMPLETED.value

            result_summary["abstraction"] = {
                "diagnoses": len(
                    abstraction_data.get("diagnoses", [])
                ),
                "medications": len(
                    abstraction_data.get("medications", [])
                ),
                "allergies": len(
                    abstraction_data.get("allergies", [])
                ),
                "laboratory_results": len(
                    abstraction_data.get("laboratory_results", [])
                ),
                "requires_human_review": True,
            }

            result_summary["usage"] = usage

        except Exception:
            logger.exception(
                "Clinical abstraction stage failed. workflow_id=%s",
                resolved_workflow_id,
            )

            stages["clinical_abstraction"] = StageStatus.FAILED.value
            stages["fhir_sync"] = StageStatus.SKIPPED.value
            stages["postgres_persistence"] = StageStatus.SKIPPED.value

            errors.append(
                "clinical_abstraction: execution failed"
            )

        # Stage 2: FHIR synchronization, only when abstraction succeeded.
        if abstraction_data is not None:
            stages["fhir_sync"] = StageStatus.RUNNING.value

            try:
                fhir_count, fhir_warnings = await self._sync_fhir(
                    workflow_id=resolved_workflow_id,
                    patient_reference=patient_reference,
                    abstraction=abstraction_data,
                )

                stages["fhir_sync"] = StageStatus.COMPLETED.value

                result_summary["fhir_resources_synchronized"] = (
                    fhir_count
                )

                result_summary["fhir_sync_warnings"] = (
                    fhir_warnings
                )

            except Exception:
                logger.exception(
                    "FHIR synchronization stage failed. workflow_id=%s",
                    resolved_workflow_id,
                )

                stages["fhir_sync"] = StageStatus.FAILED.value

                errors.append(
                    "fhir_sync: synchronization failed"
                )

            # Preserve the existing persistence rule:
            # save abstraction only after successful FHIR synchronization.
            #
            # Warnings do not prevent persistence. They indicate that
            # specific resources, such as allergies with undocumented
            # clinical status, require human review.

            if stages["fhir_sync"] == StageStatus.COMPLETED.value:
                stages["postgres_persistence"] = (
                    StageStatus.RUNNING.value
                )

                try:
                    abstraction_id = await save_clinical_abstraction(
                        patient_reference=abstraction.patient_reference,
                        result=abstraction_data,
                        usage=usage,
                        event_id=resolved_workflow_id,
                    )

                    stages["postgres_persistence"] = (
                        StageStatus.COMPLETED.value
                    )

                    result_summary["abstraction_id"] = str(
                        abstraction_id
                    )

                except Exception:
                    logger.exception(
                        "PostgreSQL persistence stage failed. "
                        "workflow_id=%s",
                        resolved_workflow_id,
                    )

                    stages["postgres_persistence"] = (
                        StageStatus.FAILED.value
                    )

                    errors.append(
                        "postgres_persistence: persistence failed"
                    )

        # Stage 3: RAG indexing is independent.
        # Index even if abstraction or FHIR synchronization fails.
        stages["rag_indexing"] = StageStatus.RUNNING.value

        await upsert_clinical_workflow(
            workflow_id=resolved_workflow_id,
            patient_reference=patient_reference,
            status=WorkflowStatus.RUNNING.value,
            stages=stages,
            result=result_summary,
            errors=errors,
        )

        try:
            rag_metadata = {
                "workflow_id": str(resolved_workflow_id),
                "source_type": "clinical_workflow",
            }

            if document_metadata:
                rag_metadata.update(document_metadata)

            rag_result = await self.rag_agent.ingest_document(
                patient_reference=patient_reference,
                title=document_title,
                document_type=document_type,
                source=source,
                document_id=resolved_document_id,
                content=clinical_text,
                metadata=rag_metadata,
            )

            stages["rag_indexing"] = StageStatus.COMPLETED.value

            result_summary["rag"] = {
                "document_id": rag_result["document_id"],
                "chunks_indexed": rag_result["chunks_indexed"],
                "collection": rag_result["collection"],
            }

        except Exception:
            logger.exception(
                "RAG indexing stage failed. workflow_id=%s",
                resolved_workflow_id,
            )

            stages["rag_indexing"] = StageStatus.FAILED.value

            errors.append(
                "rag_indexing: document indexing failed"
            )

        # Final workflow status.
        all_completed = all(
            value == StageStatus.COMPLETED.value
            for value in stages.values()
        )

        any_completed = any(
            value == StageStatus.COMPLETED.value
            for value in stages.values()
        )

        if all_completed:
            final_status = WorkflowStatus.COMPLETED.value

        elif any_completed:
            final_status = WorkflowStatus.PARTIAL_FAILURE.value

        else:
            final_status = WorkflowStatus.FAILED.value

        await upsert_clinical_workflow(
            workflow_id=resolved_workflow_id,
            patient_reference=patient_reference,
            status=final_status,
            stages=stages,
            result=result_summary,
            errors=errors,
        )

        return ClinicalWorkflowExecution(
            workflow_id=resolved_workflow_id,
            patient_reference=patient_reference,
            status=final_status,
            stages=stages,
            result=result_summary,
            errors=errors,
        )
