"""Dialog topic creator agent.

Produces one candidate dialog topic per call with structured output.
Implements ``Creator[DialogTopicOutput]`` for the generic
``ReviewLoopWorkflow``; the context is the list of target words. The topic
is a fictional everyday situation invented from the target words alone, so
no page text is ever sent to the LLM.
"""

import json
import logging
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from language_learner.core.llm_interface import LLMClient
from language_learner.dialogs.dialog_prompts import build_topic_creator_prompt
from language_learner.exceptions import DialogTopicError

logger = logging.getLogger(__name__)


class DialogTopicOutput(BaseModel):
    """Structured output of the topic creator: the candidate topic."""

    model_config = ConfigDict(extra="forbid")

    topic: str


class DialogTopicCreatorAgent:
    """Implements ``Creator[DialogTopicOutput]`` with a ``list[str]`` context.

    One LLM call with structured output per attempt. On retry attempts the
    prompt carries the rejected topic and the reviewer feedback.
    """

    def __init__(self, llm_client: LLMClient) -> None:
        self.llm = llm_client

    def create(
        self,
        context: list[str],
        previous: DialogTopicOutput | None,
        feedback: str | None,
    ) -> DialogTopicOutput:
        """Return a candidate topic for the target words ``context``.

        On the first attempt ``previous`` and ``feedback`` are None. On later
        attempts they hold the rejected candidate and the reviewer feedback,
        and the prompt asks for an improved candidate. Raises
        ``DialogTopicError`` when the LLM answer is not valid JSON for
        ``DialogTopicOutput``.
        """
        prompt = build_topic_creator_prompt(
            context,
            reviewer_feedback=feedback,
            previous_topic=previous.topic if previous is not None else None,
        )
        response = self.llm.generate(
            prompt,
            temperature=0.7,
            max_tokens=250,
            response_schema=DialogTopicOutput.model_json_schema(),
        )
        return _parse_topic_output(response)


def _parse_topic_output(response: str) -> DialogTopicOutput:
    """Parse the LLM answer into a ``DialogTopicOutput``.

    Accepts a bare JSON object or one wrapped in surrounding text (e.g. a
    markdown code fence). Raises ``DialogTopicError`` on invalid JSON or a
    schema mismatch.
    """
    try:
        data = _loads_json_object(response)
    except json.JSONDecodeError as exc:
        raise DialogTopicError(
            f"Topic creator returned non-JSON: {response[:200]}"
        ) from exc
    try:
        return DialogTopicOutput.model_validate(data)
    except ValidationError as exc:
        raise DialogTopicError(
            f"Topic creator output does not match the schema: {exc}"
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
