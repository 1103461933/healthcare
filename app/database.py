
import os
from uuid import UUID, uuid4

from sqlalchemy import (
    Column,
    DateTime,
    JSON,
    MetaData,
    String,
    Table,
    func,
    insert,
    select,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import create_async_engine


DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://healthcare:healthcare_dev_only@postgres:5432/healthcare",
)

engine = create_async_engine(
    DATABASE_URL,
    pool_pre_ping=True,
)

metadata = MetaData()

clinical_abstractions = Table(
    "clinical_abstractions",
    metadata,
    Column(
        "id",
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    ),
    Column(
        "event_id",
        PG_UUID(as_uuid=True),
        nullable=True,
        unique=True,
    ),
    Column(
        "patient_reference",
        String(128),
        nullable=True,
        index=True,
    ),
    Column(
        "result",
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False,
    ),
    Column(
        "usage",
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False,
    ),
    Column(
        "status",
        String(20),
        nullable=False,
        default="completed",
    ),
    Column(
        "created_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    ),
)


async def create_tables():
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)


async def get_abstraction_by_event_id(event_id: UUID):
    query = select(clinical_abstractions).where(
        clinical_abstractions.c.event_id == event_id
    )

    async with engine.connect() as connection:
        result = await connection.execute(query)
        record = result.mappings().first()

    return dict(record) if record else None


async def save_clinical_abstraction(
    patient_reference: str | None,
    result: dict,
    usage: dict,
    event_id: UUID | None = None,
) -> UUID:

    abstraction_id = uuid4()

    values = {
        "id": abstraction_id,
        "event_id": event_id,
        "patient_reference": patient_reference,
        "result": result,
        "usage": usage,
        "status": "completed",
    }

    async with engine.begin() as connection:

        if event_id is None:
            await connection.execute(
                insert(clinical_abstractions).values(**values)
            )
            return abstraction_id

        statement = (
            pg_insert(clinical_abstractions)
            .values(**values)
            .on_conflict_do_nothing(
                index_elements=[clinical_abstractions.c.event_id]
            )
            .returning(clinical_abstractions.c.id)
        )

        inserted_id = await connection.scalar(statement)

        if inserted_id is not None:
            return inserted_id

        existing_id = await connection.scalar(
            select(clinical_abstractions.c.id).where(
                clinical_abstractions.c.event_id == event_id
            )
        )

        if existing_id is None:
            raise RuntimeError(
                "Could not retrieve abstraction after duplicate event."
            )

        return existing_id


async def get_clinical_abstraction(abstraction_id: UUID):

    query = select(clinical_abstractions).where(
        clinical_abstractions.c.id == abstraction_id
    )

    async with engine.connect() as connection:
        result = await connection.execute(query)
        record = result.mappings().first()

    return dict(record) if record else None


async def get_patient_abstractions(
    patient_reference: str,
    limit: int = 5,
) -> list[dict]:
    """Return the most recent saved abstractions for one patient."""
    safe_limit = max(1, min(limit, 10))
    query = (
        select(clinical_abstractions)
        .where(clinical_abstractions.c.patient_reference == patient_reference)
        .order_by(clinical_abstractions.c.created_at.desc())
        .limit(safe_limit)
    )
    async with engine.connect() as connection:
        result = await connection.execute(query)
        records = result.mappings().all()
    return [dict(record) for record in records]

# ---------------------------------------------------------------------
# Clinical workflow persistence
# ---------------------------------------------------------------------

clinical_workflows = Table(
    "clinical_workflows",
    metadata,
    Column("id", PG_UUID(as_uuid=True), primary_key=True),
    Column("patient_reference", String(128), nullable=False, index=True),
    Column("status", String(32), nullable=False),
    Column("stages", JSON().with_variant(JSONB, "postgresql"), nullable=False),
    Column("result", JSON().with_variant(JSONB, "postgresql"), nullable=True),
    Column("errors", JSON().with_variant(JSONB, "postgresql"), nullable=False),
    Column(
        "created_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    ),
    Column(
        "updated_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    ),
)


async def upsert_clinical_workflow(
    *,
    workflow_id: UUID,
    patient_reference: str,
    status: str,
    stages: dict,
    result: dict | None,
    errors: list[str],
) -> None:
    values = {
        "id": workflow_id,
        "patient_reference": patient_reference,
        "status": status,
        "stages": stages,
        "result": result,
        "errors": errors,
    }

    statement = (
        pg_insert(clinical_workflows)
        .values(**values)
        .on_conflict_do_update(
            index_elements=[clinical_workflows.c.id],
            set_={
                "patient_reference": patient_reference,
                "status": status,
                "stages": stages,
                "result": result,
                "errors": errors,
                "updated_at": func.now(),
            },
        )
    )

    async with engine.begin() as connection:
        await connection.execute(statement)


async def get_clinical_workflow(workflow_id: UUID) -> dict | None:
    query = select(clinical_workflows).where(
        clinical_workflows.c.id == workflow_id
    )

    async with engine.connect() as connection:
        result = await connection.execute(query)
        record = result.mappings().first()

    return dict(record) if record else None


# ---------------------------------------------------------------------
# Clinical trial matching run persistence
# ---------------------------------------------------------------------

clinical_trial_match_runs = Table(
    "clinical_trial_match_runs",
    metadata,
    Column("id", PG_UUID(as_uuid=True), primary_key=True),
    Column("patient_reference", String(128), nullable=False, index=True),
    Column("status", String(32), nullable=False),
    Column("result", JSON().with_variant(JSONB, "postgresql"), nullable=False),
    Column(
        "created_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    ),
)


async def save_trial_match_run(
    *, match_run_id: UUID, patient_reference: str, result: dict
) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            insert(clinical_trial_match_runs).values(
                id=match_run_id,
                patient_reference=patient_reference,
                status="completed",
                result=result,
            )
        )


async def get_trial_match_run(match_run_id: UUID) -> dict | None:
    query = select(clinical_trial_match_runs).where(
        clinical_trial_match_runs.c.id == match_run_id
    )
    async with engine.connect() as connection:
        result = await connection.execute(query)
        record = result.mappings().first()
    return dict(record) if record else None

# ---------------------------------------------------------------------
# ClinicalTrials.gov registry cache (public study records only)
# ---------------------------------------------------------------------

clinical_trial_registry = Table(
    "clinical_trial_registry",
    metadata,
    Column("nct_id", String(16), primary_key=True),
    Column("record", JSON().with_variant(JSONB, "postgresql"), nullable=False),
    Column(
        "updated_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    ),
)


async def cache_clinical_trial_records(records: list[dict]) -> None:
    if not records:
        return
    values = []
    for record in records:
        protocol = record.get("protocolSection") or {}
        identification = protocol.get("identificationModule") or {}
        nct_id = identification.get("nctId")
        if nct_id:
            values.append({"nct_id": nct_id, "record": record})
    if not values:
        return
    statement = pg_insert(clinical_trial_registry).values(values)
    statement = statement.on_conflict_do_update(
        index_elements=[clinical_trial_registry.c.nct_id],
        set_={"record": statement.excluded.record, "updated_at": func.now()},
    )
    async with engine.begin() as connection:
        await connection.execute(statement)


async def get_cached_clinical_trial(nct_id: str) -> dict | None:
    query = select(clinical_trial_registry).where(
        clinical_trial_registry.c.nct_id == nct_id
    )
    async with engine.connect() as connection:
        result = await connection.execute(query)
        record = result.mappings().first()
    return dict(record) if record else None
