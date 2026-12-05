from dataclasses import dataclass
from io import BytesIO
from pathlib import PurePath


MAX_DOCUMENT_BYTES = 10 * 1024 * 1024
MAX_EXTRACTED_CHARS = 200_000
MAX_PDF_PAGES = 100
SUPPORTED_EXTENSIONS = {".txt", ".pdf", ".docx"}


class DocumentExtractionError(ValueError):
    """Raised when an uploaded document cannot be safely text-extracted."""


@dataclass(frozen=True)
class ExtractedDocument:
    text: str
    file_type: str
    page_count: int | None
    extraction_method: str


def extract_document(*, filename: str, content: bytes) -> ExtractedDocument:
    """Extract text from a bounded TXT, PDF, or DOCX upload.

    OCR is deliberately not attempted here. Scanned PDFs are reported clearly
    so the next OCR phase can process them without silently indexing empty text.
    """
    if not filename or not filename.strip():
        raise DocumentExtractionError("A filename is required.")
    if not content:
        raise DocumentExtractionError("The uploaded document is empty.")
    if len(content) > MAX_DOCUMENT_BYTES:
        raise DocumentExtractionError("The uploaded document exceeds the 10 MB limit.")

    extension = PurePath(filename).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise DocumentExtractionError(
            "Unsupported file type. Allowed formats: PDF, DOCX, and TXT."
        )

    if extension == ".txt":
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise DocumentExtractionError(
                "TXT files must use UTF-8 encoding."
            ) from exc
        result = ExtractedDocument(
            text=text,
            file_type="txt",
            page_count=None,
            extraction_method="utf-8-text",
        )

    elif extension == ".pdf":
        try:
            from pypdf import PdfReader

            reader = PdfReader(BytesIO(content), strict=True)
            if reader.is_encrypted:
                raise DocumentExtractionError("Encrypted PDFs are not supported.")
            if len(reader.pages) > MAX_PDF_PAGES:
                raise DocumentExtractionError("PDFs cannot exceed 100 pages.")
            page_text = [page.extract_text() or "" for page in reader.pages]
            text = "\n\n".join(
                f"[Page {index + 1}]\n{value.strip()}"
                for index, value in enumerate(page_text)
                if value and value.strip()
            )
        except DocumentExtractionError:
            raise
        except Exception as exc:
            raise DocumentExtractionError("The PDF could not be parsed.") from exc

        if not text.strip():
            raise DocumentExtractionError(
                "This PDF contains no selectable text. It may be scanned; OCR is not enabled yet."
            )
        result = ExtractedDocument(
            text=text,
            file_type="pdf",
            page_count=len(reader.pages),
            extraction_method="pypdf-text-extraction",
        )

    else:  # .docx
        try:
            from docx import Document

            document = Document(BytesIO(content))
            sections: list[str] = []
            sections.extend(
                paragraph.text.strip()
                for paragraph in document.paragraphs
                if paragraph.text and paragraph.text.strip()
            )
            for table in document.tables:
                for row in table.rows:
                    cells = [cell.text.strip() for cell in row.cells]
                    if any(cells):
                        sections.append(" | ".join(cells))
            text = "\n".join(sections)
        except Exception as exc:
            raise DocumentExtractionError("The DOCX file could not be parsed.") from exc

        result = ExtractedDocument(
            text=text,
            file_type="docx",
            page_count=None,
            extraction_method="python-docx-text-extraction",
        )

    normalized = result.text.strip()
    if len(normalized) < 20:
        raise DocumentExtractionError(
            "The document contains too little extractable text (minimum 20 characters)."
        )
    if len(normalized) > MAX_EXTRACTED_CHARS:
        raise DocumentExtractionError(
            "Extracted text exceeds the 200,000-character processing limit."
        )

    return ExtractedDocument(
        text=normalized,
        file_type=result.file_type,
        page_count=result.page_count,
        extraction_method=result.extraction_method,
    )
