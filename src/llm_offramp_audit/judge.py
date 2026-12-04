"""Optional LLM-as-judge. Advisory only: it cannot flip move / keep.

Rubric (also printed in the report):

Return JSON only: {"score": <integer 1 to 5>, "because": "<one sentence>"}

1. The reply misses the user request or the required format.
2. Major errors, or a required part is missing.
3. Partial. A person would need to edit it before use.
4. Meets the request, with a minor issue.
5. Meets the request and the format.

Divide the integer by 5 when you report a 0 to 1 advisory score.
The judge is another model. It prefers its own style. It is not ground truth.
The routing suggestion uses the deterministic checks, not this score.
"""

from __future__ import annotations

import json
from typing import Any

from llm_offramp_audit.textutil import parse_json_value

RUBRIC = """\
You compare a candidate reply to a logged reply for the same user request.
Score the candidate on how well it completes the user request, not on how closely it copies the logged wording.
The logged reply can itself be wrong. Do not treat it as ground truth.
Return JSON only, with no markdown fence: {"score": <integer 1 to 5>, "because": "<one sentence>"}
1 means the reply misses the request or the required format.
2 means major errors or a missing required part.
3 means partial, usable only after edits.
4 means it meets the request with a minor issue.
5 means it meets the request and the format.
"""


def judge_messages(user_prompt: str, original: str, candidate: str) -> list[dict[str, str]]:
    clipped_user = user_prompt[:4000]
    clipped_original = original[:4000]
    clipped_candidate = candidate[:4000]
    content = (
        f"{RUBRIC}\n"
        f"User request:\n{clipped_user}\n\n"
        f"Logged reply:\n{clipped_original}\n\n"
        f"Candidate reply:\n{clipped_candidate}\n"
    )
    return [
        {"role": "system", "content": "You are a careful grader. Return JSON only."},
        {"role": "user", "content": content},
    ]


def parse_judge_score(text: str) -> float | None:
    """Map a 1-5 rubric score to 0-1. None if the reply is not the documented JSON."""

    value: Any = parse_json_value(text)
    if not isinstance(value, dict):
        return None
    raw = value.get("score")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    number = float(raw)
    if number < 1 or number > 5:
        return None
    return number / 5.0


def judge_prompt_token_estimate() -> int:
    """Worst-case prompt size used only for the pre-call spend estimate."""

    sample = judge_messages("x" * 4000, "y" * 4000, "z" * 4000)
    blob = json.dumps(sample)
    return max(1, (len(blob) + 3) // 4)
