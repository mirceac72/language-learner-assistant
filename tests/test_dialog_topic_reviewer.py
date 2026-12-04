"""Tests for the dialog topic reviewer agent. Stub and mock LLM, no API calls."""

import json

import pytest

from language_learner.core.mock_llm import MockLLMClient
from language_learner.core.review_loop import ReviewVerdict
from language_learner.dialogs.agents.dialog_topic_creator import DialogTopicOutput
from language_learner.dialogs.agents.dialog_topic_reviewer import (
    DialogTopicReviewerAgent,
)
from language_learner.dialogs.dialog_prompts import LEARNER_LEVEL, TOPIC_REVIEWER_MARKER
from language_learner.exceptions import DialogTopicError

TARGET_WORDS = ["canicule", "sécheresse", "prévenir", "chaleur"]


class StubLLM:
    """Records generate() calls and returns a canned response."""

    def __init__(self, response: str):
        self.response = response
        self.calls: list[dict] = []

    def generate(
        self,
        prompt: str,
        temperature: float = 0.7,
        max_tokens: int = 150,
        response_schema: dict | None = None,
    ) -> str:
        self.calls.append(
            {
                "prompt": prompt,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "response_schema": response_schema,
            }
        )
        return self.response


def make_candidate(
    topic: str = "Tu passes l'été chez ta grand-mère.",
) -> DialogTopicOutput:
    return DialogTopicOutput(topic=topic)


def verdict_json(
    approved: bool = True, score: int = 85, feedback: str = "Bien."
) -> str:
    return json.dumps(
        {"approved": approved, "score": score, "feedback": feedback},
        ensure_ascii=False,
    )


# LLM review


def test_review_calls_the_llm_with_the_topic_reviewer_prompt():
    stub = StubLLM(verdict_json(score=90, feedback="Très bien."))
    reviewer = DialogTopicReviewerAgent(stub)
    candidate = make_candidate("Il fait très chaud chez toi.")

    verdict = reviewer.review(list(TARGET_WORDS), candidate)

    assert verdict == ReviewVerdict(approved=True, score=90, feedback="Très bien.")
    assert len(stub.calls) == 1
    call = stub.calls[0]
    assert TOPIC_REVIEWER_MARKER in call["prompt"]
    assert "Il fait très chaud chez toi." in call["prompt"]
    assert ", ".join(TARGET_WORDS) in call["prompt"]
    assert LEARNER_LEVEL in call["prompt"]
    assert "score >= 70" in call["prompt"]
    assert call["temperature"] == 0.3
    assert call["max_tokens"] == 200
    assert call["response_schema"] == ReviewVerdict.model_json_schema()


def test_review_uses_the_configured_approval_threshold():
    stub = StubLLM(verdict_json())
    reviewer = DialogTopicReviewerAgent(stub, approval_threshold=90)

    reviewer.review(list(TARGET_WORDS), make_candidate())

    prompt = stub.calls[0]["prompt"]
    assert "score >= 90" in prompt
    assert "score >= 70" not in prompt


def test_review_with_mock_llm_client():
    reviewer = DialogTopicReviewerAgent(MockLLMClient())

    verdict = reviewer.review(list(TARGET_WORDS), make_candidate())

    assert verdict.approved is True
    assert verdict.score >= 70


def test_review_raises_dialog_topic_error_on_non_json():
    stub = StubLLM("Ce n'est pas du JSON.")
    reviewer = DialogTopicReviewerAgent(stub)

    with pytest.raises(DialogTopicError, match="non-JSON"):
        reviewer.review(list(TARGET_WORDS), make_candidate())


def test_review_raises_dialog_topic_error_on_schema_mismatch():
    stub = StubLLM('{"approved": true, "score": 101, "feedback": "Hors limites."}')
    reviewer = DialogTopicReviewerAgent(stub)

    with pytest.raises(DialogTopicError, match="schema"):
        reviewer.review(list(TARGET_WORDS), make_candidate())
