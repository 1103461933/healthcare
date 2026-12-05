from uuid import NAMESPACE_URL, uuid5

from app.config import settings


class QdrantClinicalVectorStore:
    """Patient-scoped Qdrant storage for clinical document chunks."""

    def __init__(self, client=None):
        self._client = client

    def _get_client(self):
        if self._client is None:
            from qdrant_client import AsyncQdrantClient

            self._client = AsyncQdrantClient(url=settings.qdrant_url)
        return self._client

    async def ensure_collection(self) -> None:
        from qdrant_client.models import Distance, VectorParams

        client = self._get_client()
        if await client.collection_exists(settings.qdrant_collection):
            return
        try:
            await client.create_collection(
                collection_name=settings.qdrant_collection,
                vectors_config=VectorParams(
                    size=settings.embedding_dimensions,
                    distance=Distance.COSINE,
                ),
            )
        except Exception:
            # Another API request may have created the collection concurrently.
            if not await client.collection_exists(settings.qdrant_collection):
                raise

    async def upsert_chunks(self, *, patient_reference: str, document_id: str,
                            metadata: dict, chunks: list[str], vectors: list[list[float]]) -> None:
        from qdrant_client.models import (
            FieldCondition, Filter, FilterSelector, MatchValue, PointStruct,
        )

        if len(chunks) != len(vectors):
            raise ValueError("Each clinical document chunk must have exactly one embedding.")
        await self.ensure_collection()
        # Re-indexing the same document replaces its old chunks instead of leaving stale passages.
        await self._get_client().delete(
            collection_name=settings.qdrant_collection,
            points_selector=FilterSelector(
                filter=Filter(
                    must=[
                        FieldCondition(key="patient_reference", match=MatchValue(value=patient_reference)),
                        FieldCondition(key="document_id", match=MatchValue(value=document_id)),
                    ]
                )
            ),
            wait=True,
        )
        points = []
        for index, (chunk, vector) in enumerate(zip(chunks, vectors)):
            point_id = str(uuid5(NAMESPACE_URL, f"{patient_reference}:{document_id}:{index}"))
            payload = {
                **metadata,
                "patient_reference": patient_reference,
                "document_id": document_id,
                "chunk_index": index,
                "text": chunk,
            }
            points.append(PointStruct(id=point_id, vector=vector, payload=payload))

        await self._get_client().upsert(
            collection_name=settings.qdrant_collection,
            points=points,
            wait=True,
        )

    async def search(self, *, patient_reference: str, vector: list[float], limit: int) -> list[dict]:
        from qdrant_client.models import FieldCondition, Filter, MatchValue

        await self.ensure_collection()
        hits = await self._get_client().search(
            collection_name=settings.qdrant_collection,
            query_vector=vector,
            query_filter=Filter(
                must=[
                    FieldCondition(
                        key="patient_reference",
                        match=MatchValue(value=patient_reference),
                    )
                ]
            ),
            limit=limit,
            with_payload=True,
        )
        results = []
        for hit in hits:
            payload = hit.payload or {}
            results.append({
                "document_id": payload.get("document_id"),
                "title": payload.get("title"),
                "document_type": payload.get("document_type"),
                "source": payload.get("source"),
                "chunk_index": payload.get("chunk_index"),
                "text": payload.get("text", ""),
                "score": float(hit.score),
            })
        return results

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()
            self._client = None
