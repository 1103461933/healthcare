# Phase 8.1.1 – Clinical Trial Matching Quality Improvements

## Purpose

Improve the reliability and auditability of the Phase 8.1 real-study matching workflow without changing its API contract, database schema, Terraform resources, Docker Compose services, credentials, or persistent volumes.

## Changes

### 1. Eligibility parser 8.1.1

- Avoids emitting a generic `diabetes mellitus` criterion when a line already specifies Type 1 or Type 2 diabetes.
- Deduplicates equivalent normalized criteria across repeated registry wording.
- Keeps the supported atomic criteria (for example, age, diagnosis, and HbA1c) while preserving only the unparsed residual as an `unsupported` criterion.
- Retains the original source sentence in `source_description` for auditability.
- Keeps unsupported or partially understood requirements as `unknown`; it does not infer that they are satisfied.

### 2. Clinical RAG evidence provenance

- Collapses identical retrieved text across different document IDs so identical note content is not treated as independent evidence.
- Retains all contributing source document references in `source_documents`.
- Extracted laboratory evidence includes its source-document references.
- Original Qdrant points and GCS objects are not deleted or modified.

### 3. Matching and score explanation

- Deduplicates semantically equivalent criteria before evaluation, including criteria supplied by external catalogs.
- Calculates the evidence coverage score from unique criteria only.
- Exposes numerator, denominator, and unique inclusion/exclusion totals in `criteria_summary`.
- Clarifies that evidence coverage is not a probability of eligibility.

### 4. Tests

New tests cover parser deduplication, preservation of unparsed residual requirements, merged RAG provenance, and score calculations using unique criteria.

## API compatibility

The existing endpoint remains:

`POST /api/v1/clinical/trial-matches/real`

Request fields remain `patient_reference` and `nct_id`. Existing response fields remain available; additional score breakdown fields and source provenance are additive. Parser version is reported as `8.1.1`.

## Deployment

Apply `PHASE8.1.1-INTEGRATION.patch` from the project root, run the focused tests and compile check, then rebuild and recreate only the API container.

No database migration is required. Do not run `terraform destroy`, remove Docker volumes, or clear Qdrant/GCS data as part of this phase.

## Safety and limitations

This is research-support software using synthetic patient data for development. It is not a clinical eligibility determination or medical advice. Unsupported criteria remain unknown and must be reviewed by qualified research staff against the original registry protocol and source records.
