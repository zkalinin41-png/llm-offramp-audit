"""Small text helpers shared by loaders, scoring, and the cost model."""

from __future__ import annotations

import json
import re
from typing import Any


def estimate_tokens(text: str) -> int:
    """Rough stand-in when a log has no usage field. About four characters per token.

    Flagged on the record as tokens_estimated. Do not treat it as a provider count.
    """

    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def normalize_space(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def parse_json_value(text: str) -> Any | None:
    raw = text.strip()
    if not raw:
        return None
    fence = re.search(r"```(?:json)?\s*(.*?)```", raw, flags=re.DOTALL | re.IGNORECASE)
    if fence:
        raw = fence.group(1).strip()
    else:
        obj_start = raw.find("{")
        obj_end = raw.rfind("}")
        arr_start = raw.find("[")
        arr_end = raw.rfind("]")
        if obj_start != -1 and obj_end > obj_start:
            raw = raw[obj_start : obj_end + 1]
        elif arr_start != -1 and arr_end > arr_start:
            raw = raw[arr_start : arr_end + 1]
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def message_content(value: Any) -> str:
    """Pull text out of a string or an OpenAI-style content-part list."""

    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts: list[str] = []
        for part in value:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict):
                text = part.get("text") or part.get("content")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts)
    if isinstance(value, dict):
        text = value.get("content") or value.get("text")
        if isinstance(text, str):
            return text
    return ""


def as_messages(value: Any) -> list[tuple[str, str]] | None:
    if isinstance(value, str):
        return [("user", value)]
    if isinstance(value, dict) and "messages" in value:
        return as_messages(value.get("messages"))
    if not isinstance(value, list) or not value:
        return None
    messages: list[tuple[str, str]] = []
    for item in value:
        if not isinstance(item, dict):
            return None
        role = item.get("role")
        if not isinstance(role, str):
            role = "user"
        content = message_content(item.get("content"))
        messages.append((role, content))
    return messages


def response_text(value: Any) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        if "choices" in value:
            choices = value.get("choices")
            if isinstance(choices, list) and choices:
                first = choices[0]
                if isinstance(first, dict):
                    message = first.get("message")
                    if isinstance(message, dict):
                        return message_content(message.get("content"))
                    text = first.get("text")
                    if isinstance(text, str):
                        return text
        if "content" in value:
            return message_content(value.get("content"))
        output = value.get("output")
        if isinstance(output, str):
            return output
    return None


def usage_tokens(payload: Any) -> tuple[int | None, int | None]:
    if not isinstance(payload, dict):
        return (None, None)
    usage = payload.get("usage")
    source: Any = usage if isinstance(usage, dict) else payload
    if not isinstance(source, dict):
        return (None, None)
    prompt = _first_int(
        source,
        ("prompt_tokens", "promptTokens", "input", "input_tokens", "inputTokens"),
    )
    completion = _first_int(
        source,
        (
            "completion_tokens",
            "completionTokens",
            "output",
            "output_tokens",
            "outputTokens",
        ),
    )
    return prompt, completion


def latency_ms(payload: dict[str, Any]) -> float | None:
    if "latency_ms" in payload:
        return _as_float(payload.get("latency_ms"))
    # Langfuse exports `latency` in seconds.
    if "latency" in payload:
        seconds = _as_float(payload.get("latency"))
        if seconds is None:
            return None
        return seconds * 1000.0
    return None


def _first_int(source: dict[str, Any], keys: tuple[str, ...]) -> int | None:
    for key in keys:
        if key in source:
            number = _as_int(source.get(key))
            if number is not None:
                return number
    return None


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, float) and value >= 0:
        return int(value)
    if isinstance(value, str):
        try:
            number = float(value)
        except ValueError:
            return None
        if number >= 0:
            return int(number)
    return None


def _as_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value) if value >= 0 else None
    if isinstance(value, str):
        try:
            number = float(value)
        except ValueError:
            return None
        return number if number >= 0 else None
    return None
