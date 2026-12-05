from pydantic import BaseModel


class ClinicalDocumentUploadResponse(BaseModel):
    document_id: str
    patient_reference: str
    filename: str
    file_type: str
    page_count: int | None = None
    extraction_method: str
    extracted_characters: int
    chunks_indexed: int
    collection: str
