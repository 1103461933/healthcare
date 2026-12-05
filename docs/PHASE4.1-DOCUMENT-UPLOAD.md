# Phase 4.1 — Document upload and text extraction

This patch adds bounded, in-memory text extraction for synthetic clinical documents in TXT, PDF (selectable text), and DOCX formats. It does not persist the original file. OCR, Cloud Storage persistence, malware scanning, and production authentication are later phases.

## 1. Add dependencies to `requirements-phase2.txt`

Append:

```text
python-multipart==0.0.20
pypdf==5.4.0
python-docx==1.1.2
```

## 2. Update `app/agents/clinical_rag.py`

Change:

```python
MAX_DOCUMENT_CHARS = 20_000
```

to:

```python
MAX_DOCUMENT_CHARS = 200_000
```

This matches the extractor's upper bound. Keep the existing chunk size and overlap for this first iteration.

## 3. Add the upload route to `app/routers/chat.py`

Add these imports:

```python
from uuid import uuid4
from fastapi import File, Form, UploadFile
from app.schemas.document_upload import ClinicalDocumentUploadResponse
from app.services.document_extractor import (
    DocumentExtractionError,
    MAX_DOCUMENT_BYTES,
    extract_document,
)
```

Append this route after the existing `/clinical/documents` route. It reuses the existing API-key dependency and `get_clinical_rag_agent` dependency:

```python
@router.post(
    "/clinical/documents/upload",
    response_model=ClinicalDocumentUploadResponse,
    status_code=201,
    dependencies=[Depends(verify_chat_api_key)],
)
async def upload_clinical_document(
    patient_reference: str = Form(..., min_length=1, max_length=128),
    document_type: str = Form("clinical_note", max_length=80),
    title: str | None = Form(default=None, max_length=200),
    document_id: str | None = Form(default=None, max_length=128),
    file: UploadFile = File(...),
    rag_agent=Depends(get_clinical_rag_agent),
):
    try:
        filename = file.filename or ""
        content = await file.read(MAX_DOCUMENT_BYTES + 1)
        extracted = extract_document(filename=filename, content=content)
        resolved_title = (title or filename.rsplit(".", 1)[0]).strip()
        if not resolved_title:
            raise HTTPException(status_code=422, detail="A document title is required.")

        resolved_document_id = document_id or str(uuid4())
        result = await rag_agent.ingest_document(
            patient_reference=patient_reference.strip(),
            title=resolved_title,
            document_type=document_type.strip(),
            source=filename,
            document_id=resolved_document_id,
            content=extracted.text,
        )
        return ClinicalDocumentUploadResponse(
            **result,
            filename=filename,
            file_type=extracted.file_type,
            page_count=extracted.page_count,
            extraction_method=extracted.extraction_method,
            extracted_characters=len(extracted.text),
        )
    except DocumentExtractionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception:
        logger.exception("Clinical document upload/indexing failed")
        raise HTTPException(
            status_code=503,
            detail="Clinical document upload is temporarily unavailable.",
        ) from None
    finally:
        await file.close()
        await rag_agent.close()
```

## 4. Rebuild

```powershell
docker compose --profile ai --profile healthcare up -d --build api
```

## 5. Upload a synthetic TXT file from PowerShell

Create a synthetic test file (do not use real patient information):

```powershell
@'
Synthetic progress note for PAT-SYN-005.
The patient record documents Type 2 diabetes mellitus.
Current medication listed in this synthetic note: Metformin 500 mg twice daily.
The note does not document a previous adverse reaction to Metformin.
HbA1c is recorded as 7.2 percent.
This document is synthetic and is intended only for software testing.
'@ | Set-Content -Path .\synthetic-progress-note.txt -Encoding utf8
```

Upload it. `$headers` must already contain the private `X-API-Key` header:

```powershell
$form = @{
    patient_reference = "PAT-SYN-005"
    document_type = "progress_note"
    title = "Synthetic progress note"
    document_id = "PAT-SYN-005-progress-001"
    file = Get-Item .\synthetic-progress-note.txt
}

Invoke-RestMethod `
    -Method Post `
    -Uri "http://localhost:8080/api/v1/clinical/documents/upload" `
    -Headers $headers `
    -Form $form
```

Expected response includes `file_type=txt`, `extraction_method=utf-8-text`, `extracted_characters`, and `chunks_indexed`.

## Current limitations and safety controls

- Only TXT, selectable-text PDF, and DOCX are supported in this phase.
- Scanned PDFs are rejected with an explicit message; OCR will be implemented separately.
- Upload size is limited to 10 MB, PDFs to 100 pages, extracted text to 200,000 characters.
- Files are processed in memory and are not persisted to disk or Cloud Storage.
- This is a local synthetic-data POC, not a production system for protected health information.
- Before real deployment, add durable object storage, malware scanning, tenant/patient authorization, audit events, retention/deletion workflows, rate limiting, and managed secrets.
