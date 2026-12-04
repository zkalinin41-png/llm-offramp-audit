"""Log loaders for the simple schema, CSV, OpenAI pairs, LiteLLM, and Langfuse."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from llm_offramp_audit.errors import LoadError
from llm_offramp_audit.models import LoadResult, LogRecord, Message
from llm_offramp_audit.textutil import (
    as_messages,
    estimate_tokens,
    latency_ms,
    response_text,
    usage_tokens,
)

_LARGE_BYTES = 50 * 1024 * 1024


def load_path(path: Path, fmt: str | None = None) -> LoadResult:
    if not path.exists():
        raise LoadError(f"input not found: {path}")
    size = path.stat().st_size
    warnings: list[str] = []
    if size > _LARGE_BYTES:
        warnings.append(f"{path} is {size} bytes. The audit loads the whole file into memory.")
    text = path.read_text(encoding="utf-8")
    chosen = fmt or "auto"
    if chosen == "auto":
        chosen = "csv" if path.suffix.lower() == ".csv" else _sniff_jsonl(text)
    if chosen == "csv":
        result = _load_csv(text)
    elif chosen == "simple":
        result = _load_json_objects(text, "simple", _from_simple)
    elif chosen == "openai":
        result = _load_json_objects(text, "openai", _from_openai)
    elif chosen == "litellm":
        result = _load_json_objects(text, "litellm", _from_litellm)
    elif chosen == "langfuse":
        result = _load_json_objects(text, "langfuse", _from_langfuse)
    else:
        raise LoadError(
            f"unknown format {chosen!r}. Use auto, simple, csv, openai, litellm, or langfuse."
        )
    if not result.records:
        raise LoadError(
            f"no records with a response in {path} (skipped {result.skipped_no_response} rows)"
        )
    return LoadResult(
        records=result.records,
        source_format=result.source_format,
        skipped_no_response=result.skipped_no_response,
        warnings=tuple(warnings) + result.warnings,
    )


def _sniff_jsonl(text: str) -> str:
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise LoadError(f"input is not JSONL or CSV: {exc}") from exc
        if isinstance(payload, list):
            raise LoadError(
                "top-level JSON arrays are not supported; use JSONL, one object per line"
            )
        if not isinstance(payload, dict):
            raise LoadError("each JSONL line must be an object")
        if "request" in payload and "response" in payload:
            return "openai"
        if "input" in payload and ("output" in payload or "output" in payload.keys()):
            return "langfuse"
        if "request_id" in payload or "litellm_call_id" in payload:
            return "litellm"
        return "simple"
    raise LoadError("input file is empty")


def _load_csv(text: str) -> LoadResult:
    reader = csv.DictReader(text.splitlines())
    if reader.fieldnames is None:
        raise LoadError("CSV is missing a header row")
    fields = {name.strip().lower() for name in reader.fieldnames if name}
    if "response" not in fields or not ({"prompt", "user"} & fields) or "model" not in fields:
        raise LoadError("CSV needs columns model, response, and prompt or user")
    records: list[LogRecord] = []
    skipped = 0
    for index, row in enumerate(reader, start=2):
        if any(isinstance(value, list) for value in row.values()):
            raise LoadError(f"CSV line {index} has a different number of columns than the header")
        normalized: dict[str, str] = {}
        for key, value in row.items():
            if isinstance(value, list) or value is None:
                normalized[(key or "").strip().lower()] = ""
            else:
                normalized[(key or "").strip().lower()] = value.strip()
        response = normalized.get("response", "")
        user = normalized.get("user") or normalized.get("prompt") or ""
        if not response or not user:
            skipped += 1
            continue
        messages: list[Message] = []
        system = normalized.get("system", "")
        if system:
            messages.append(Message("system", system))
        messages.append(Message("user", user))
        model = normalized.get("model", "")
        if not model:
            raise LoadError(f"CSV line {index} is missing model")
        record_id = normalized.get("id") or f"csv-{index}"
        prompt_tokens = _optional_int(normalized.get("prompt_tokens"))
        completion_tokens = _optional_int(normalized.get("completion_tokens"))
        latency = _optional_float(normalized.get("latency_ms"))
        records.append(
            _finish(
                record_id=record_id,
                model=model,
                messages=tuple(messages),
                response=response,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                latency=latency,
                source_format="csv",
                timestamp=normalized.get("timestamp") or None,
            )
        )
    return LoadResult(tuple(records), "csv", skipped, ())


def _load_json_objects(
    text: str,
    source_format: str,
    parser: Any,
) -> LoadResult:
    records: list[LogRecord] = []
    skipped = 0
    warnings: list[str] = []
    seen = 0
    for line_number, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        seen += 1
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise LoadError(f"line {line_number} is not valid JSON: {exc}") from exc
        if not isinstance(payload, dict):
            raise LoadError(f"line {line_number} must be a JSON object")
        parsed = parser(payload, line_number)
        if parsed is None:
            skipped += 1
            continue
        records.append(parsed)
    if seen == 0:
        raise LoadError("input file is empty")
    return LoadResult(tuple(records), source_format, skipped, tuple(warnings))


def _from_simple(payload: dict[str, Any], line_number: int) -> LogRecord | None:
    messages = as_messages(payload.get("messages"))
    if messages is None and isinstance(payload.get("prompt"), str):
        messages = [("user", payload["prompt"])]
    response = payload.get("response")
    text = response if isinstance(response, str) else response_text(response)
    if text is None:
        text = response_text(payload)
    if messages is None or text is None:
        return None
    model = payload.get("model")
    if not isinstance(model, str) or not model:
        raise LoadError(f"line {line_number} is missing model")
    prompt_tokens, completion_tokens = usage_tokens(payload)
    record_id = payload.get("id")
    if not isinstance(record_id, str) or not record_id:
        record_id = f"line-{line_number}"
    timestamp = payload.get("timestamp")
    return _finish(
        record_id=record_id,
        model=model,
        messages=tuple(Message(role, content) for role, content in messages),
        response=text,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        latency=latency_ms(payload),
        source_format="simple",
        timestamp=timestamp if isinstance(timestamp, str) else None,
        synthetic=payload.get("synthetic") is True,
    )


def _from_openai(payload: dict[str, Any], line_number: int) -> LogRecord | None:
    request = payload.get("request") if isinstance(payload.get("request"), dict) else payload
    response_payload = payload.get("response") if "request" in payload else payload
    if not isinstance(request, dict):
        return None
    body = request.get("body") if isinstance(request.get("body"), dict) else request
    if not isinstance(body, dict):
        return None
    messages = as_messages(body.get("messages"))
    if not isinstance(response_payload, dict):
        text = response_text(payload.get("response"))
        response_payload = (
            payload.get("response") if isinstance(payload.get("response"), dict) else {}
        )
    else:
        inner = response_payload.get("body")
        source = inner if isinstance(inner, dict) else response_payload
        text = response_text(source)
        response_payload = source
    if not isinstance(response_payload, dict):
        response_payload = {}
    if messages is None or text is None:
        return None
    model = body.get("model") or response_payload.get("model") or payload.get("model")
    if not isinstance(model, str) or not model:
        raise LoadError(f"line {line_number} is missing model")
    prompt_tokens, completion_tokens = usage_tokens(response_payload)
    if prompt_tokens is None:
        prompt_tokens, completion_tokens = usage_tokens(payload)
    record_id = payload.get("custom_id") or payload.get("id") or f"line-{line_number}"
    if not isinstance(record_id, str):
        record_id = f"line-{line_number}"
    return _finish(
        record_id=record_id,
        model=model,
        messages=tuple(Message(role, content) for role, content in messages),
        response=text,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        latency=latency_ms(payload),
        source_format="openai",
        timestamp=None,
    )


def _from_litellm(payload: dict[str, Any], line_number: int) -> LogRecord | None:
    request = payload.get("proxy_server_request")
    messages = None
    model = payload.get("model")
    if isinstance(request, dict):
        messages = as_messages(request.get("messages"))
        if isinstance(request.get("model"), str):
            model = request.get("model")
    if messages is None:
        messages = as_messages(payload.get("messages"))
    text = response_text(payload.get("response"))
    if text is None and isinstance(payload.get("response"), str):
        text = payload["response"]
    if messages is None or text is None:
        return None
    if not isinstance(model, str) or not model:
        raise LoadError(f"line {line_number} is missing model")
    prompt_tokens, completion_tokens = usage_tokens(payload)
    if prompt_tokens is None and isinstance(payload.get("response"), dict):
        prompt_tokens, completion_tokens = usage_tokens(payload["response"])
    record_id = payload.get("request_id") or payload.get("litellm_call_id") or payload.get("id")
    if not isinstance(record_id, str) or not record_id:
        record_id = f"line-{line_number}"
    return _finish(
        record_id=record_id,
        model=model,
        messages=tuple(Message(role, content) for role, content in messages),
        response=text,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        latency=latency_ms(payload),
        source_format="litellm",
        timestamp=None,
    )


def _from_langfuse(payload: dict[str, Any], line_number: int) -> LogRecord | None:
    kind = payload.get("type")
    if isinstance(kind, str) and kind.upper() not in {"GENERATION", "SPAN"}:
        return None
    messages = as_messages(payload.get("input"))
    output = payload.get("output")
    text = output if isinstance(output, str) else response_text(output)
    if text is None and isinstance(output, dict):
        text = response_text(output)
    if messages is None or text is None:
        return None
    model = payload.get("model")
    if not isinstance(model, str) or not model:
        raise LoadError(f"line {line_number} is missing model")
    prompt_tokens, completion_tokens = usage_tokens(payload)
    record_id = payload.get("id")
    if not isinstance(record_id, str) or not record_id:
        record_id = f"line-{line_number}"
    return _finish(
        record_id=record_id,
        model=model,
        messages=tuple(Message(role, content) for role, content in messages),
        response=text,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        latency=latency_ms(payload),
        source_format="langfuse",
        timestamp=payload.get("timestamp") if isinstance(payload.get("timestamp"), str) else None,
    )


def _finish(
    *,
    record_id: str,
    model: str,
    messages: tuple[Message, ...],
    response: str,
    prompt_tokens: int | None,
    completion_tokens: int | None,
    latency: float | None,
    source_format: str,
    timestamp: str | None,
    synthetic: bool = False,
) -> LogRecord:
    estimated = prompt_tokens is None or completion_tokens is None
    if prompt_tokens is None:
        prompt_tokens = estimate_tokens("\n".join(message.content for message in messages))
    if completion_tokens is None:
        completion_tokens = estimate_tokens(response)
    return LogRecord(
        id=record_id,
        model=model,
        messages=messages,
        response=response,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        latency_ms=latency,
        source_format=source_format,
        tokens_estimated=estimated,
        timestamp=timestamp,
        synthetic=synthetic,
    )


def _optional_int(value: str | None) -> int | None:
    if value is None or value == "":
        return None
    try:
        number = int(float(value))
    except ValueError as exc:
        raise LoadError(f"expected an integer token count, got {value!r}") from exc
    if number < 0:
        raise LoadError("token counts must be >= 0")
    return number


def _optional_float(value: str | None) -> float | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except ValueError as exc:
        raise LoadError(f"expected a number, got {value!r}") from exc
    if number < 0:
        raise LoadError("latency_ms must be >= 0")
    return number
