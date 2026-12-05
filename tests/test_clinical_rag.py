import pytest

from app.agents.clinical_rag import ClinicalRAGAgent, split_into_chunks


def test_split_into_chunks_keeps_all_content_and_overlaps():
    text = " ".join(f"sentence-{index}" for index in range(100))
    chunks = split_into_chunks(text, chunk_size=120, overlap=20)

    assert len(chunks) > 1
    assert all(len(chunk) <= 120 for chunk in chunks)
    assert "sentence-0" in chunks[0]
    assert "sentence-99" in chunks[-1]


def test_split_into_chunks_rejects_empty_text():
    with pytest.raises(ValueError, match="must not be empty"):
        split_into_chunks("   ")


class FakeEmbedder:
    async def embed_documents(self, *, title, texts):
        assert title == "Synthetic discharge summary"
        return [[float(index), 1.0, 2.0] for index, _ in enumerate(texts)]

    async def embed_query(self, query):
        assert query == "previous adverse reactions to Metformin"
        return [0.1, 0.2, 0.3]


class FakeVectorStore:
    def __init__(self):
        self.upsert_args = None
        self.search_args = None
        self.closed = False

    async def upsert_chunks(self, **kwargs):
        self.upsert_args = kwargs

    async def search(self, **kwargs):
        self.search_args = kwargs
        return [{"document_id": "doc-1", "text": "Synthetic note mentions a prior reaction.", "score": 0.82}]

    async def close(self):
        self.closed = True


@pytest.mark.asyncio
async def test_ingest_document_embeds_and_indexes_chunks():
    store = FakeVectorStore()
    agent = ClinicalRAGAgent(embedder=FakeEmbedder(), vector_store=store)

    result = await agent.ingest_document(
        patient_reference="PAT-SYN-005",
        title="Synthetic discharge summary",
        document_type="discharge_summary",
        content="Synthetic clinical note with enough text to be indexed safely.",
        document_id="doc-1",
    )

    assert result["document_id"] == "doc-1"
    assert result["patient_reference"] == "PAT-SYN-005"
    assert result["chunks_indexed"] == 1
    assert store.upsert_args["patient_reference"] == "PAT-SYN-005"
    assert store.upsert_args["document_id"] == "doc-1"


@pytest.mark.asyncio
async def test_search_is_scoped_to_patient_reference():
    store = FakeVectorStore()
    agent = ClinicalRAGAgent(embedder=FakeEmbedder(), vector_store=store)

    result = await agent.search_documents(
        patient_reference="PAT-SYN-005",
        query="previous adverse reactions to Metformin",
        top_k=3,
    )

    assert result["result_count"] == 1
    assert store.search_args["patient_reference"] == "PAT-SYN-005"
    assert store.search_args["limit"] == 3


@pytest.mark.asyncio
async def test_search_rejects_invalid_top_k():
    agent = ClinicalRAGAgent(embedder=FakeEmbedder(), vector_store=FakeVectorStore())
    with pytest.raises(ValueError, match="top_k"):
        await agent.search_documents(
            patient_reference="PAT-SYN-005",
            query="anything",
            top_k=20,
        )
