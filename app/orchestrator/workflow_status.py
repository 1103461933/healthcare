from enum import StrEnum


class WorkflowStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIAL_FAILURE = "partial_failure"
    FAILED = "failed"


class StageStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


def initial_stages() -> dict[str, str]:
    return {
        "clinical_abstraction": StageStatus.PENDING.value,
        "fhir_sync": StageStatus.PENDING.value,
        "postgres_persistence": StageStatus.PENDING.value,
        "rag_indexing": StageStatus.PENDING.value,
    }
