import pytest
from app.agents.clinical_abstraction import ClinicalAbstractionAgent
from app.schemas.clinical import ClinicalAbstraction

class FakeLLM:
    async def generate_structured(self, *, system_instruction, prompt, response_model):
        return response_model(
            clinical_summary="Synthetic summary.",
            missing_information=["No allergies documented"],
            requires_human_review=False,
        ), {"model": "fake", "total_tokens": 12}

@pytest.mark.asyncio
async def test_agent_forces_review_and_sets_patient_reference():
    result, usage = await ClinicalAbstractionAgent(FakeLLM()).execute(
        patient_reference="PAT-SYN-001",
        clinical_text="Synthetic record: patient has a documented history of diabetes.",
    )
    assert isinstance(result, ClinicalAbstraction)
    assert result.patient_reference == "PAT-SYN-001"
    assert result.requires_human_review is True
    assert usage["total_tokens"] == 12

@pytest.mark.asyncio
async def test_agent_rejects_empty_text():
    with pytest.raises(ValueError):
        await ClinicalAbstractionAgent(FakeLLM()).execute(
            patient_reference=None, clinical_text=" "
        )
