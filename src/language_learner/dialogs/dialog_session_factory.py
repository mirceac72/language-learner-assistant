"""Dialog session factory. Kept outside ``core/application.py`` so the
application only delegates."""

import logging
import uuid

from language_learner.config import get_settings
from language_learner.core.llm_interface import LLMClient
from language_learner.core.review_loop import (
    APPROVAL_THRESHOLD,
    ReviewLoopWorkflow,
)
from language_learner.dialogs.agents.dialog_topic_creator import DialogTopicCreatorAgent
from language_learner.dialogs.agents.dialog_topic_reviewer import (
    DialogTopicReviewerAgent,
)
from language_learner.dialogs.agents.dialog_turn_creator import DialogTurnCreatorAgent
from language_learner.dialogs.agents.dialog_turn_reviewer import DialogTurnReviewerAgent
from language_learner.dialogs.dialog_player import DialogPlayer
from language_learner.exceptions import LLMError
from language_learner.models.dialog import DialogSession

logger = logging.getLogger(__name__)


class DialogSessionFactory:
    """Creates dialog sessions: topic, turn loop and player."""

    def __init__(self, llm_client: LLMClient) -> None:
        self.llm_client = llm_client

    def create_dialog_topic(self, target_words: list[str]) -> str:
        """Run the topic loop. Returns the approved topic, or "" when the
        reviewer never approves or the LLM call still fails."""
        settings = get_settings()
        loop = ReviewLoopWorkflow(
            DialogTopicCreatorAgent(self.llm_client),
            DialogTopicReviewerAgent(
                self.llm_client, approval_threshold=APPROVAL_THRESHOLD
            ),
            max_attempts=settings.dialog_max_review_attempts,
        )
        try:
            result = loop.run(target_words)
        except LLMError:
            logger.warning("Dialog topic LLM call failed after client retries")
            return ""
        if result.approved and result.candidate is not None:
            return result.candidate.topic
        return ""

    def start_dialog_session(
        self, vocabulary_words: list[str], practised_words: set[str]
    ) -> DialogPlayer:
        """Select the first ``dialog_words_per_dialog`` unpractised words, run
        the topic loop on them and return a ready ``DialogPlayer``."""
        settings = get_settings()
        target_words = [
            word for word in vocabulary_words if word not in practised_words
        ][: settings.dialog_words_per_dialog]
        topic = self.create_dialog_topic(target_words)
        session = DialogSession(
            dialog_id=uuid.uuid4().hex,
            target_words=target_words,
            dialog_topic=topic,
            max_learner_turns=settings.dialog_max_learner_turns,
        )
        turn_loop = ReviewLoopWorkflow(
            DialogTurnCreatorAgent(self.llm_client),
            DialogTurnReviewerAgent(
                self.llm_client, approval_threshold=APPROVAL_THRESHOLD
            ),
            max_attempts=settings.dialog_max_review_attempts,
        )
        return DialogPlayer(session, turn_loop)
