"""End-to-end tests of the dialog topic loop: the generic
``ReviewLoopWorkflow[DialogTopicOutput]`` running the real topic agents on
``MockLLMClient``, no API calls.

The loop itself returns ``candidate=None`` when no candidate is approved;
mapping that to the empty topic ``""`` is ``create_dialog_topic``'s job in
``core/application.py`` (implementation Step 4). LLM failures propagate out
of the loop for the same reason.
"""

import json

import pytest

from language_learner.core.mock_llm import MockLLMClient
from language_learner.core.review_loop import ReviewLoopWorkflow
from language_learner.dialogs.agents.dialog_topic_creator import DialogTopicCreatorAgent
from language_learner.dialogs.agents.dialog_topic_reviewer import (
    DialogTopicReviewerAgent,
)
from language_learner.dialogs.dialog_prompts import TOPIC_REVIEWER_MARKER
from language_learner.exceptions import LLMError

TARGET_WORDS = ["canicule", "sécheresse", "prévenir", "chaleur"]


def make_loop(llm, max_attempts: int = 2) -> ReviewLoopWorkflow:
    return ReviewLoopWorkflow(
        creator=DialogTopicCreatorAgent(llm),
        reviewer=DialogTopicReviewerAgent(llm),
        max_attempts=max_attempts,
    )


class FailingLLM:
    """Simulates an API outage on every call."""

    def generate(
        self,
        prompt: str,
        temperature: float = 0.7,
        max_tokens: int = 150,
        response_schema: dict | None = None,
    ) -> str:
        raise LLMError("API down")


def test_topic_loop_returns_the_approved_topic():
    llm = MockLLMClient()

    result = make_loop(llm).run(list(TARGET_WORDS))

    assert result.approved is True
    assert result.attempts == 1
    assert result.candidate is not None
    assert result.candidate.topic
    assert result.verdict is not None
    assert result.verdict.approved is True
    assert result.verdict.score >= 70
    assert llm.call_count == 2  # one creator call + one reviewer call


def test_topic_loop_improves_the_topic_after_a_rejection():
    """One loop run: the first review rejects, the creator retries with the
    feedback in its prompt, and the second review approves."""

    class RejectOnceLLM:
        def __init__(self):
            self.reviews = 0
            self.creator_prompts: list[str] = []

        def generate(
            self,
            prompt: str,
            temperature: float = 0.7,
            max_tokens: int = 150,
            response_schema: dict | None = None,
        ) -> str:
            if TOPIC_REVIEWER_MARKER in prompt:
                self.reviews += 1
                if self.reviews == 1:
                    return json.dumps(
                        {
                            "approved": False,
                            "score": 40,
                            "feedback": "Situation pas fictive.",
                        },
                        ensure_ascii=False,
                    )
                return json.dumps(
                    {"approved": True, "score": 85, "feedback": "Bien."},
                    ensure_ascii=False,
                )
            self.creator_prompts.append(prompt)
            return json.dumps({"topic": "Une situation fictive et quotidienne."})

    llm = RejectOnceLLM()

    result = make_loop(llm, max_attempts=2).run(list(TARGET_WORDS))

    assert result.approved is True
    assert result.attempts == 2
    assert result.candidate is not None
    assert result.candidate.topic == "Une situation fictive et quotidienne."
    # The second creator prompt carries the reviewer feedback.
    assert "Commentaire du relecteur : Situation pas fictive." in llm.creator_prompts[1]


def test_topic_loop_ends_without_approval_when_the_reviewer_never_approves():
    reject = json.dumps(
        {"approved": False, "score": 30, "feedback": "Pas fictif."},
        ensure_ascii=False,
    )
    llm = MockLLMClient({TOPIC_REVIEWER_MARKER: reject})

    result = make_loop(llm, max_attempts=2).run(list(TARGET_WORDS))

    assert result.approved is False
    assert result.candidate is None
    assert result.verdict is None
    assert result.attempts == 2
    assert len(result.candidates) == 2
    # Every review was rejected; the creator ran again with the feedback.
    assert llm.call_count == 4  # 2 creator calls + 2 reviewer calls


def test_topic_loop_propagates_llm_failures():
    with pytest.raises(LLMError, match="API down"):
        make_loop(FailingLLM()).run(list(TARGET_WORDS))
