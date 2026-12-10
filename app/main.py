
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text

from app.database import engine, create_tables
from app.routers.clinical import router as clinical_router
from app.routers.chat import router as chat_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize database tables
    await create_tables()

    yield

    # Close database connections
    await engine.dispose()


app = FastAPI(
    title="Healthcare AI Multi-Agent Platform",
    version="0.4.0",
    description=(
        "Synthetic-data POC for clinical abstraction, conversational AI, "
        "and patient-scoped RAG powered by Vertex AI Gemini and Qdrant."
    ),
    lifespan=lifespan,
)

app.include_router(clinical_router)
app.include_router(chat_router)

from app.routers.clinical_workflow import router as clinical_workflow_router

app.include_router(clinical_workflow_router)


@app.get("/health", tags=["operations"])
async def health():
    return {
        "status": "healthy",
        "service": "api-gateway",
    }


@app.get("/ready", tags=["operations"])
async def ready():
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

        return {
            "status": "ready",
            "database": "connected",
        }

    except Exception:
        return {
            "status": "not_ready",
            "database": "unavailable",
        }

from app.routers.trial_matching import router as trial_matching_router

app.include_router(trial_matching_router)

from app.routers.clinical_trials import router as clinical_trials_router
app.include_router(clinical_trials_router)

from app.routers.real_trial_matching import router as real_trial_matching_router
app.include_router(real_trial_matching_router)
