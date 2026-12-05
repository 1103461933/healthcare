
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
