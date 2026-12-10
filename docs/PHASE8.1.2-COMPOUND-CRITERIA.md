# Phase 8.1.2 — Compound Eligibility Criteria

## Purpose

Phase 8.1.2 prevents a compound ClinicalTrials.gov eligibility sentence from being marked satisfied when only one of its extracted facts is present. The parser groups extracted atoms and any unparsed residual from the same source sentence into one `all_of` criterion. The matcher evaluates the group conservatively:

- `met` only when every component is `met`;
- `not_met` when at least one required component is `not_met`;
- `unknown` otherwise, including when any component remains unsupported.

Nested component evaluations retain their IDs, evidence, and reasons. Unsupported components remain available through `unsupported_criteria` for human review. The matching score counts unique top-level protocol criteria and only counts a compound criterion as satisfied when all its components are verified. Parser supported/unsupported counts report atomic leaf criteria, including nested components.

## Safety and scope

- Deterministic parsing only; no LLM calls were added.
- No patient data is sent to ClinicalTrials.gov.
- No database schema, Terraform, GCP resource, Docker Compose, secret, or volume changes.
- No Qdrant documents or stored match runs are deleted.
- Results remain research support only and require qualified human review.

## Validation

```powershell
python -m pytest -q tests/test_eligibility_parser.py tests/test_real_trial_matching_schema.py tests/test_trial_matching.py tests/test_clinicaltrials_client.py
python -m compileall -q app tests
```

Expected targeted test result: `25 passed`.

## Deployment

```powershell
git apply --check PHASE8.1.2-INTEGRATION.patch
git apply PHASE8.1.2-INTEGRATION.patch
python -m pytest -q tests/test_eligibility_parser.py tests/test_real_trial_matching_schema.py tests/test_trial_matching.py tests/test_clinicaltrials_client.py
python -m compileall -q app tests
docker compose --profile ai --profile healthcare build api
docker compose --profile ai --profile healthcare up -d --force-recreate api
Invoke-RestMethod http://localhost:8080/health
Invoke-RestMethod http://localhost:8080/ready
```

Re-run the real-study endpoint with synthetic patient `PAT-SYN-005` and `NCT07868939` to compare with Phase 8.1.1. Do not treat an evidence-coverage score as a probability of eligibility.
