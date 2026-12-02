"""Gemini adapter unit tests (no network): message mapping and error classification."""

import httpx
import pytest
from google.genai import errors

from app.ai.base import LLMError, Message
from app.ai.gemini import GeminiLLM, _split


def make() -> GeminiLLM:
    return GeminiLLM("test-key", model="m", model_cheap="c")


def test_split_maps_roles():
    system, contents = _split(
        [
            Message(role="system", content="S1"),
            Message(role="user", content="u"),
            Message(role="assistant", content="a"),
            Message(role="system", content="S2"),
        ]
    )
    assert system == "S1\n\nS2"
    assert [c.role for c in contents] == ["user", "model"]


def test_missing_key_raises():
    with pytest.raises(LLMError):
        GeminiLLM("", model="m", model_cheap="c")


@pytest.mark.parametrize(
    ("code", "expect", "retry"),
    [(429, "rate_limited", True), (503, "provider_error", True), (400, "provider_error", False)],
)
def test_classify_api_errors(code, expect, retry):
    err = make()._classify(errors.APIError(code, {"error": {"message": "x"}}))
    assert (err.code, err.retryable) == (expect, retry)


def test_classify_network():
    llm = make()
    assert llm._classify(httpx.ReadTimeout("t")).code == "timeout"
    assert llm._classify(httpx.ConnectError("c")).retryable
