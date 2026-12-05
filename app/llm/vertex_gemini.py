from google import genai
from google.genai import types
from pydantic import BaseModel

from app.config import settings

class VertexGeminiProvider:
    async def generate_structured(
        self, *, system_instruction: str, prompt: str, response_model: type[BaseModel]
    ) -> tuple[BaseModel, dict[str, int | str | None]]:
        if not settings.google_cloud_project:
            raise RuntimeError("GOOGLE_CLOUD_PROJECT is not configured.")

        client = genai.Client(
            vertexai=True,
            project=settings.google_cloud_project,
            location=settings.google_cloud_location,
        )
        async with client.aio as async_client:
            response = await async_client.models.generate_content(
                model=settings.gemini_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    response_mime_type="application/json",
                    response_schema=response_model,
                    temperature=0.1,
                ),
            )

        if not response.text:
            raise RuntimeError("Gemini returned an empty or blocked response.")

        result = response_model.model_validate_json(response.text)
        usage = getattr(response, "usage_metadata", None)
        metrics = {
            "model": settings.gemini_model,
            "prompt_tokens": getattr(usage, "prompt_token_count", None),
            "response_tokens": getattr(usage, "candidates_token_count", None),
            "total_tokens": getattr(usage, "total_token_count", None),
        }
        return result, metrics


    async def generate_with_tools(
        self,
        *,
        system_instruction: str,
        prompt: str,
        tool_handlers: dict,
    ) -> dict:
        """Run a bounded, backend-dispatched Gemini function-calling loop."""
        if not settings.google_cloud_project:
            raise RuntimeError("GOOGLE_CLOUD_PROJECT is not configured.")

        declarations = [
            types.FunctionDeclaration(
                name="get_fhir_clinical_records",
                description=(
                    "Retrieve the FHIR clinical records for the patient "
                    "already scoped by the application. Takes no arguments."
                ),
                parameters_json_schema={
                    "type": "object",
                    "properties": {},
                },
            ),
            types.FunctionDeclaration(
                name="get_saved_abstractions",
                description=(
                    "Retrieve the five most recent saved clinical abstractions "
                    "for the patient already scoped by the application. "
                    "Takes no arguments."
                ),
                parameters_json_schema={
                    "type": "object",
                    "properties": {},
                },
            ),
            types.FunctionDeclaration(
                name="search_clinical_documents",
                description=(
                    "Search narrative clinical notes and synthetic reports using semantic similarity. "
                    "Use this for questions about document contents, notes, discharge summaries, "
                    "or narrative evidence. The backend automatically restricts results to the "
                    "patient already scoped by the application."
                ),
                parameters_json_schema={
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "A concise semantic search query derived from the user's question.",
                        },
                        "top_k": {
                            "type": "integer",
                            "description": "Number of relevant document passages to return, from 1 to 8.",
                        },
                    },
                    "required": ["query"],
                },
            ),
        ]
        tool = types.Tool(function_declarations=declarations)
        contents = [
            types.Content(
                role="user",
                parts=[types.Part.from_text(text=prompt)],
            )
        ]
        tools_used: list[str] = []
        prompt_tokens = 0
        response_tokens = 0

        client = genai.Client(
            vertexai=True,
            project=settings.google_cloud_project,
            location=settings.google_cloud_location,
        )

        async with client.aio as async_client:
            for _ in range(4):
                response = await async_client.models.generate_content(
                    model=settings.gemini_model,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        tools=[tool],
                        temperature=0.1,
                        max_output_tokens=2048,
                    ),
                )

                usage = getattr(response, "usage_metadata", None)
                prompt_tokens += getattr(usage, "prompt_token_count", 0) or 0
                response_tokens += getattr(usage, "candidates_token_count", 0) or 0

                function_calls = response.function_calls or []
                if not function_calls:
                    if not response.text:
                        raise RuntimeError(
                            "Gemini returned an empty or blocked response."
                        )
                    return {
                        "answer": response.text,
                        "tools_used": list(dict.fromkeys(tools_used)),
                        "usage": {
                            "model": settings.gemini_model,
                            "prompt_tokens": prompt_tokens,
                            "response_tokens": response_tokens,
                            "total_tokens": prompt_tokens + response_tokens,
                        },
                    }

                candidate = (
                    response.candidates[0]
                    if response.candidates
                    else None
                )
                if candidate is None or candidate.content is None:
                    raise RuntimeError(
                        "Gemini returned a function call without model content."
                    )
                contents.append(candidate.content)

                function_response_parts = []
                for function_call in function_calls:
                    name = function_call.name
                    if name not in tool_handlers:
                        function_result = {
                            "error": "The requested tool is not available."
                        }
                    else:
                        tools_used.append(name)
                        try:
                            arguments = dict(function_call.args or {})
                            function_result = await tool_handlers[name](**arguments)
                        except Exception:
                            # Avoid returning backend details or sensitive data to the model.
                            function_result = {
                                "error": "The requested data source is temporarily unavailable."
                            }

                    function_response_parts.append(
                        types.Part.from_function_response(
                            name=name,
                            response={"result": function_result},
                        )
                    )

                contents.append(
                    types.Content(
                        role="tool",
                        parts=function_response_parts,
                    )
                )

        raise RuntimeError(
            "Gemini exceeded the maximum number of tool-calling rounds."
        )
