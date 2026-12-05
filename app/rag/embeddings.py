
from app.config import settings


class VertexEmbeddingProvider:
    """Generate retrieval embeddings through Vertex AI using ADC."""

    async def embed_documents(self, *, title: str, texts: list[str]) -> list[list[float]]:
        if not settings.google_cloud_project:
            raise RuntimeError("GOOGLE_CLOUD_PROJECT is not configured.")

        if not texts:
            return []

        from google import genai
        from google.genai import types

        client = genai.Client(
            vertexai=True,
            project=settings.google_cloud_project,
            location=settings.embedding_location,
        )

        async with client.aio as async_client:
            response = await async_client.models.embed_content(
                model=settings.embedding_model,
                contents=texts,
                config=types.EmbedContentConfig(
                    task_type="RETRIEVAL_DOCUMENT",
                    title=title,
                    output_dimensionality=settings.embedding_dimensions,
                ),
            )

        embeddings = getattr(response, "embeddings", None) or []
        vectors = [item.values for item in embeddings if item.values]

        if len(vectors) != len(texts):
            raise RuntimeError(
                "Vertex AI returned an unexpected number of document embeddings."
            )

        return vectors

    async def embed_query(self, query: str) -> list[float]:
        if not settings.google_cloud_project:
            raise RuntimeError("GOOGLE_CLOUD_PROJECT is not configured.")

        from google import genai
        from google.genai import types

        client = genai.Client(
            vertexai=True,
            project=settings.google_cloud_project,
            location=settings.embedding_location,
        )

        async with client.aio as async_client:
            response = await async_client.models.embed_content(
                model=settings.embedding_model,
                contents=query,
                config=types.EmbedContentConfig(
                    task_type="RETRIEVAL_QUERY",
                    output_dimensionality=settings.embedding_dimensions,
                ),
            )

        embeddings = getattr(response, "embeddings", None) or []

        if not embeddings or not embeddings[0].values:
            raise RuntimeError("Vertex AI returned an empty query embedding.")

        return embeddings[0].values
