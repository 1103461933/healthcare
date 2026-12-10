# Phase 8.1 — Real ClinicalTrials.gov Patient-to-Trial Matching

## Goal

Match one patient already represented in the platform's FHIR backend against one real ClinicalTrials.gov study identified by its NCT ID. The endpoint retrieves the current public study record, normalizes a conservative subset of eligibility statements, compares those rules with patient-scoped FHIR and RAG evidence, and persists the result in PostgreSQL.

This is research-support software only. It does not determine eligibility, make clinical decisions, or replace review by a qualified research team.

## Endpoint

`POST /api/v1/clinical/trial-matches/real`

Header: `X-API-Key: <CHAT_API_KEY>`

Request:

```json
{
  "patient_reference": "PAT-SYN-005",
  "nct_id": "NCT07868939"
}
```

The NCT ID must match `NCT` followed by eight digits. Lowercase input is normalized to uppercase.

## Processing flow

1. The backend requests the full current study record from ClinicalTrials.gov API v2 using only the public NCT ID. Patient data is never sent to ClinicalTrials.gov.
2. The raw public study record is upserted into PostgreSQL `clinical_trial_registry`.
3. Eligibility text is split into inclusion and exclusion sections.
4. The deterministic parser extracts only a limited allowlist: age bounds, HbA1c ranges/thresholds, selected diagnoses, selected medication exposure, and selected drug hypersensitivity statements.
5. Unsupported or complex statements are retained as `unsupported` criteria. They evaluate as `unknown`; they are never silently considered satisfied.
6. The existing matching agent retrieves the patient's FHIR resources and patient-scoped RAG passages, evaluates supported rules, and keeps evidence provenance.
7. The result is saved in `clinical_trial_match_runs` and returned with the NCT source URL, parser version, original eligibility text, supported/unsupported counts, and study metadata.

## Parser boundaries

Parser version: `8.1.0`.

Supported rule types include:
- `diagnosis_present`
- `medication_present`
- `allergy_present`
- `age_range`, `age_min`, `age_max`, `age_lt`, `age_gt`
- `lab_range`, `lab_min`, `lab_max` for HbA1c

Complex criteria such as BMI, pregnancy, renal function, duration of stable therapy, severe hypoglycemia, consent requirements, and multi-part investigator judgments remain unsupported unless explicitly modeled in a future parser version. Unsupported criteria are included in the result and keep the assessment at `requires_more_information`.

Structured ClinicalTrials.gov `minimumAge` and `maximumAge` are used when the free-text parser has not already extracted the corresponding age bound.

## Example PowerShell request

```powershell
$body = @{
    patient_reference = "PAT-SYN-005"
    nct_id = "NCT07868939"
} | ConvertTo-Json

$result = Invoke-RestMethod `
    -Uri "http://localhost:8080/api/v1/clinical/trial-matches/real" `
    -Method POST `
    -Headers @{ "X-API-Key" = $chatKey } `
    -ContentType "application/json" `
    -Body $body

$result | ConvertTo-Json -Depth 30
```

Retrieve the persisted run with the existing endpoint:

`GET /api/v1/clinical/trial-matches/{match_run_id}`

## Cost and data boundaries

- No new GCP infrastructure is introduced.
- The public ClinicalTrials.gov API does not require an API key.
- No Gemini text-generation call is made by the parser/matcher.
- Patient-scoped RAG retrieval still generates an embedding using the configured Vertex AI embedding model and queries Qdrant; this may incur the existing embedding cost.
- The public trial record is stored in PostgreSQL; patient facts and match results remain in the existing platform databases.
- Use synthetic data for POC testing. Do not upload real patient data to this demo.

## Validation

```powershell
python -m pytest -q tests/test_eligibility_parser.py tests/test_real_trial_matching_schema.py tests/test_trial_matching.py tests/test_clinicaltrials_client.py

docker compose exec api python -m compileall -q app

docker compose --profile ai --profile healthcare build api

docker compose --profile ai --profile healthcare up -d --force-recreate api
```

Check `/health` and `/ready` before invoking the endpoint.
