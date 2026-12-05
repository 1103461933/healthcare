from typing import Protocol, TypeVar
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

class StructuredLLM(Protocol):
    async def generate_structured(
        self, *, system_instruction: str, prompt: str, response_model: type[T]
    ) -> tuple[T, dict[str, int | str | None]]:
        ...
