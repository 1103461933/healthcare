# Phase 7.1 – Clinical Trial Matching quality fixes

This patch addresses issues found during the first end-to-end test of Phase 7.

## Changes

1. De-duplicates diagnosis and medication facts gathered from FHIR.
2. De-duplicates repeated RAG passages by document ID and normalized text.
3. Extracts a deliberately small allowlist of explicit HbA1c and LDL value/unit statements from patient-scoped RAG passages and makes them available to lab-range criteria. Extracted values retain document provenance.
4. Treats missing diagnosis, medication, and allergy records as `unknown`, not as proof that a condition, medication, or allergy is absent.
5. Adds explicit `diagnosis_absent` and `allergy_absent` criterion types. They can be satisfied only by explicit negative evidence in retrieved text; a missing FHIR resource is not enough.
6. Adds per-match criterion counts and clarifies that `matching_score` is an evidence-coverage score, not probability of eligibility.

## Expected result for PAT-SYN-005

- HbA1c 7.2% can satisfy the synthetic 6.5–10.0% range when retrieved from the synthetic clinical notes, even if no FHIR Observation exists.
- Age remains `unknown` if Patient.birthDate is absent.
- “The note does not document a previous adverse reaction” does not establish absence of an allergy; the allergy criterion remains `unknown`.
- Repeated diagnosis and medication facts are returned once each.
- A match requiring unresolved criteria returns `requires_more_information` and always requires human review.

## Limitations

Document extraction is regex-based and intentionally limited to explicit HbA1c and LDL patterns. It does not infer units, normalize between measurement systems, infer negative findings from silence, or replace clinical abstraction. Validate all extracted evidence against its source document. This remains a synthetic-data research-support POC.
