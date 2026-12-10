# Phase 6 – Clinical AI Orchestrator

## Scope

This phase adds a synchronous, API-driven orchestrator that coordinates the
existing Clinical Abstraction Agent, FHIR client, PostgreSQL persistence and
Clinical RAG Agent. It does not replace the Pub/Sub worker and does not add
cloud infrastructure.

The workflow accepts clinical text. The existing document upload endpoint
continues to handle TXT, DOCX, digital PDF and scanned PDF/OCR uploads.
Automatic hand-off from the upload endpoint into this orchestrator is a
separate integration step.

## Workflow

1. Clinical Abstraction Agent extracts structured fields from the supplied text.
2. FHIR synchronization creates patient-linked resources using conditional
   identifiers derived from the workflow UUID.
3. PostgreSQL stores the abstraction only after successful FHIR synchronization,
   preserving the existing worker's persistence rule.
4. Clinical RAG Agent indexes the original supplied text in Qdrant.
5. The workflow record stores each stage status and a compact result summary.

RAG indexing is attempted even if FHIR synchronization fails, because the
document indexing stage is independently useful. In that case the overall
workflow is `partial_failure`.

## API

### Execute

`POST /api/v1/clinical/workflows`

Header: `X-API-Key: <CHAT_API_KEY>`

Example request (synthetic data only):

```json
{
  "patient_reference": "PAT-SYN-005",
  "document_title": "Synthetic clinical workflow note",
  "document_type": "progress_note",
  "clinical_text": "Synthetic clinical note: Patient has Type 2 diabetes mellitus. Metformin 500 mg twice daily is documented. HbA1c is 7.2 percent. This record is for software testing only."
}
```

Optional `workflow_id` can be supplied as a UUID to retry the same workflow.
FHIR resource identifiers and the Qdrant document ID are deterministic for
that workflow ID. A workflow already marked `completed` returns its stored
result without executing again.

### Retrieve status

`GET /api/v1/clinical/workflows/{workflow_id}`

Header: `X-API-Key: <CHAT_API_KEY>`

## Stage statuses

- `pending`
- `running`
- `completed`
- `failed`
- `skipped`

Overall statuses:

- `running`
- `completed`
- `partial_failure`
- `failed`

## Apply patch

Extract the ZIP at the project root so that its `app/` and `docs/` folders
merge into the existing project. The patch does not include `.env`, `.git`,
ADC credentials, Terraform state, or Docker volumes.

After applying:

```powershell
docker compose --profile ai --profile healthcare build api
docker compose --profile ai --profile healthcare up -d --force-recreate api
docker compose exec api python -m compileall -q app
```

The workflow table is created automatically by the existing `create_tables()`
startup routine. No existing database or Qdrant volume needs to be deleted.

## Safety

Use synthetic records only. The abstraction is an extraction aid, not a
clinical decision. Human review remains required. The workflow endpoint uses
the existing shared API key and patient-scoped FHIR/RAG components.
