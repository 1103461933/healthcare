# Phase 8.1.3 — Clinical Trial Matching Improvements

## Scope

This is an additive application-code update based on the Phase 8.1.2 source files supplied for review.

### Changes
- Parses explicit BMI minimum thresholds as `bmi_min`.
- Extracts patient BMI from retrieved clinical documents only when a numeric value and explicit `kg/m2` unit are present.
- Evaluates BMI conservatively: missing value or missing/incompatible unit remains `unknown`.
- Parses explicit stable-treatment duration (days/weeks/months/years) into `treatment_duration`.
- Evaluates treatment duration only when retrieved patient documentation explicitly states a stable duration. Medication presence alone is not duration evidence.
- Recognizes selected prohibited medication classes (amylin analogue, DPP-4 inhibitor, GLP-1 agonist, dual GLP-1/GIP agonist). Known drug-to-class mappings are limited to the allowlist in the matcher; absence from an incomplete medication list remains `unknown`.
- Applies AND semantics to compound inclusion criteria and OR semantics to exclusion lines containing alternatives.
- Avoids adding a duplicate structured minimum/maximum age when that age criterion is already nested in a compound text criterion.
- Counts nested `any_of` / OR compounds as atomic leaves for parser support metrics.
- Keeps unsupported criteria visible and requires human review.

## Safety behavior

- No clinical fact is inferred from absence of a FHIR resource.
- No BMI unit is inferred when absent from source evidence.
- No treatment duration is inferred from the medication name or medication-presence record.
- Unsupported criteria remain `unknown`.
- `human_review_required` remains true.
- Matching score remains evidence coverage, not probability of trial eligibility.

## Files

- `app/trials/eligibility_parser.py`
- `app/trials/matching.py`
- `app/routers/real_trial_matching.py`
- `tests/test_eligibility_parser.py`
- `tests/test_trial_matching.py`

## Validation performed during patch preparation

- 25 focused parser/matching tests passed.
- Python compilation passed for the updated source files.
- The tests were run against the supplied Phase 8.1.2 source plus a local test harness; re-run the commands below in the project repository before deployment.

## Deployment

From the repository root in PowerShell:

```powershell
Expand-Archive `
    -Path .\healthcare-phase8.1.3-matching-improvements.zip `
    -DestinationPath . `
    -Force

python -m pytest -q `
    tests/test_eligibility_parser.py `
    tests/test_real_trial_matching_schema.py `
    tests/test_trial_matching.py `
    tests/test_clinicaltrials_client.py

python -m compileall -q app tests

docker compose build api
docker compose up -d --no-deps --force-recreate api

Invoke-RestMethod http://localhost:8080/health
Invoke-RestMethod http://localhost:8080/ready
```

Then repeat the existing real matching request for synthetic patient `PAT-SYN-005` and study `NCT07868939`.

No Terraform, Compose, database schema, Qdrant collection, volume, secret, or GCP resource changes are included.
