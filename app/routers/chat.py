import hmac
import logging

from uuid import uuid4

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    UploadFile,
)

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
from app.services.document_extractor import (
    DocumentExtractionError,
    MAX_DOCUMENT_BYTES,
    extract_document,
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
    """Index a synthetic narrative clinical document for patient-scoped RAG."""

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
# CLINICAL DOCUMENT UPLOAD - TXT / PDF / DOCX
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
    rag_agent=Depends(get_clinical_rag_agent),
):
    """
    Upload a synthetic clinical document.

    Supported formats:
    - TXT
    - PDF with selectable text
    - DOCX

    The extracted text is indexed in Qdrant through the Clinical RAG Agent.
    Original files are not persisted in this phase.
    """

    try:
        filename = file.filename or ""

        # Read at most the configured limit plus one byte.
        # This prevents loading an oversized upload completely into memory.
        content = await file.read(MAX_DOCUMENT_BYTES + 1)

        # Extract text according to the file extension.
        extracted = extract_document(
            filename=filename,
            content=content,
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

        # Index the extracted text through the existing RAG agent.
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
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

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
