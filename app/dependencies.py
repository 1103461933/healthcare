from app.llm.vertex_gemini import VertexGeminiProvider

def get_llm_provider() -> VertexGeminiProvider:
    return VertexGeminiProvider()


def get_fhir_client():
    from app.config import settings
    from app.fhir.client import HAPIFHIRClient, GoogleCloudFHIRClient

    if settings.fhir_backend == "hapi":
        return HAPIFHIRClient()
    if settings.fhir_backend == "gcp":
        if not settings.google_cloud_fhir_base_url:
            raise RuntimeError(
                "GOOGLE_CLOUD_FHIR_BASE_URL is not configured."
            )
        return GoogleCloudFHIRClient(
            base_url=settings.google_cloud_fhir_base_url
        )
    raise RuntimeError(f"Unsupported FHIR backend: {settings.fhir_backend}")


def get_clinical_rag_agent():
    from app.agents.clinical_rag import ClinicalRAGAgent

    return ClinicalRAGAgent()
