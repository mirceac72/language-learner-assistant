"""Tests for the dialog player and the application dialog wiring.

Stub and mock LLM clients only; no API calls.
"""

import json

import pytest

from language_learner.core.application import LanguageLearnerApplication
from language_learner.core.mock_llm import MockLLMClient
from language_learner.core.review_loop import ReviewLoopWorkflow
from language_learner.dialogs.agents.dialog_turn_creator import DialogTurnCreatorAgent
from language_learner.dialogs.agents.dialog_turn_reviewer import DialogTurnReviewerAgent
from language_learner.dialogs.dialog_player import DialogPlayer
from language_learner.dialogs.dialog_prompts import (
    TOPIC_CREATOR_MARKER,
    TOPIC_REVIEWER_MARKER,
    TURN_CREATOR_MARKER,
    TURN_REVIEWER_MARKER,
)
from language_learner.dialogs.dialog_session_factory import DialogSessionFactory
from language_learner.exceptions import LLMError
from language_learner.models.dialog import DialogRole, DialogSession, DialogStatus

TARGET_WORDS = ["canicule", "sécheresse", "prévenir", "chaleur"]
VOCAB = ["canicule", "sécheresse", "prévenir", "chaleur", "orage", "inondation"]

APPROVED = '{"approved": true, "score": 85, "feedback": "Bien."}'
REJECTED = '{"approved": false, "score": 10, "feedback": "Non."}'


class StubLLM:
    """Dispatches on the dialog prompt markers; can fail on demand."""

    def __init__(self, turn: str | None = None, verdict: str = APPROVED, fail=False):
        self.turn = turn or turn_json()
        self.verdict = verdict
        self.fail = fail
        self.calls = 0

    def generate(
        self,
        prompt: str,
        temperature: float = 0.7,
        max_tokens: int = 150,
        response_schema: dict | None = None,
    ) -> str:
        self.calls += 1
        if self.fail:
            raise LLMError("LLM is down")
        if TURN_CREATOR_MARKER in prompt:
            return self.turn
        if TURN_REVIEWER_MARKER in prompt or TOPIC_REVIEWER_MARKER in prompt:
            return self.verdict
        if TOPIC_CREATOR_MARKER in prompt:
            return '{"topic": "Un sujet fictif."}'
        raise AssertionError(f"Unexpected prompt: {prompt[:80]}")


def turn_json(
    reply: str = "Bien ! Et chez toi ?",
    corrections: list[dict] | None = None,
    words_used: list[str] | None = None,
) -> str:
    return json.dumps(
        {
            "reply": reply,
            "corrections": corrections or [],
            "target_words_used": words_used or [],
        },
        ensure_ascii=False,
    )


def make_session(max_turns: int = 6, words: list[str] | None = None) -> DialogSession:
    return DialogSession(
        dialog_id="dlg-test",
        target_words=list(words or TARGET_WORDS),
        dialog_topic="Il fait très chaud en été.",
        max_learner_turns=max_turns,
    )


def make_player(
    llm, max_turns: int = 6, words: list[str] | None = None
) -> DialogPlayer:
    loop = ReviewLoopWorkflow(
        DialogTurnCreatorAgent(llm),
        DialogTurnReviewerAgent(llm),
        max_attempts=2,
    )
    return DialogPlayer(make_session(max_turns, words), loop)


def system_turns(player: DialogPlayer) -> list:
    return [t for t in player.session.turns if t.role is DialogRole.SYSTEM]


def learner_turns(player: DialogPlayer) -> list:
    return [t for t in player.session.turns if t.role is DialogRole.LEARNER]


def test_open_appends_the_approved_system_turn():
    player = make_player(StubLLM())

    turn = player.open()

    assert turn is not None
    assert turn.role is DialogRole.SYSTEM
    assert turn.review_score == 85
    assert player.session.turns == [turn]
    assert player.session.status is DialogStatus.IN_PROGRESS
    assert player.is_complete is False


# AC1: full mock dialog, ending by turn count


def test_full_dialog_runs_from_opening_to_completion_by_turn_count():
    player = make_player(StubLLM(), max_turns=2)

    assert player.open() is not None
    assert player.submit_learner_message("Il fait chaud.") is not None
    assert player.is_complete is False
    assert player.submit_learner_message("Oui, très chaud.") is not None

    assert player.is_complete is True
    assert player.session.status is DialogStatus.COMPLETED
    assert len(player.session.turns) == 5
    summary = player.summary()
    assert summary.learner_turns == 2
    assert summary.words_used == []
    assert summary.words_not_used == TARGET_WORDS
    assert summary.corrections == []


def test_dialog_ends_right_after_the_reply_that_used_the_last_word():
    stub = StubLLM(turn=turn_json(words_used=TARGET_WORDS))
    player = make_player(stub, max_turns=6)

    player.open()
    turn = player.submit_learner_message("Il y a une canicule et de la sécheresse.")

    assert turn is not None
    assert player.session.status is DialogStatus.COMPLETED
    assert learner_turns(player)[0].target_words_used == TARGET_WORDS
    summary = player.summary()
    assert summary.words_used == TARGET_WORDS
    assert summary.words_not_used == []


def test_summary_reports_used_words_and_corrections():
    stub = StubLLM(
        turn=turn_json(
            words_used=["boire"],
            corrections=[
                {
                    "original": "J'ai bu",
                    "corrected": "J'ai bu",
                    "explanation": "Bien.",
                }
            ],
        )
    )
    player = make_player(stub, words=["boire", "manger"])

    player.open()
    player.submit_learner_message("J'ai bu de l'eau.")

    summary = player.summary()
    assert summary.words_used == ["boire"]
    assert summary.words_not_used == ["manger"]
    assert len(summary.corrections) == 1
    assert summary.corrections[0].corrected == "J'ai bu"


# TC19: review exhaustion ends the dialog


def test_opening_not_approved_ends_the_dialog_with_zero_turns():
    player = make_player(StubLLM(verdict=REJECTED))

    assert player.open() is None

    assert player.session.status is DialogStatus.COMPLETED_REVIEW_ERROR
    assert player.session.turns == []
    assert player.is_complete is True


def test_reply_not_approved_keeps_the_learner_turn_without_a_system_turn():
    stub = StubLLM()
    player = make_player(stub)
    player.open()
    stub.verdict = REJECTED

    assert player.submit_learner_message("Il fait chaud.") is None

    assert player.session.status is DialogStatus.COMPLETED_REVIEW_ERROR
    assert len(system_turns(player)) == 1
    kept = learner_turns(player)[0]
    assert kept.text == "Il fait chaud."
    assert kept.target_words_used == []
    assert player.summary().words_used == []


# TC10: blank message and message after completion are refused


def test_blank_message_is_refused():
    player = make_player(StubLLM())
    player.open()

    with pytest.raises(ValueError, match="blank"):
        player.submit_learner_message("   ")


def test_message_after_completion_is_refused():
    stub = StubLLM(turn=turn_json(words_used=TARGET_WORDS))
    player = make_player(stub)
    player.open()
    player.submit_learner_message("Il fait une canicule.")
    assert player.is_complete

    with pytest.raises(ValueError, match="complete"):
        player.submit_learner_message("Encore un message.")


# TC11: LLM failure after the client's retries ends the dialog with
# COMPLETED_LLM_ERROR


def test_llm_failure_ends_the_dialog():
    stub = StubLLM()
    player = make_player(stub)
    player.open()
    stub.fail = True

    assert player.submit_learner_message("Bonjour.") is None

    assert player.session.status is DialogStatus.COMPLETED_LLM_ERROR
    assert len(system_turns(player)) == 1
    assert learner_turns(player)[0].target_words_used == []


def test_opening_llm_failure_ends_the_dialog():
    player = make_player(StubLLM(fail=True))

    assert player.open() is None

    assert player.session.status is DialogStatus.COMPLETED_LLM_ERROR
    assert player.session.turns == []


# TC12 / TC15: application wiring


def test_start_dialog_session_takes_the_first_unpractised_words():
    app = LanguageLearnerApplication(MockLLMClient())

    player = app.start_dialog_session(VOCAB, practised_words={"canicule", "sécheresse"})

    assert player.session.target_words == ["prévenir", "chaleur", "orage", "inondation"]
    assert player.session.dialog_topic
    assert app.current_dialog_player is player


def test_start_dialog_session_takes_fewer_words_when_fewer_remain():
    app = LanguageLearnerApplication(MockLLMClient())

    player = app.start_dialog_session(VOCAB, practised_words=set(VOCAB[:-2]))

    assert player.session.target_words == ["orage", "inondation"]


def test_create_dialog_topic_returns_the_approved_topic():
    factory = DialogSessionFactory(MockLLMClient())

    topic = factory.create_dialog_topic(TARGET_WORDS)

    assert "grand-mère" in topic


def test_create_dialog_topic_returns_empty_string_on_llm_error():
    factory = DialogSessionFactory(StubLLM(fail=True))

    assert factory.create_dialog_topic(TARGET_WORDS) == ""


def test_create_dialog_topic_returns_empty_string_when_never_approved():
    factory = DialogSessionFactory(StubLLM(verdict=REJECTED))

    assert factory.create_dialog_topic(TARGET_WORDS) == ""
