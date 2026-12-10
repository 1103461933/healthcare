# Phase 8.1.7 — Empty criteria and natural-language age parsing

## Scope
This patch updates only `app/trials/eligibility_parser.py` and adds focused tests.
`app/trials/matching.py` is intentionally unchanged: the uploaded implementation
already evaluates `age_min`, `age_lt`, and compound `any_of`/`OR` criteria.

Changes:
- Parser version: 8.1.7.
- Explicit empty section labels (`None`, `N/A`, `Not applicable`, `Not specified`,
  `Not provided`, `Nil`, `No exclusion criteria`, `No inclusion criteria`) are
  treated as section metadata, not unsupported eligibility requirements.
- If both recognized sections explicitly contain no criteria, the parser returns
  empty criteria lists rather than a false "could not divide sections" warning.
- `Adults aged 18 years or older` and `Participants aged 18 years or older` are
  parsed as `age_min`.
- Existing age-bound and diabetes `any_of`/`OR` behavior is preserved.

## Apply (PowerShell)
Run from the repository root:
```powershell
Expand-Archive -Path .\healthcare-phase8.1.7-empty-age-fix.zip -DestinationPath .\phase817-patch -Force
python .\phase817-patch\apply_phase817.py
Copy-Item .\phase817-patch\tests\test_phase817_empty_and_age_language.py .\tests\ -Force
```

The apply script updates existing test assertions that expect parser version
8.1.6 to 8.1.7. It checks all source anchors before writing the parser.

## Validate
```powershell
python -m pytest -q tests/test_phase817_empty_and_age_language.py
python -m pytest -q
python -m compileall -q app tests
```
Do not rebuild Docker until the full test suite passes.

## Deployment after successful tests
```powershell
docker compose --profile ai --profile healthcare build api
docker compose --profile ai --profile healthcare up -d --no-deps --force-recreate api
```

No Terraform, GCP resources, `.env`, PostgreSQL, or Qdrant data are changed.
