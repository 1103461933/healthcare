# Phase 3 — Conversational AI Agent

## What this adds

This phase adds `POST /api/v1/chat` without changing the existing Pub/Sub Clinical Worker.

The API receives a `patient_reference` and a natural-language question. Gemini can request two backend tools:

1. `get_fhir_clinical_records`: resolves the patient using the configured FHIR backend and searches the patient's Condition, MedicationStatement, AllergyIntolerance and Observation resources.
2. `get_saved_abstractions`: retrieves up to five recent records from PostgreSQL for that exact `patient_reference`.

The backend fixes the patient scope before the model call. The model cannot provide a different patient ID to either tool. FHIR resource fields are projected through an allowlist before being returned to Gemini.

## Local configuration

Add a strong random key to the root `.env` file. In PowerShell, from the repository root:

```powershell
$bytes = New-Object byte[] 32
[System.Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
$key = [Convert]::ToBase64String($bytes)

if (Test-Path .env) {
    $lines = Get-Content .env
    if ($lines -match '^CHAT_API_KEY=') {
        $lines = $lines -replace '^CHAT_API_KEY=.*$', "CHAT_API_KEY=$key"
        $lines | Set-Content .env
    }
    else {
        Add-Content .env "`nCHAT_API_KEY=$key"
    }
}
else {
    Set-Content .env "CHAT_API_KEY=$key"
}
```

Ensure `.env` also contains the existing project, Gemini and Healthcare API settings. For this project's current GCP FHIR deployment, confirm:

```dotenv
FHIR_BACKEND=gcp
GOOGLE_CLOUD_FHIR_BASE_URL=https://healthcare.googleapis.com/v1/projects/PROJECT_ID/locations/REGION/datasets/DATASET_ID/fhirStores/FHIR_STORE_ID/fhir
```

Keep the actual `.env` file private. Do not commit it or paste its contents into chat.

## Rebuild and start

```powershell
docker compose --profile ai --profile healthcare config
docker compose --profile ai --profile healthcare up -d --build api
docker compose logs -f api
```

The API container must have the same read-only ADC mount already used by the project, and its service account/user credentials must have permission to read the FHIR store. The API service now receives `FHIR_BACKEND`, `GOOGLE_CLOUD_FHIR_BASE_URL` and `CHAT_API_KEY`.

## Test with a synthetic patient

```powershell
$chatKey = (Get-Content .env | Where-Object { $_ -match '^CHAT_API_KEY=' } | Select-Object -Last 1) -replace '^CHAT_API_KEY=', ''

$headers = @{
    "X-API-Key" = $chatKey
}

$body = @{
    patient_reference = "PAT-SYN-005"
    message = "What diagnoses, medications and laboratory observations are recorded for this patient?"
} | ConvertTo-Json

Invoke-RestMethod `
    -Method Post `
    -Uri "http://localhost:8080/api/v1/chat" `
    -Headers $headers `
    -ContentType "application/json" `
    -Body $body
```

The response includes `answer`, `sources`, `tools_used` and Gemini token usage. The model should use the FHIR tool and/or PostgreSQL tool according to the question.

## Security and scope limitations

- This is a local proof of concept for synthetic data only. Do not submit real patient information.
- `CHAT_API_KEY` is a shared development key, not user identity, patient authorization, or production-grade authentication.
- The endpoint currently scopes data to the `patient_reference` in the request. Before any shared or production deployment, integrate identity authentication and enforce a server-side authorization check mapping the authenticated principal to permitted patient references. Do not rely on a user-supplied patient reference alone.
- Use least-privilege IAM for the FHIR store. The model never receives Google credentials and never executes SQL.
- The FHIR retrieval currently requests up to 100 matching resources per resource type. Pagination and audit-grade provenance can be added in a later hardening phase.
- This assistant summarizes stored data only; it must not be used for diagnosis, treatment recommendations, or clinical decisions.
- The initial endpoint is stateless: conversation history and multi-turn session storage are not implemented yet.
