# Phase 2 — Vertex AI and Clinical Abstraction

Copy the `app/` and `tests/` folders into the Phase 1 repository, preserving existing files.

## GCP authentication (run on the host)
```bash
gcloud auth login
gcloud config set project YOUR_GCP_PROJECT_ID
gcloud services enable aiplatform.googleapis.com --project=YOUR_GCP_PROJECT_ID
gcloud auth application-default login
gcloud auth application-default set-quota-project YOUR_GCP_PROJECT_ID
```
Grant the calling identity the least-privilege Vertex AI permissions required by your organization (typically Vertex AI User).

## Add to `.env`
```dotenv
GOOGLE_CLOUD_PROJECT=YOUR_GCP_PROJECT_ID
GOOGLE_CLOUD_LOCATION=us-central1
GEMINI_MODEL=gemini-2.5-flash
```
Verify model availability for the selected project and location before invocation.

## Docker changes
In Dockerfile, install `requirements-phase2.txt` instead of `requirements.txt`.

Add to the API service's environment in docker-compose.yaml:
```yaml
      GOOGLE_CLOUD_PROJECT: ${GOOGLE_CLOUD_PROJECT}
      GOOGLE_CLOUD_LOCATION: ${GOOGLE_CLOUD_LOCATION:-us-central1}
      GEMINI_MODEL: ${GEMINI_MODEL:-gemini-2.5-flash}
      GOOGLE_APPLICATION_CREDENTIALS: /home/appuser/.config/gcloud/application_default_credentials.json
```
Mount local ADC into the API service (local development only):
```yaml
    volumes:
      - ${HOME}/.config/gcloud:/home/appuser/.config/gcloud:ro
```
Check that this is the actual ADC path on your WSL host. Never bake credentials into an image or commit them. Cloud Run will use its attached service account, not a mounted credential file.

## Register router in app/main.py
Add:
```python
from app.routers.clinical import router as clinical_router
app.include_router(clinical_router)
```

## Rebuild
```bash
docker compose up --build -d
docker compose logs -f api
```

## Test
Open http://localhost:8080/docs and call POST `/api/v1/clinical/abstraction` with synthetic text:
```json
{
  "patient_reference": "PAT-SYN-001",
  "clinical_text": "Synthetic record. A 55-year-old patient has a documented history of type 2 diabetes. The record lists metformin 500 mg twice daily. No allergies are documented."
}
```

Run unit tests locally:
```bash
pip install -r requirements-dev-phase2.txt
pytest -q
```
Tests use a fake LLM and do not call Vertex AI.

Only synthetic data is permitted. Do not expose the API publicly. The output is informational and requires qualified human review. This phase does not yet persist clinical output or use Pub/Sub.
