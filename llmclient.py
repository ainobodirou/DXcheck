from ILLmclient import ILLM_client
from models import LLMResponse
from httpx import AsyncClient


class LLMclient(ILLM_client):

    def __init__(
        self,
        client: AsyncClient,
        model: str
    ):
        self._client = client
        self._model = model

    async def generate(
        self,
        prompt: str,
        system_prompt: str
    ) -> LLMResponse:

        payload = {
            "model": self._model,
            "messages": [
                {
                    "role": "system",
                    "content": system_prompt
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ]
        }

        response = await self._client.post(
            "chat/completions",
            json=payload
        )

        response.raise_for_status()

        data = response.json()
        choice = data["choices"][0]
        content = choice["message"]["content"]
        usage = data.get("usage") or {}

        if not isinstance(content, str) or not content.strip():
            raise ValueError(
                "LLM returned empty or malformed response."
            )

        return LLMResponse(
            content=content,
            model=data["model"],
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            finish_reason=choice.get("finish_reason")
        )