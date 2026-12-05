# Healthcare AI Multi-Agent Platform — Phase 1

Local foundation for a synthetic-data healthcare AI POC. No GCP resources are created in this phase.

## Prerequisites
- Docker Desktop with Docker Compose v2
- Git
- Python 3.12 (optional for running tests outside Docker)

## Start the core services
```bash
cp .env.example .env
docker compose up --build -d
docker compose ps
```

API:
- Health: http://localhost:8080/health
- Readiness (includes PostgreSQL check): http://localhost:8080/ready
- OpenAPI: http://localhost:8080/docs

## Optional services
Start Qdrant:
```bash
docker compose --profile ai up -d
```
Qdrant dashboard/API: http://localhost:6333/dashboard

Start HAPI FHIR:
```bash
docker compose --profile healthcare up -d
```
FHIR endpoint: http://localhost:8081/fhir

Start both profiles:
```bash
docker compose --profile ai --profile healthcare up -d
```

## Stop
```bash
docker compose down
```
To also delete local databases and indexed data:
```bash
docker compose down -v
```
WARNING: `down -v` permanently deletes the local PostgreSQL, Qdrant and FHIR data volumes.

## Notes
- Default passwords are for isolated local development only.
- Use synthetic patient data exclusively.
- Do not expose PostgreSQL, Qdrant, or HAPI FHIR directly to the public internet.
- Phase 1 deliberately does not provision GCP resources. GCP deployment begins after local validation.

## Phase 4 — Clinical RAG

See [`PHASE4-CLINICAL-RAG.md`](PHASE4-CLINICAL-RAG.md) for the Qdrant-backed clinical document indexing and semantic retrieval workflow. It adds `POST /api/v1/clinical/documents` and the `search_clinical_documents` tool to the conversational agent. Use synthetic documents only.
