import pytest

from app.agents.conversational import ConversationalAgent


class FakeRetriever:
    patient_reference = "PAT-SYN-005"

    async def get_fhir_clinical_records(self):
        return {"records": []}

    async def get_saved_abstractions(self):
        return {"abstractions": []}


class FakeRAGAgent:
    def __init__(self):
        self.received = None

    async def search_documents(self, **kwargs):
        self.received = kwargs
        return {"result_count": 1, "results": [{"text": "Synthetic note passage"}]}


class FakeLLM:
    async def generate_with_tools(self, *, system_instruction, prompt, tool_handlers):
        result = await tool_handlers["search_clinical_documents"](
            query="previous adverse reaction to Metformin",
            top_k=3,
        )
        return {
            "answer": "The synthetic note was retrieved.",
            "tools_used": ["search_clinical_documents"],
            "usage": {"model": "fake", "prompt_tokens": 1, "response_tokens": 1, "total_tokens": 2},
            "tool_result": result,
        }


@pytest.mark.asyncio
async def test_conversational_agent_exposes_patient_scoped_rag_tool():
    rag_agent = FakeRAGAgent()
    agent = ConversationalAgent(
        llm=FakeLLM(),
        retriever=FakeRetriever(),
        rag_agent=rag_agent,
    )

    result = await agent.execute("Search the note for a previous adverse reaction.")

    assert result["tools_used"] == ["search_clinical_documents"]
    assert rag_agent.received == {
        "patient_reference": "PAT-SYN-005",
        "query": "previous adverse reaction to Metformin",
        "top_k": 3,
    }
