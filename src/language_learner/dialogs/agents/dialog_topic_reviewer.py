"""Dialog topic reviewer agent.

One LLM review call returning a ``ReviewVerdict``: the reviewer checks that
the candidate topic is French-only, a fictional everyday situation at
A2-B1 level, 2 to 4 sentences, and that every target word has a natural
place in a conversation on it. Implements ``Reviewer[DialogTopicOutput]``
for the generic ``ReviewLoopWorkflow``; the context is the list of target
words.
"""

import json
import logging
from typing import Any

from pydantic import ValidationError

from language_learner.core.llm_interface import LLMClient
from language_learner.core.review_loop import ReviewVerdict
from language_learner.dialogs.agents.dialog_topic_creator import DialogTopicOutput
from language_learner.dialogs.dialog_prompts import build_topic_reviewer_prompt
from language_learner.exceptions import DialogTopicError

logger = logging.getLogger(__name__)


class DialogTopicReviewerAgent:
    """Implements ``Reviewer[DialogTopicOutput]`` with a ``list[str]`` context."""

    def __init__(self, llm_client: LLMClient, approval_threshold: int = 70) -> None:
        self.llm = llm_client
        self.approval_threshold = approval_threshold

    def review(self, context: list[str], candidate: DialogTopicOutput) -> ReviewVerdict:
        """Return a verdict for ``candidate`` on the target words ``context``.

        One LLM call with structured output. Raises ``DialogTopicError`` when
        the LLM answer is not a valid ``ReviewVerdict``.
        """
        prompt = build_topic_reviewer_prompt(
            context,
            candidate,
            approval_threshold=self.approval_threshold,
        )
        response = self.llm.generate(
            prompt,
            temperature=0.3,
            max_tokens=200,
            response_schema=ReviewVerdict.model_json_schema(),
        )
        return _parse_verdict(response)


def _parse_verdict(response: str) -> ReviewVerdict:
    """Parse the LLM answer into a ``ReviewVerdict``.

    Accepts a bare JSON object or one wrapped in surrounding text (e.g. a
    markdown code fence). Raises ``DialogTopicError`` on invalid JSON or a
    schema mismatch.
    """
    try:
        data = _loads_json_object(response)
    except json.JSONDecodeError as exc:
        raise DialogTopicError(
            f"Topic reviewer returned non-JSON: {response[:200]}"
        ) from exc
    try:
        return ReviewVerdict.model_validate(data)
    except ValidationError as exc:
        raise DialogTopicError(
            f"Topic reviewer verdict does not match the schema: {exc}"
        ) from exc


def _loads_json_object(response: str) -> Any:
    """Parse a JSON object from an LLM response, tolerating code fences."""
    text = response.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        return json.loads(text[start : end + 1])
    raise json.JSONDecodeError("No JSON object in response", text, 0)
