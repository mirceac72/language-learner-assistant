"""Tests for the dialog topic creator agent. Stub and mock LLM, no API calls."""

import json

import pytest

from language_learner.core.mock_llm import MockLLMClient
from language_learner.dialogs.agents.dialog_topic_creator import (
    DialogTopicCreatorAgent,
    DialogTopicOutput,
)
from language_learner.dialogs.dialog_prompts import LEARNER_LEVEL, TOPIC_CREATOR_MARKER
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


def topic_json(topic: str = "Tu passes l'été chez ta grand-mère à la campagne.") -> str:
    return json.dumps({"topic": topic}, ensure_ascii=False)


# JSON parsing and the LLM call


def test_create_parses_valid_json_and_uses_structured_output():
    stub = StubLLM(topic_json("Il fait très chaud cet été."))

    output = DialogTopicCreatorAgent(stub).create(list(TARGET_WORDS), None, None)

    assert output.topic == "Il fait très chaud cet été."
    assert len(stub.calls) == 1
    call = stub.calls[0]
    assert TOPIC_CREATOR_MARKER in call["prompt"]
    assert ", ".join(TARGET_WORDS) in call["prompt"]
    assert LEARNER_LEVEL in call["prompt"]
    assert call["temperature"] == 0.7
    assert call["max_tokens"] == 250
    assert call["response_schema"] == DialogTopicOutput.model_json_schema()


def test_create_parses_json_wrapped_in_a_code_fence():
    stub = StubLLM(f"```json\n{topic_json('Salut !')}\n```")

    output = DialogTopicCreatorAgent(stub).create(list(TARGET_WORDS), None, None)

    assert output.topic == "Salut !"


def test_create_with_mock_llm_client():
    output = DialogTopicCreatorAgent(MockLLMClient()).create(
        list(TARGET_WORDS), None, None
    )

    assert output.topic


def test_create_raises_dialog_topic_error_on_non_json():
    stub = StubLLM("Ce n'est pas du JSON.")

    with pytest.raises(DialogTopicError, match="non-JSON"):
        DialogTopicCreatorAgent(stub).create(list(TARGET_WORDS), None, None)


def test_create_raises_dialog_topic_error_on_schema_mismatch():
    stub = StubLLM('{"sujet": "Pas le bon champ."}')

    with pytest.raises(DialogTopicError, match="schema"):
        DialogTopicCreatorAgent(stub).create(list(TARGET_WORDS), None, None)


def test_create_raises_dialog_topic_error_on_extra_field():
    stub = StubLLM(topic_json()[:-1] + ', "extra": 1}')

    with pytest.raises(DialogTopicError, match="schema"):
        DialogTopicCreatorAgent(stub).create(list(TARGET_WORDS), None, None)


# Retry attempts: the previous candidate and the feedback reach the prompt


def test_create_passes_previous_topic_and_feedback_to_the_prompt():
    stub = StubLLM(topic_json("Nouveau sujet."))
    previous = DialogTopicOutput(topic="Ancien sujet trop long.")

    output = DialogTopicCreatorAgent(stub).create(
        list(TARGET_WORDS), previous, "Trop long."
    )

    assert output.topic == "Nouveau sujet."
    prompt = stub.calls[0]["prompt"]
    assert "Un relecteur a rejeté ta réponse précédente." in prompt
    assert "Réponse précédente : Ancien sujet trop long." in prompt
    assert "Commentaire du relecteur : Trop long." in prompt


def test_create_has_no_feedback_block_on_the_first_attempt():
    stub = StubLLM(topic_json())

    DialogTopicCreatorAgent(stub).create(list(TARGET_WORDS), None, None)

    assert "Un relecteur" not in stub.calls[0]["prompt"]
