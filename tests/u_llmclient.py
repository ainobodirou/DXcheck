import json
import httpx
import pytest
from llmclient import LLMclient
from models import LLMResponse


BASE_URL = "https://litellm.test/v1/"
API_KEY = "test-api-key"
MODEL = "dependency-review"
PROMPT = "Review dependency changes"
SYSTEM_PROMPT = "You are a dependency reviewer."

## HELPERS 
def make_response():
    return {
        "id": "chatcmpl-test",
        "model": MODEL,
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": "Dependency review completed."
                },
                "finish_reason": "stop"
            }
        ],
        "usage": {
            "prompt_tokens": 150,
            "completion_tokens": 80,
            "total_tokens": 230
        }
    }


def make_http_client(handler):
    return httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        base_url=BASE_URL,
        headers={
            "Authorization": f"Bearer {API_KEY}"
        },
        timeout=60.0
    )


async def generate_from_response(response_body):
    def handler(request):
        return httpx.Response(200, json=response_body)

    async with make_http_client(handler) as http_client:
        client = LLMclient(http_client, MODEL)

        return await client.generate(
            PROMPT,
            SYSTEM_PROMPT
        )

## SUCCESFUL RESPONSE AND DESERIALIZATION 
@pytest.mark.asyncio
async def test_successful_response_deserialization():
    result = await generate_from_response(make_response())

    assert isinstance(result, LLMResponse)
    assert result.content == "Dependency review completed."
    assert result.model == MODEL
    assert result.input_tokens == 150
    assert result.output_tokens == 80
    assert result.finish_reason == "stop"


@pytest.mark.asyncio
async def test_missing_usage():
    body = make_response()
    del body["usage"]

    result = await generate_from_response(body)

    assert result.input_tokens is None
    assert result.output_tokens is None


@pytest.mark.asyncio
async def test_null_usage():
    body = make_response()
    body["usage"] = None

    result = await generate_from_response(body)

    assert result.input_tokens is None
    assert result.output_tokens is None


@pytest.mark.asyncio
async def test_partial_usage():
    body = make_response()
    body["usage"] = {"prompt_tokens": 150}

    result = await generate_from_response(body)

    assert result.input_tokens == 150
    assert result.output_tokens is None


@pytest.mark.asyncio
async def test_zero_token_usage():
    body = make_response()
    body["usage"] = {
        "prompt_tokens": 0,
        "completion_tokens": 0
    }

    result = await generate_from_response(body)

    assert result.input_tokens == 0
    assert result.output_tokens == 0


@pytest.mark.asyncio
async def test_missing_finish_reason():
    body = make_response()
    del body["choices"][0]["finish_reason"]

    result = await generate_from_response(body)

    assert result.finish_reason is None

## MALFORMED AND INCORRECT RESPONSES
@pytest.mark.asyncio
async def test_invalid_json_response():
    def handler(request):
        return httpx.Response(
            200,
            text="This is not valid JSON"
        )

    async with make_http_client(handler) as http_client:
        client = LLMclient(http_client, MODEL)

        with pytest.raises(json.JSONDecodeError):
            await client.generate(PROMPT, SYSTEM_PROMPT)


@pytest.mark.asyncio
async def test_empty_choices():
    body = make_response()
    body["choices"] = []

    with pytest.raises(IndexError):
        await generate_from_response(body)


@pytest.mark.asyncio
async def test_missing_choices():
    body = make_response()
    del body["choices"]

    with pytest.raises(KeyError):
        await generate_from_response(body)


@pytest.mark.asyncio
async def test_missing_message():
    body = make_response()
    del body["choices"][0]["message"]

    with pytest.raises(KeyError):
        await generate_from_response(body)


@pytest.mark.asyncio
async def test_missing_content():
    body = make_response()
    del body["choices"][0]["message"]["content"]

    with pytest.raises(KeyError):
        await generate_from_response(body)


@pytest.mark.asyncio
async def test_missing_model():
    body = make_response()
    del body["model"]

    with pytest.raises(KeyError):
        await generate_from_response(body)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "invalid_content",
    [None, "", "   ", "\n\t", 123, [], {}]
)
async def test_invalid_content(invalid_content):
    body = make_response()

    body["choices"][0]["message"]["content"] = invalid_content

    with pytest.raises(
        ValueError,
        match="LLM returned empty or malformed response"
    ):
        await generate_from_response(body)

## SHUTDOWN AND CONNECTION FAILURES
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status_code",
    [301, 400, 401, 403, 404, 429, 500, 502, 503]
)
async def test_http_error_response(status_code):

    def handler(request):
        return httpx.Response(
            status_code,
            json={"error": "Simulated gateway error"}
        )

    async with make_http_client(handler) as http_client:
        client = LLMclient(http_client, MODEL)

        with pytest.raises(httpx.HTTPStatusError) as exc:
            await client.generate(PROMPT, SYSTEM_PROMPT)

        assert exc.value.response.status_code == status_code

@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error_type",
    [
        httpx.ConnectError,
        httpx.ReadError,
        httpx.WriteError,
        httpx.RemoteProtocolError
    ]
)
async def test_communication_failure(error_type):

    def handler(request):
        raise error_type(
            "Simulated communication failure",
            request=request
        )

    async with make_http_client(handler) as http_client:
        client = LLMclient(http_client, MODEL)

        with pytest.raises(error_type):
            await client.generate(PROMPT, SYSTEM_PROMPT)


@pytest.mark.asyncio
async def test_closed_http_client():

    def handler(request):
        pytest.fail("Closed client should not send requests")

    http_client = make_http_client(handler)
    client = LLMclient(http_client, MODEL)

    await http_client.aclose()

    with pytest.raises(RuntimeError):
        await client.generate(PROMPT, SYSTEM_PROMPT)


@pytest.mark.asyncio
async def test_http_client_remains_open_after_generation():

    def handler(request):
        return httpx.Response(200, json=make_response())

    async with make_http_client(handler) as http_client:
        client = LLMclient(http_client, MODEL)

        await client.generate(PROMPT, SYSTEM_PROMPT)

        assert not http_client.is_closed

        await client.generate(PROMPT, SYSTEM_PROMPT)

    assert http_client.is_closed

## TIMEOUT BEHAVIOUR
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "timeout_type",
    [
        httpx.ConnectTimeout,
        httpx.ReadTimeout,
        httpx.WriteTimeout,
        httpx.PoolTimeout
    ]
)
async def test_timeout_behaviour(timeout_type):

    def handler(request):
        raise timeout_type(
            "Simulated timeout",
            request=request
        )

    async with make_http_client(handler) as http_client:
        client = LLMclient(http_client, MODEL)

        with pytest.raises(timeout_type):
            await client.generate(PROMPT, SYSTEM_PROMPT)