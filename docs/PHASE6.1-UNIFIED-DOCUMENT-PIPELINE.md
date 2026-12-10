# Phase 6.1 – Unified Document Processing Pipeline

## What changes

The existing `POST /api/v1/clinical/documents/upload` endpoint now invokes
the existing Clinical AI Orchestrator after extraction and GCS persistence.
The endpoint no longer performs a separate RAG indexing call, so a document
is indexed only once by the workflow.

Pipeline:

1. Upload and validate TXT, DOCX or PDF.
2. Extract selectable text, or use Document AI OCR for scanned PDFs.
3. Store the original bytes in GCS.
4. Invoke Clinical Abstraction Agent.
5. Synchronize extracted resources to FHIR using conditional identifiers.
6. Persist the abstraction in PostgreSQL only after successful FHIR sync.
7. Index the extracted text in Qdrant with GCS and OCR metadata.
8. Return the document and workflow identifiers and stage statuses.

## Idempotency

The workflow UUID is UUIDv5 derived from patient_reference and document_id.
The same upload retry therefore uses the same workflow ID. GCS upload already
uses `if_generation_match=0` and SHA-256 verification. Qdrant uses stable
point IDs and replaces chunks for the same patient/document ID. FHIR uses
conditional identifiers derived from the workflow ID. PostgreSQL uses the
workflow ID as the unique abstraction event ID.

This protects sequential retries. Concurrent duplicate requests are not
serialized by a database lock in this POC and should not be sent concurrently.

## Response

The upload response retains its existing fields and adds:

- `workflow_id`
- `workflow_status`
- `workflow_stages`
- `workflow_errors`
- `fhir_resources_synchronized`
- `abstraction_id`

HTTP 201 means the document was accepted and stored. Inspect
`workflow_status` and `workflow_stages` to determine whether downstream
processing completed or partially failed.

## Apply

Extract the ZIP at the project root, merging the `app` and `docs` directories.
The patch changes only:

- `app/routers/chat.py`
- `app/orchestrator/clinical_orchestrator.py`
- `app/schemas/document_upload.py`

It does not change `.env`, Docker Compose, GCP resources, Terraform state,
database volumes, or Qdrant volumes.

Then run:

```powershell
docker compose --profile ai --profile healthcare build api
docker compose --profile ai --profile healthcare up -d --force-recreate api
docker compose exec api python -m compileall -q app
```

Check OpenAPI and `/health` before testing an upload.

## Test with synthetic data

Use a new document ID for a new synthetic document. Reuse the same ID only
when retrying the exact same bytes and same patient reference.

The response should include all four stage statuses. A `partial_failure`
status is not equivalent to a successful end-to-end workflow; inspect the
stage statuses and API logs.

Use synthetic data only. The abstraction requires qualified human review
and is not a clinical decision system.
