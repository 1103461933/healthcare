# Phase 8 — ClinicalTrials.gov API v2 integration

## Scope

This phase adds a small asynchronous HTTP client and two protected API endpoints to the existing FastAPI service. It does not add a paid cloud service, database, container, or API key. ClinicalTrials.gov API v2 is queried over HTTPS.

## Endpoints

- `POST /api/v1/clinical/trials/search` — search by condition and optional intervention/location/status. Default status is `RECRUITING`; page size is capped at 50. The response returns the API pagination token.
- `GET /api/v1/clinical/trials/{nct_id}` — retrieve one study by NCT identifier.

Both endpoints use the existing `X-API-Key` authentication dependency.

## Example (PowerShell)

```powershell
$body = @{
    condition = "Type 2 diabetes mellitus"
    intervention = "Metformin"
    location = "Colombia"
    status = "RECRUITING"
    page_size = 10
} | ConvertTo-Json

$result = Invoke-RestMethod `
    -Uri "http://localhost:8080/api/v1/clinical/trials/search" `
    -Method Post `
    -Headers @{ "X-API-Key" = $chatKey } `
    -ContentType "application/json" `
    -Body $body

$result | ConvertTo-Json -Depth 20
```

Retrieve a specific record:

```powershell
Invoke-RestMethod `
    -Uri "http://localhost:8080/api/v1/clinical/trials/NCT01234567" `
    -Headers @{ "X-API-Key" = $chatKey }
```

## Important boundaries

- This phase only searches and retrieves registry records. It does not parse free-text eligibility criteria into executable rules and does not run real-trial patient matching yet.
- Do not interpret `RECRUITING` as confirmation that a site is recruiting in a particular country. Verify the individual location and contact the study team.
- Registry data can change. The NCT identifier and source URL should be retained in any later matching result.
- All patient examples must remain synthetic. A qualified research team must review every criterion; the service is not a clinical eligibility decision system.

## Validation

```powershell
python -m pytest -q tests/test_clinicaltrials_client.py
docker compose exec api python -m compileall -q app
```

## Local PostgreSQL cache

Every successful search and detail lookup upserts returned public study records into `clinical_trial_registry`, keyed by NCT ID. The cache can be read without a new external request:

`GET /api/v1/clinical/trials/cache/{nct_id}`

The `updated_at` timestamp is returned as `cached_at`. A fresh `/search` call still contacts ClinicalTrials.gov so status and recruitment information are not silently treated as current from an old cache entry.
