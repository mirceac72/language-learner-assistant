"""Unit tests for MistralLLMClient's internal retry."""

import pytest

from language_learner.core import llm_client as llm_client_module
from language_learner.core.llm_client import MistralLLMClient
from language_learner.exceptions import LLMError


def make_client(
    monkeypatch, failures: int, max_retries: int = 2
) -> tuple[MistralLLMClient, list]:
    """A client whose API call fails ``failures`` times before succeeding."""
    monkeypatch.setattr(llm_client_module.time, "sleep", lambda _seconds: None)
    client = MistralLLMClient(
        api_key="test-key", model="test-model", rate_limit=0, max_retries=max_retries
    )
    calls = []

    def fake_complete(**_kwargs):
        calls.append(1)
        if len(calls) <= failures:
            raise ConnectionError("transient network error")
        return type(
            "Response",
            (),
            {
                "choices": [
                    type(
                        "Choice",
                        (),
                        {"message": type("Msg", (), {"content": "Bonjour !"})()},
                    )()
                ]
            },
        )()

    client.client.chat.complete = fake_complete
    return client, calls


def test_generate_retries_transient_failures_then_succeeds(monkeypatch):
    client, calls = make_client(monkeypatch, failures=2, max_retries=2)

    assert client.generate("Salut") == "Bonjour !"
    assert len(calls) == 3


def test_generate_raises_llm_error_after_retries_are_exhausted(monkeypatch):
    client, calls = make_client(monkeypatch, failures=99, max_retries=2)

    with pytest.raises(LLMError, match="after 3 attempts"):
        client.generate("Salut")

    assert len(calls) == 3


def test_generate_does_not_retry_when_max_retries_is_zero(monkeypatch):
    client, calls = make_client(monkeypatch, failures=1, max_retries=0)

    with pytest.raises(LLMError):
        client.generate("Salut")

    assert len(calls) == 1
