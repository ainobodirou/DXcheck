import pytest
from httpx import AsyncClient, HTTPStatusError

from llmclient import LLMclient
from models import LLMResponse
from config import (
    LITELLM_BASE_URL,
    LITELLM_API_KEY,
    LITELLM_MODEL
)


@pytest.mark.asyncio
@pytest.mark.integration
async def test_live_inference():

    async with AsyncClient(
        base_url=LITELLM_BASE_URL,
        headers={
            "Authorization": f"Bearer {LITELLM_API_KEY}"
        },
        timeout=60.0,
        trust_env=False
    ) as http_client:

        client = LLMclient(
            client=http_client,
            model=LITELLM_MODEL
        )

        result = await client.generate(
            prompt="Package click was upgraded from 8.1.7 to 8.1.8.",
            system_prompt="Summarize dependency changes concisely."
        )

        assert isinstance(result, LLMResponse)
        assert result.content.strip()
        assert result.model

        print(result)

@pytest.mark.asyncio
@pytest.mark.integration
async def test_invalid_api_key():

    async with AsyncClient(
        base_url=LITELLM_BASE_URL,
        headers={
            "Authorization": "Bearer sk-invalid-test-key"
        },
        timeout=60.0,
        trust_env=False
    ) as http_client:

        client = LLMclient(
            client=http_client,
            model=LITELLM_MODEL
        )

        with pytest.raises(HTTPStatusError) as exc:
            await client.generate(
                prompt="Test authentication.",
                system_prompt="Respond concisely."
            )

        assert exc.value.response.status_code == 401

@pytest.mark.asyncio
@pytest.mark.integration
async def test_unauthorized_model():

    async with AsyncClient(
        base_url=LITELLM_BASE_URL,
        headers={
            "Authorization": f"Bearer {LITELLM_API_KEY}"
        },
        timeout=60.0,
        trust_env=False
    ) as http_client:

        client = LLMclient(
            client=http_client,
            model="unauthorized-test-model"
        )

        with pytest.raises(HTTPStatusError) as exc:
            await client.generate(
                prompt="Test model authorization.",
                system_prompt="Respond concisely."
            )

        assert exc.value.response.status_code == 403