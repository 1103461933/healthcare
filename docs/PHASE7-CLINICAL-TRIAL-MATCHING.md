# Phase 7 - Clinical Trial Matching Agent

## Purpose

This phase adds an explainable, deterministic matching POC against a small **synthetic** clinical-trial catalog. It reads patient facts from the configured FHIR backend, retrieves supporting narrative context from the existing patient-scoped Qdrant RAG collection, evaluates structured criteria, and persists each run in PostgreSQL.

The catalog is not a registry of real studies. The matching output is not medical advice and is not a clinical eligibility determination. A qualified research team must verify every criterion and source record.

## Architecture

1. FastAPI validates the existing `X-API-Key`.
2. `ClinicalTrialMatchingAgent` locates the patient in FHIR.
3. It retrieves `Condition`, `MedicationStatement`, `AllergyIntolerance`, and `Observation` resources for that patient.
4. It searches Qdrant with a patient filter for related narrative context. RAG passages are returned as supporting context and do not independently determine criterion status.
5. The deterministic evaluator compares supported criterion types: `diagnosis_present`, `medication_present`, `allergy_present`, `age_range`, and `lab_range`.
6. The result, including evidence and unknown criteria, is persisted in `clinical_trial_match_runs`.

## Endpoints

### Run matching

`POST /api/v1/clinical/trial-matches`

Headers:

`X-API-Key: <CHAT_API_KEY>`

Body:

```json
{
  "patient_reference": "PAT-SYN-005",
  "top_k": 10
}
```

### Retrieve a saved run

`GET /api/v1/clinical/trial-matches/{match_run_id}`

Uses the same API key header.

## Assessment semantics

- `potential_match`: all represented inclusion and exclusion criteria are consistent with available structured data.
- `requires_more_information`: no known disqualifying criterion was found, but at least one criterion is unknown due to missing data.
- `not_potential_match`: at least one inclusion criterion is not met or an exclusion criterion is present.

Each criterion is `met`, `not_met`, or `unknown`. Missing data is not treated as a negative clinical finding. The `matching_score` is a transparent POC indicator (criteria consistent with available data divided by the number of represented criteria); it is not a probability of eligibility.

## Synthetic catalog

`data/synthetic_clinical_trials.json` contains three fictitious records covering positive, negative, and incomplete-information scenarios. Do not replace it with real trial records without implementing source provenance, versioning, registry identifiers, terminology normalization, unit conversion, date handling, and a formal clinical validation process.

## Validation

Run the focused tests:

```powershell
python -m pytest -q tests/test_trial_matching.py
```

Then rebuild and start the API:

```powershell
docker compose --profile ai --profile healthcare build api
docker compose --profile ai --profile healthcare up -d --force-recreate api
```

The API startup creates the new table through the existing SQLAlchemy `create_tables()` lifecycle. No volume deletion or destructive database operation is required.
