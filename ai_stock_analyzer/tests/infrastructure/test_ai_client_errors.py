"""Configuration failures from the AI provider are reported as such and are not retried."""

import httpx
import pytest
from anthropic import APIConnectionError, AuthenticationError, NotFoundError

from app.core.config import settings
from app.core.errors import AnalysisError
from app.infrastructure import ai_client

REQUEST = httpx.Request("POST", "https://api.anthropic.com/v1/messages")


def _client_raising(exc):
    class FakeMessages:
        async def create(self, **_):
            raise exc

    class FakeClient:
        messages = FakeMessages()

        def __init__(self, **_):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

    return FakeClient


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "exc, code, retryable",
    [
        (
            AuthenticationError(
                "invalid x-api-key", response=httpx.Response(401, request=REQUEST), body=None
            ),
            "AI_AUTH_FAILED",
            False,
        ),
        (
            NotFoundError("model not found", response=httpx.Response(404, request=REQUEST), body=None),
            "AI_MODEL_NOT_FOUND",
            False,
        ),
        (APIConnectionError(request=REQUEST), "AI_PROVIDER_ERROR", True),
    ],
)
async def test_anthropic_errors_are_classified(monkeypatch, exc, code, retryable):
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "sk-ant-test-key")
    monkeypatch.setattr(ai_client, "AsyncAnthropic", _client_raising(exc))
    with pytest.raises(AnalysisError) as raised:
        await ai_client.call_claude_sonnet("system", "user")
    assert raised.value.code == code
    # Job hanya mencoba ulang error dengan status >= 500.
    assert (raised.value.status >= 500) is retryable
    if code == "AI_AUTH_FAILED":
        assert "ANTHROPIC_API_KEY" in raised.value.message
