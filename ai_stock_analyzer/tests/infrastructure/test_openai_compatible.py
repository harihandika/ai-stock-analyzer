"""AI_PROVIDER=openai talks to any OpenAI-compatible Chat Completions endpoint."""

import json

import httpx
import pytest

from app.core.config import settings
from app.core.errors import AnalysisError
from app.infrastructure.ai_client import ai_configured, ai_identity, call_analysis_model
from tests.support import MODEL_RESPONSE


@pytest.fixture
def openai_settings(monkeypatch):
    monkeypatch.setattr(settings, "AI_PROVIDER", "openai")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-test-key")
    monkeypatch.setattr(settings, "OPENAI_BASE_URL", "https://gateway.example.com/v1/")
    monkeypatch.setattr(settings, "OPENAI_MODEL", "gpt-6.1-sol")


def transport(monkeypatch, handler):
    original = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs),
    )


def completion(content, finish_reason="stop"):
    return {
        "model": "gpt-6.1-sol-2026-11",
        "choices": [{"finish_reason": finish_reason, "message": {"content": content}}],
        "usage": {"total_tokens": 321},
    }


@pytest.mark.asyncio
async def test_openai_compatible_request_and_result(monkeypatch, openai_settings):
    def handler(request):
        assert str(request.url) == "https://gateway.example.com/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer sk-test-key"
        body = json.loads(request.content)
        assert body["model"] == "gpt-6.1-sol"
        assert body["response_format"] == {"type": "json_object"}
        assert [m["role"] for m in body["messages"]] == ["system", "user"]
        return httpx.Response(200, json=completion("```json\n" + json.dumps(MODEL_RESPONSE) + "\n```"))

    transport(monkeypatch, handler)
    assert ai_configured() and ai_identity() == ("openai", "gpt-6.1-sol")
    result = await call_analysis_model("system", "technical data")
    assert result["confidence_score"] == MODEL_RESPONSE["confidence_score"]
    assert result["tokens_used"] == 321
    assert result["_model_name"] == "gpt-6.1-sol-2026-11"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status, body, code",
    [
        (401, {}, "AI_AUTH_FAILED"),
        (404, {}, "AI_MODEL_NOT_FOUND"),
        (429, {}, "AI_RATE_LIMITED"),
        (500, {}, "AI_PROVIDER_ERROR"),
        (200, completion("{}", finish_reason="length"), "AI_INVALID_RESPONSE"),
        (200, completion("bukan JSON"), "AI_INVALID_RESPONSE"),
        (200, {"choices": []}, "AI_INVALID_RESPONSE"),
    ],
)
async def test_openai_compatible_failures_are_errors(
    monkeypatch, openai_settings, status, body, code
):
    transport(monkeypatch, lambda request: httpx.Response(status, json=body))
    with pytest.raises(AnalysisError) as raised:
        await call_analysis_model("system", "data")
    assert raised.value.code == code


@pytest.mark.asyncio
async def test_openai_compatible_refuses_plain_http_and_missing_config(monkeypatch, openai_settings):
    monkeypatch.setattr(settings, "OPENAI_BASE_URL", "http://gateway.example.com/v1")
    with pytest.raises(AnalysisError) as raised:
        await call_analysis_model("system", "data")
    assert raised.value.code == "AI_NOT_CONFIGURED"

    monkeypatch.setattr(settings, "OPENAI_BASE_URL", "https://gateway.example.com/v1")
    monkeypatch.setattr(settings, "OPENAI_MODEL", "")
    assert not ai_configured()
    with pytest.raises(AnalysisError) as raised:
        await call_analysis_model("system", "data")
    assert raised.value.code == "AI_NOT_CONFIGURED"
