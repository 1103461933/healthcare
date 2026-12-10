import hmac
import logging

from uuid import NAMESPACE_URL, uuid4, uuid5

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    UploadFile,
)
from starlette.concurrency import run_in_threadpool

from app.agents.conversational import ConversationalAgent
from app.config import settings
from app.dependencies import (
    get_clinical_rag_agent,
    get_fhir_client,
    get_llm_provider,
)
from app.schemas.chat import ChatRequest, ChatResponse
from app.schemas.documents import (
    ClinicalDocumentIngestRequest,
    ClinicalDocumentIngestResponse,
)
from app.schemas.document_upload import ClinicalDocumentUploadResponse
from app.services.clinical_retrieval import ClinicalDataRetriever
from app.orchestrator.clinical_orchestrator import ClinicalOrchestrator

from app.services.document_extractor import (
    DocumentExtractionError,
    ExtractedDocument,
    ScannedPDFError,
    MAX_DOCUMENT_BYTES,
    MAX_EXTRACTED_CHARS,
    MAX_PDF_PAGES,
    extract_document,
)

from app.services.document_ocr import (
    DocumentOCRError,
    extract_scanned_pdf,
)

from app.services.document_storage import (
    DocumentStorageError,
    store_original_document,
)


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1",
    tags=["conversational-ai"],
)


# --------------------------------------------------
# API KEY VALIDATION
# --------------------------------------------------

def verify_chat_api_key(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> None:
    """Validate the API key used by conversational and document endpoints."""

    expected = settings.chat_api_key

    if not expected:
        raise HTTPException(
            status_code=503,
            detail="CHAT_API_KEY is not configured for this local POC.",
        )

    if not x_api_key or not hmac.compare_digest(x_api_key, expected):
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing API key.",
        )


# --------------------------------------------------
# CONVERSATIONAL AI ENDPOINT
# --------------------------------------------------

@router.post(
    "/chat",
    response_model=ChatResponse,
    dependencies=[Depends(verify_chat_api_key)],
)
async def chat(
    request: ChatRequest,
    llm=Depends(get_llm_provider),
    fhir_client=Depends(get_fhir_client),
    rag_agent=Depends(get_clinical_rag_agent),
):
    """Answer patient-scoped questions using clinical tools and RAG."""

    retriever = ClinicalDataRetriever(
        fhir_client=fhir_client,
        patient_reference=request.patient_reference,
    )

    agent = ConversationalAgent(
        llm=llm,
        retriever=retriever,
        rag_agent=rag_agent,
    )

    try:
        result = await agent.execute(request.message)

        source_map = {
            "get_fhir_clinical_records": (
                "Google Cloud Healthcare API (FHIR)"
            ),
            "get_saved_abstractions": (
                "PostgreSQL (clinical_abstractions)"
            ),
            "search_clinical_documents": (
                "Qdrant (clinical document RAG)"
            ),
        }

        sources = list(
            dict.fromkeys(
                source_map[name]
                for name in result["tools_used"]
                if name in source_map
            )
        )

        return ChatResponse(
            patient_reference=request.patient_reference,
            answer=result["answer"],
            sources=sources,
            tools_used=result["tools_used"],
            usage=result["usage"],
        )

    except RuntimeError as exc:
        logger.exception("Conversational agent runtime error")

        raise HTTPException(
            status_code=503,
            detail="Conversational agent is temporarily unavailable.",
        ) from exc

    except Exception:
        logger.exception("Conversational agent failed")

        raise HTTPException(
            status_code=502,
            detail="Conversational request failed. Check application logs.",
        ) from None

    finally:
        await rag_agent.close()


# --------------------------------------------------
# CLINICAL DOCUMENT INGESTION - JSON
# --------------------------------------------------

@router.post(
    "/clinical/documents",
    response_model=ClinicalDocumentIngestResponse,
    status_code=201,
    dependencies=[Depends(verify_chat_api_key)],
)
async def ingest_clinical_document(
    request: ClinicalDocumentIngestRequest,
    rag_agent=Depends(get_clinical_rag_agent),
):
    """Index a clinical narrative document for patient-scoped RAG."""

    try:
        result = await rag_agent.ingest_document(
            patient_reference=request.patient_reference,
            title=request.title,
            document_type=request.document_type,
            source=request.source,
            document_id=request.document_id,
            content=request.content,
        )

        return ClinicalDocumentIngestResponse(**result)

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except Exception:
        logger.exception("Clinical document ingestion failed")

        raise HTTPException(
            status_code=503,
            detail="Clinical document indexing is temporarily unavailable.",
        ) from None

    finally:
        await rag_agent.close()


# --------------------------------------------------
# CLINICAL DOCUMENT UPLOAD - GCS + DOCUMENT AI + RAG
# --------------------------------------------------

@router.post(
    "/clinical/documents/upload",
    response_model=ClinicalDocumentUploadResponse,
    status_code=201,
    dependencies=[Depends(verify_chat_api_key)],
)
async def upload_clinical_document(
    patient_reference: str = Form(
        ...,
        min_length=1,
        max_length=128,
    ),
    document_type: str = Form(
        default="clinical_note",
        max_length=80,
    ),
    title: str | None = Form(
        default=None,
        max_length=200,
    ),
    document_id: str | None = Form(
        default=None,
        max_length=128,
    ),
    file: UploadFile = File(...),
    llm=Depends(get_llm_provider),
    fhir_client=Depends(get_fhir_client),
    rag_agent=Depends(get_clinical_rag_agent),
):
    """
    Upload a clinical document and process it using:

    1. TXT / DOCX / digital PDF text extraction.
    2. Document AI OCR for scanned PDFs.
    3. Google Cloud Storage for original document persistence.
    4. Vertex AI embeddings and Qdrant indexing.

    Supported formats: TXT, PDF, DOCX.
    """

    try:
        filename = file.filename or ""

        # --------------------------------------------------
        # 1. Read and validate upload size
        # --------------------------------------------------

        content = await file.read(MAX_DOCUMENT_BYTES + 1)

        if len(content) > MAX_DOCUMENT_BYTES:
            raise HTTPException(
                status_code=422,
                detail="The uploaded document exceeds the 10 MB limit.",
            )

        resolved_patient = patient_reference.strip()
        resolved_document_type = document_type.strip()

        if not resolved_patient:
            raise HTTPException(
                status_code=422,
                detail="patient_reference must not be empty.",
            )

        if not resolved_document_type:
            raise HTTPException(
                status_code=422,
                detail="document_type must not be empty.",
            )

        resolved_title = (
            title or filename.rsplit(".", 1)[0]
        ).strip()

        if not resolved_title:
            raise HTTPException(
                status_code=422,
                detail="A document title is required.",
            )

        resolved_document_id = document_id or str(uuid4())

        # --------------------------------------------------
        # 2. Extract document text
        # --------------------------------------------------

        try:
            extracted = extract_document(
                filename=filename,
                content=content,
            )

        except ScannedPDFError:
            logger.info(
                "Scanned PDF detected. Starting Document AI OCR."
            )

            # Document AI client is synchronous.
            ocr_result = await run_in_threadpool(
                extract_scanned_pdf,
                content=content,
            )

            ocr_text = ocr_result["text"].strip()
            ocr_page_count = ocr_result["page_count"]

            if ocr_page_count > MAX_PDF_PAGES:
                raise HTTPException(
                    status_code=422,
                    detail="PDFs cannot exceed 100 pages.",
                )

            if len(ocr_text) < 20:
                raise HTTPException(
                    status_code=422,
                    detail="Document AI extracted too little text.",
                )

            if len(ocr_text) > MAX_EXTRACTED_CHARS:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        "Extracted text exceeds the "
                        "200,000-character processing limit."
                    ),
                )

            extracted = ExtractedDocument(
                text=ocr_text,
                file_type="pdf",
                page_count=ocr_page_count,
                extraction_method="document-ai-ocr",
            )

            logger.info(
                "Document AI OCR completed: %s pages, %s characters.",
                ocr_page_count,
                len(ocr_text),
            )

        # --------------------------------------------------
        # 3. Store original document in Google Cloud Storage
        # --------------------------------------------------

        content_types = {
            "pdf": "application/pdf",
            "txt": "text/plain; charset=utf-8",
            "docx": (
                "application/vnd.openxmlformats-officedocument."
                "wordprocessingml.document"
            ),
        }

        content_type = content_types.get(
            extracted.file_type,
            "application/octet-stream",
        )

        storage_result = await run_in_threadpool(
            store_original_document,
            patient_reference=resolved_patient,
            document_id=resolved_document_id,
            filename=filename,
            content=content,
            content_type=content_type,
            document_type=resolved_document_type,
        )

        logger.info(
            "Original document stored in GCS: %s",
            storage_result["storage_uri"],
        )

        # --------------------------------------------------
        # 5. Execute the unified Clinical AI workflow
        # --------------------------------------------------

        # The same patient/document pair always maps to the same workflow ID.
        # GCS's generation precondition and Qdrant's deterministic point IDs
        # make retries safe for the original object and indexed chunks.
        workflow_id = uuid5(
            NAMESPACE_URL,
            f"healthcare-ai-workflow:{resolved_patient}:{resolved_document_id}",
        )

        document_metadata = {
            "storage_uri": storage_result["storage_uri"],
            "storage_object": storage_result["storage_object"],
            "sha256": storage_result["sha256"],
            "file_type": extracted.file_type,
            "extraction_method": extracted.extraction_method,
            "original_filename": filename,
        }

        orchestrator = ClinicalOrchestrator(
            llm=llm,
            fhir_client=fhir_client,
            rag_agent=rag_agent,
        )

        workflow = await orchestrator.execute(
            patient_reference=resolved_patient,
            clinical_text=extracted.text,
            document_title=resolved_title,
            document_type=resolved_document_type,
            workflow_id=workflow_id,
            document_id=resolved_document_id,
            source=filename,
            document_metadata=document_metadata,
        )

        workflow_result = workflow.result or {}
        rag_result = workflow_result.get("rag") or {}

        logger.info(
            "Unified document workflow finished. workflow_id=%s "
            "status=%s stages=%s",
            workflow.workflow_id,
            workflow.status,
            workflow.stages,
        )

        # --------------------------------------------------
        # 6. Return upload response
        # --------------------------------------------------

        return ClinicalDocumentUploadResponse(
            document_id=resolved_document_id,
            patient_reference=resolved_patient,
            filename=filename,
            file_type=extracted.file_type,
            page_count=extracted.page_count,
            extraction_method=extracted.extraction_method,
            extracted_characters=len(extracted.text),
            chunks_indexed=rag_result.get("chunks_indexed", 0),
            collection=rag_result.get(
                "collection",
                settings.qdrant_collection,
            ),
            storage_uri=storage_result["storage_uri"],
            sha256=storage_result["sha256"],
            workflow_id=workflow.workflow_id,
            workflow_status=workflow.status,
            workflow_stages=workflow.stages,
            workflow_errors=workflow.errors,
            fhir_resources_synchronized=workflow_result.get(
                "fhir_resources_synchronized"
            ),
            abstraction_id=workflow_result.get("abstraction_id"),
            fhir_sync_warnings=workflow_result.get(
                "fhir_sync_warnings", []
            ),
        )

    except DocumentExtractionError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except DocumentOCRError:
        logger.exception("Document AI OCR failed")

        raise HTTPException(
            status_code=503,
            detail="Document OCR is temporarily unavailable.",
        ) from None

    except DocumentStorageError:
        logger.exception("Google Cloud Storage upload failed")

        raise HTTPException(
            status_code=503,
            detail="Original document storage is temporarily unavailable.",
        ) from None

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except HTTPException:
        raise

    except Exception:
        logger.exception(
            "Clinical document upload/indexing failed"
        )

        raise HTTPException(
            status_code=503,
            detail="Clinical document upload is temporarily unavailable.",
        ) from None

    finally:
        await file.close()
        await rag_agent.close()
