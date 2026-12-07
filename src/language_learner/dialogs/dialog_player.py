import logging
from datetime import datetime

from language_learner.core.review_loop import ReviewLoopWorkflow
from language_learner.dialogs.agents.dialog_turn_creator import (
    DialogTurnContext,
    DialogTurnOutput,
)
from language_learner.exceptions import LLMError
from language_learner.models.dialog import (
    Correction,
    DialogRole,
    DialogSession,
    DialogStatus,
    DialogSummary,
    DialogTurn,
)

logger = logging.getLogger(__name__)


class DialogPlayer:
    """Owns a ``DialogSession`` and produces the system turns for it."""

    def __init__(
        self,
        session: DialogSession,
        turn_loop: ReviewLoopWorkflow[DialogTurnOutput],
    ) -> None:
        self.session = session
        self.turn_loop = turn_loop

    def open(self) -> DialogTurn | None:
        """Run the opening system turn. Returns None (dialog complete) when the
        reviewer does not approve or the LLM call still fails after the
        client's retries."""
        context = DialogTurnContext(session=self.session, learner_message=None)
        try:
            result = self.turn_loop.run(context)
        except LLMError:
            logger.warning("Opening turn LLM call failed after client retries")
            self._end(DialogStatus.COMPLETED_LLM_ERROR)
            return None
        if not result.approved or result.candidate is None or result.verdict is None:
            self._end(DialogStatus.COMPLETED_REVIEW_ERROR)
            return None
        turn = self._system_turn(result.candidate, result.verdict.score)
        self.session.turns.append(turn)
        return turn

    def submit_learner_message(self, text: str) -> DialogTurn | None:
        """Record the learner message, run the turn loop, return the system turn.

        Returns None (dialog complete) when the reply is not approved or the
        LLM call still fails after the client's retries; after an approved
        reply the dialog also ends when all words were used or the turn limit
        is reached. Raises ValueError if the dialog is complete or text blank.
        """
        if self.is_complete:
            raise ValueError("The dialog is complete.")
        if not text.strip():
            raise ValueError("The message is blank.")
        learner_turn = DialogTurn(role=DialogRole.LEARNER, text=text)
        self.session.turns.append(learner_turn)
        context = DialogTurnContext(session=self.session, learner_message=text)
        try:
            result = self.turn_loop.run(context)
        except LLMError:
            logger.warning("Turn LLM call failed after client retries")
            self._end(DialogStatus.COMPLETED_LLM_ERROR)
            return None
        if not result.approved or result.candidate is None or result.verdict is None:
            self._end(DialogStatus.COMPLETED_REVIEW_ERROR)
            return None
        learner_turn.target_words_used = list(result.candidate.target_words_used)
        turn = self._system_turn(result.candidate, result.verdict.score)
        self.session.turns.append(turn)
        if (
            not self.session.words_remaining
            or self.session.learner_turn_count >= self.session.max_learner_turns
        ):
            self._end(DialogStatus.COMPLETED)
        return turn

    @property
    def is_complete(self) -> bool:
        return self.session.status.is_terminal

    def summary(self) -> DialogSummary:
        """Words used, words not used, corrections. Valid at any time."""
        corrections = [
            correction
            for turn in self.session.turns
            if turn.role is DialogRole.SYSTEM
            for correction in turn.corrections
        ]
        return DialogSummary(
            words_used=self.session.words_used,
            words_not_used=self.session.words_remaining,
            corrections=corrections,
            learner_turns=self.session.learner_turn_count,
        )

    def _end(self, status: DialogStatus) -> None:
        self.session.status = status
        self.session.end_time = datetime.now()

    @staticmethod
    def _system_turn(candidate: DialogTurnOutput, review_score: int) -> DialogTurn:
        return DialogTurn(
            role=DialogRole.SYSTEM,
            text=candidate.reply,
            corrections=[
                Correction(
                    original=c.original,
                    corrected=c.corrected,
                    explanation=c.explanation,
                )
                for c in candidate.corrections
            ],
            review_score=review_score,
        )
