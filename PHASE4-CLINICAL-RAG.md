# Phase 4 — Clinical RAG with Qdrant

## What this phase adds

This phase adds patient-scoped semantic retrieval for synthetic narrative clinical documents.

- `ClinicalRAGAgent` chunks a document, creates Vertex AI embeddings, and indexes chunks in Qdrant.
- `POST /api/v1/clinical/documents` indexes a synthetic document.
- `search_clinical_documents` is the third Function Calling tool available to `ConversationalAgent`.
- Every Qdrant search is filtered server-side by the `patient_reference` supplied to the chat endpoint. The model cannot choose another patient.
- The existing Clinical Worker, FHIR retrieval, and PostgreSQL retrieval flows remain separate and unchanged.

## Services and models

- Qdrant: `http://qdrant:6333` inside Docker Compose; `http://localhost:6333` from Windows.
- Embedding model: `gemini-embedding-001` through Vertex AI and Application Default Credentials.
- Vector dimensions: `768` for both indexing and query embeddings.
- Collection: `clinical_documents`.
- Distance: cosine.

The embedding model and dimensions must remain identical for indexing and searching. If the embedding model or dimensions change, re-embed the collection rather than mixing vector spaces.

## Configuration

The API service receives these variables from Docker Compose:

```dotenv
QDRANT_URL=http://qdrant:6333
QDRANT_COLLECTION=clinical_documents
EMBEDDING_MODEL=gemini-embedding-001
EMBEDDING_DIMENSIONS=768
```

The Qdrant service is under the `ai` profile. Start it with the API:

```powershell
docker compose --profile ai --profile healthcare up -d --build api qdrant
```

Check the local Qdrant health endpoint:

```powershell
Invoke-RestMethod http://localhost:6333/healthz
```

## Index a synthetic clinical note

The document endpoint uses the same local POC `X-API-Key` as `/api/v1/chat`.

```powershell
$chatKey = (
    Get-Content .env |
    Where-Object { $_ -match '^CHAT_API_KEY=' } |
    Select-Object -Last 1
) -replace '^CHAT_API_KEY=', ''

$headers = @{ "X-API-Key" = $chatKey }

$document = @{
    patient_reference = "PAT-SYN-005"
    title = "Synthetic discharge summary"
    document_type = "discharge_summary"
    source = "synthetic-test-document"
    document_id = "PAT-SYN-005-discharge-001"
    content = "Synthetic discharge note for PAT-SYN-005. The record documents Type 2 diabetes mellitus and Metformin 500 mg twice daily. The note states that a previous adverse reaction to Metformin is not documented. HbA1c is recorded as 7.2 percent. This synthetic narrative is provided only to validate semantic retrieval and is not a clinical recommendation."
} | ConvertTo-Json -Depth 5

Invoke-RestMethod `
    -Method Post `
    -Uri "http://localhost:8080/api/v1/clinical/documents" `
    -Headers $headers `
    -ContentType "application/json" `
    -Body $document
```

Expected response fields: `document_id`, `patient_reference`, `chunks_indexed`, and `collection`.

## Test semantic retrieval through the conversational agent

```powershell
$body = @{
    patient_reference = "PAT-SYN-005"
    message = "Search the clinical notes for any mention of a previous adverse reaction to Metformin. What does the note say?"
} | ConvertTo-Json

Invoke-RestMethod `
    -Method Post `
    -Uri "http://localhost:8080/api/v1/chat" `
    -Headers $headers `
    -ContentType "application/json" `
    -Body $body
```

Expected tool: `search_clinical_documents`.
Expected source: `Qdrant (clinical document RAG)`.

The answer must distinguish the content of the synthetic note from structured FHIR resources and saved abstractions. If Qdrant has no matching document, the agent must say that no relevant narrative passage was found.

## Current limitations and safety

- This phase accepts plain text only. PDF/DOCX extraction and OCR are not included yet.
- Only synthetic data may be indexed. Do not upload real patient information.
- The endpoint is protected by a shared local POC API key, not production user authentication or patient authorization.
- Qdrant payloads contain patient reference and document metadata. Search filtering is enforced in backend code, not delegated to Gemini.
- This RAG flow retrieves passages; it does not establish clinical truth, diagnose, or recommend treatment.
- No automatic document retention or deletion policy is implemented yet.
