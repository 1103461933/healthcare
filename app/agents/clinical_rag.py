
from uuid import uuid4

from app.rag.embeddings import VertexEmbeddingProvider
from app.rag.vector_store import QdrantClinicalVectorStore
from app.config import settings


MAX_DOCUMENT_CHARS = 200_000
CHUNK_SIZE = 1_000
CHUNK_OVERLAP = 150


def split_into_chunks(
    text: str,
    *,
    chunk_size: int = CHUNK_SIZE,
    overlap: int = CHUNK_OVERLAP,
) -> list[str]:
    normalized = " ".join(text.split())

    if not normalized:
        raise ValueError("Document content must not be empty.")

    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("Chunk size and overlap configuration is invalid.")

    chunks = []
    start = 0

    while start < len(normalized):
        end = min(start + chunk_size, len(normalized))

        if end < len(normalized):
            boundary = normalized.rfind(
                " ",
                start + chunk_size // 2,
                end,
            )

            if boundary > start:
                end = boundary

        chunk = normalized[start:end].strip()

        if chunk:
            chunks.append(chunk)

        if end >= len(normalized):
            break

        start = max(end - overlap, start + 1)

    return chunks


class ClinicalRAGAgent:
    """Indexes clinical documents and retrieves patient-scoped passages."""

    def __init__(self, *, embedder=None, vector_store=None):
        self.embedder = embedder or VertexEmbeddingProvider()
        self.vector_store = vector_store or QdrantClinicalVectorStore()

    async def ingest_document(
        self,
        *,
        patient_reference: str,
        title: str,
        document_type: str,
        content: str,
        source: str | None = None,
        document_id: str | None = None,
        metadata: dict | None = None,
    ) -> dict:

        patient_reference = patient_reference.strip()
        title = title.strip()
        document_type = document_type.strip()

        if not patient_reference:
            raise ValueError("patient_reference must not be empty.")

        if not title:
            raise ValueError("Document title must not be empty.")

        if not document_type:
            raise ValueError("document_type must not be empty.")

        if not content or not content.strip():
            raise ValueError("Document content must not be empty.")

        if len(content) > MAX_DOCUMENT_CHARS:
            raise ValueError(
                f"Document content cannot exceed {MAX_DOCUMENT_CHARS} characters."
            )

        chunks = split_into_chunks(content)

        # Generate embeddings using Vertex AI.
        vectors = await self.embedder.embed_documents(
            title=title,
            texts=chunks,
        )

        resolved_document_id = document_id or str(uuid4())

        # Base metadata shared by all document chunks.
        document_metadata = {
            "title": title,
            "document_type": document_type,
            "source": source or "user-provided clinical document",
        }

        # Additional metadata from GCS and Document AI.
        if metadata:
            document_metadata.update(metadata)

        # Persist vectors and metadata in Qdrant.
        await self.vector_store.upsert_chunks(
            patient_reference=patient_reference,
            document_id=resolved_document_id,
            metadata=document_metadata,
            chunks=chunks,
            vectors=vectors,
        )

        return {
            "document_id": resolved_document_id,
            "patient_reference": patient_reference,
            "chunks_indexed": len(chunks),
            "collection": settings.qdrant_collection,
        }

    async def search_documents(
        self,
        *,
        patient_reference: str,
        query: str,
        top_k: int = 5,
    ) -> dict:

        if not query.strip():
            raise ValueError("query must not be empty.")

        if not 1 <= top_k <= 8:
            raise ValueError("top_k must be between 1 and 8.")

        vector = await self.embedder.embed_query(query)

        results = await self.vector_store.search(
            patient_reference=patient_reference,
            vector=vector,
            limit=top_k,
        )

        return {
            "patient_reference": patient_reference,
            "query": query,
            "result_count": len(results),
            "results": results,
        }

    async def close(self) -> None:
        await self.vector_store.close()
