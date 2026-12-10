# Phase 8.1.5 — Diabetes exclusion logic

## Purpose
Correctly parse diabetes-related exclusion wording as alternatives (`any_of` / `OR`).

## Changes
- Supports the short phrase: Type 1 diabetes OR any other diabetes type except Type 2.
- Supports the full protocol phrase when ketoacidosis and/or hyperosmolar state/coma are also listed.
- Emits atomic `diagnosis_present` components with specific descriptions and terms.
- Emits only alternatives actually stated in the source text.
- Does not infer a negative finding from missing patient data; matching remains evidence-based and may return `unknown`.
- Parser version: `8.1.5`.

## Safety
This patch changes only parser logic and adds focused tests. It does not modify infrastructure, credentials, database records, FHIR resources, Qdrant data, or Docker configuration.
