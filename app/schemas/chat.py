from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    patient_reference: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=3, max_length=4000)


class ChatResponse(BaseModel):
    patient_reference: str
    answer: str
    sources: list[str]
    tools_used: list[str]
    usage: dict[str, int | str | None]
