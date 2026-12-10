# Phase 8.1.4 – Compound Criteria and Exclusion Logic

## Scope

This patch updates only:
- `app/trials/eligibility_parser.py`
- `app/trials/matching.py`
- `tests/test_phase814_compound_logic.py`

No Docker Compose, Terraform, database schema, GCP resources, persistent volumes,
or credentials are changed.

## Changes

1. Parser version is `8.1.4`.
2. Age consent timing is retained as context, not a separate unsupported criterion.
3. BMI criteria written as `Body mass index (BMI) >= N` are parsed as `bmi_min`.
4. Components use atom-specific descriptions rather than repeating the complete source sentence.
5. The Type 1 diabetes / ketoacidosis / hyperosmolar-state exclusion is represented as `any_of` (OR).
6. Prohibited medication classes in an inclusion exception become `medication_not_present`.
   - A documented prohibited medication makes the inclusion condition `not_met`.
   - No matching medication remains `unknown` unless the medication list is explicitly marked complete.
7. Matching fingerprints include medication classes, diagnosis aliases, and treatment-duration thresholds.
8. Missing diagnosis or medication records are not treated as proof of absence.

## Validation

Run the focused tests:

```powershell
python -m pytest -q tests/test_phase814_compound_logic.py
python -m compileall -q app tests
```

Then run the existing focused suite:

```powershell
python -m pytest -q `
    tests/test_eligibility_parser.py `
    tests/test_real_trial_matching_schema.py `
    tests/test_trial_matching.py `
    tests/test_clinicaltrials_client.py `
    tests/test_phase814_compound_logic.py
```

## Deployment

Only after tests pass:

```powershell
docker compose build api
docker compose up -d --no-deps --force-recreate api
Invoke-RestMethod http://localhost:8080/health
Invoke-RestMethod http://localhost:8080/ready
```

The clinical-trial matching endpoint remains research support only. Human review is
required; the score is evidence coverage, not a probability of trial eligibility.
