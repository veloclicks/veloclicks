"""Generate structured, evidence-based cycling feedback using the configured LLM."""

import json
import logging
import os

from .coaching_prompts import ACTIVITY_COACH_PROMPT

logger = logging.getLogger(__name__)

FEEDBACK_FIELDS = ("headline", "analysis", "takeaway")
FEEDBACK_SCHEMA = {
    "type": "object",
    "properties": {field: {"type": "string"} for field in FEEDBACK_FIELDS},
    "required": list(FEEDBACK_FIELDS),
    "additionalProperties": False,
}


def _parse_feedback(text: str) -> dict:
    """Validate the provider's structured response before it reaches the UI."""
    feedback = json.loads(text)
    if not isinstance(feedback, dict) or any(
        not isinstance(feedback.get(field), str) or not feedback[field].strip()
        for field in FEEDBACK_FIELDS
    ):
        raise ValueError("Coaching response did not contain the required fields")
    return {field: feedback[field].strip() for field in FEEDBACK_FIELDS}


def generate_coaching(llm_payload: dict) -> tuple[dict, dict]:
    """Generate one coaching report and return its token usage."""
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise ValueError("ANTHROPIC_API_KEY not set")

    from anthropic import Anthropic

    client = Anthropic(api_key=api_key)
    model = os.environ.get("LLM_MODEL", "claude-sonnet-5")
    # Sonnet 5 otherwise shares this small budget between thinking and JSON.
    model_options = {"thinking": {"type": "disabled"}} if model == "claude-sonnet-5" else {}
    response = client.messages.create(
        model=model,
        max_tokens=1200,
        system=ACTIVITY_COACH_PROMPT,
        messages=[{"role": "user", "content": json.dumps(llm_payload)}],
        output_config={"format": {"type": "json_schema", "schema": FEEDBACK_SCHEMA}},
        **model_options,
    )
    if response.stop_reason in {"max_tokens", "refusal"}:
        raise ValueError(f"Coaching generation stopped: {response.stop_reason}")
    text = "".join(block.text for block in response.content if block.type == "text")
    feedback = _parse_feedback(text)
    usage = {
        "input_tokens": response.usage.input_tokens,
        "output_tokens": response.usage.output_tokens,
        "total_tokens": response.usage.input_tokens + response.usage.output_tokens,
    }
    return feedback, usage


def coaching_result(llm_payload: dict, detail_level: str = "simple",
                    agent: str = "activity") -> dict:
    """Return the shared coaching contract; ignore legacy selection parameters."""
    try:
        feedback, usage = generate_coaching(llm_payload)
    except (ValueError, json.JSONDecodeError) as error:
        logger.warning("Coaching response invalid: %s", error)
        return {"success": False, "error": "Unable to generate coaching feedback"}
    except Exception:
        logger.exception("Coaching generation failed")
        return {"success": False, "error": "Unable to generate coaching feedback"}
    return {"success": True, "coaching": feedback, "token_usage": usage}
