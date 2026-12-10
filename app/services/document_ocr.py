
import logging

from google.api_core.client_options import ClientOptions
from google.cloud import documentai_v1 as documentai

from app.config import settings


logger = logging.getLogger(__name__)


class DocumentOCRError(RuntimeError):
    """Raised when Document AI cannot extract text from a document."""


def extract_scanned_pdf(*, content: bytes) -> dict:
    """Extract text from a scanned PDF using Google Document AI OCR."""

    if not settings.google_cloud_project:
        raise DocumentOCRError(
            "Google Cloud project is not configured."
        )

    if not settings.document_ai_processor_id:
        raise DocumentOCRError(
            "Document AI processor ID is not configured."
        )

    if not content:
        raise ValueError("The PDF document is empty.")

    location = settings.document_ai_location

    processor_name = (
        f"projects/{settings.google_cloud_project}/"
        f"locations/{location}/"
        f"processors/{settings.document_ai_processor_id}"
    )

    client = None

    try:
        client = documentai.DocumentProcessorServiceClient(
            client_options=ClientOptions(
                api_endpoint=f"{location}-documentai.googleapis.com"
            )
        )

        raw_document = documentai.RawDocument(
            content=content,
            mime_type="application/pdf",
        )

        request = documentai.ProcessRequest(
            name=processor_name,
            raw_document=raw_document,
        )

        result = client.process_document(request=request)

        extracted_text = result.document.text.strip()
        page_count = len(result.document.pages)

        if not extracted_text:
            raise DocumentOCRError(
                "Document AI did not extract readable text from the PDF."
            )

        return {
            "text": extracted_text,
            "page_count": page_count,
            "extraction_method": "document-ai-ocr",
        }

    except DocumentOCRError:
        raise

    except Exception as exc:
        logger.exception("Google Document AI OCR processing failed")

        raise DocumentOCRError(
            "Google Document AI failed to process the scanned PDF."
        ) from exc

    finally:
        # GAPIC client cleanup: close the underlying transport.
        # DocumentProcessorServiceClient does not expose client.close().
        if client is not None:
            try:
                client.transport.close()
            except Exception:
                logger.warning(
                    "Could not close Document AI transport cleanly.",
                    exc_info=True,
                )
