"""Log loaders for the simple schema, CSV, OpenAI pairs, batch output, LiteLLM, and Langfuse."""

from __future__ import annotations

import csv
import json
from collections.abc import Callable
from dataclasses import dataclass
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
_MAX_LINE_CHARS = 1_000_000
_FORMATS = ("auto", "simple", "csv", "openai", "openai-batch", "litellm", "langfuse")

# OpenAI Batch output is one JSON object per line: custom_id, response.status_code,
# response.body.choices. The prompt is in the matching input file
# (custom_id, method, url, body.messages).
# https://developers.openai.com/api/docs/guides/batch


@dataclass(frozen=True)
class _BatchRequest:
    model: str
    messages: tuple[tuple[str, str], ...]


def load_path(
    path: Path,
    fmt: str | None = None,
    *,
    encoding: str | None = None,
    requests_path: Path | None = None,
) -> LoadResult:
    if not path.exists():
        raise LoadError(f"input not found: {path}")
    if path.is_dir():
        raise LoadError(f"{path} is a directory, not a log file")
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise LoadError(f"cannot read {path}: {exc.strerror or exc}") from exc
    text, decode_warnings = _read_log_text(path, encoding)
    warnings = list(decode_warnings)
    if size > _LARGE_BYTES:
        warnings.append(f"{path} is {size} bytes. The audit loads the whole file into memory.")
    try:
        _reject_huge_lines(path, text)
        requests = _load_request_index(requests_path, encoding) if requests_path else None
        result = _dispatch(path, text, fmt, requests)
    except LoadError as exc:
        raise _with_path(path, exc) from exc
    if requests_path is not None and not _used_batch(result):
        raise LoadError(
            f"--requests was set ({requests_path}), but {path} has no OpenAI batch output rows"
        )
    if result.skipped_no_response:
        warnings.append(
            f"skipped {result.skipped_no_response} rows in {path} with no stored response"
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


def _dispatch(
    path: Path,
    text: str,
    fmt: str | None,
    requests: dict[str, _BatchRequest] | None,
) -> LoadResult:
    chosen = fmt or "auto"
    if chosen not in _FORMATS:
        known = ", ".join(_FORMATS)
        raise LoadError(f"unknown format {chosen!r}. Use {known}.")
    if _is_json_array(text):
        if chosen == "csv":
            raise LoadError(f"{path} is a JSON array, not CSV")
        return _load_json_array(text, path, chosen, requests)
    if chosen == "auto":
        chosen = "csv" if path.suffix.lower() == ".csv" else "jsonl"
    if chosen == "csv":
        return _load_csv(text)
    if chosen == "jsonl":
        return _load_auto_jsonl(text, path, requests)
    parser = _parser_for(chosen, path, requests)
    return _load_json_objects(text, chosen, parser)


def _parser_for(
    chosen: str,
    path: Path,
    requests: dict[str, _BatchRequest] | None,
) -> Callable[[dict[str, Any], int], LogRecord | None]:
    if chosen == "simple":
        return _from_simple
    if chosen == "openai":
        return _from_openai
    if chosen == "litellm":
        return _from_litellm
    if chosen == "langfuse":
        return _from_langfuse
    if chosen == "openai-batch":
        return lambda payload, line_number: _from_openai_batch(payload, line_number, path, requests)
    known = ", ".join(_FORMATS)
    raise LoadError(f"unknown format {chosen!r}. Use {known}.")


def _read_log_text(path: Path, encoding: str | None) -> tuple[str, tuple[str, ...]]:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise LoadError(f"cannot read {path}: {exc.strerror or exc}") from exc
    if encoding is not None:
        return _decode_exact(path, data, encoding), ()
    if data.startswith(b"\xef\xbb\xbf"):
        return _decode_exact(path, data, "utf-8-sig"), ()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = _decode_exact(path, data, "utf-16")
        return text, (f"{path} was decoded as UTF-16 because it has a byte-order mark.",)
    if _looks_like_utf16_le(data):
        try:
            text = data.decode("utf-16-le")
        except UnicodeDecodeError:
            text = ""
        else:
            return text, (
                f"{path} is not UTF-8. It was decoded as UTF-16 LE "
                "(NUL bytes in the ASCII positions, no byte-order mark).",
            )
    try:
        return data.decode("utf-8"), ()
    except UnicodeDecodeError as utf8_error:
        try:
            text = data.decode("cp1252")
        except UnicodeDecodeError:
            raise LoadError(
                f"cannot decode {path} as UTF-8 "
                f"({utf8_error.reason} at byte {utf8_error.start}). "
                "Re-save the file as UTF-8 or pass --encoding."
            ) from utf8_error
        return text, (
            f"{path} is not valid UTF-8 ({utf8_error.reason} at byte {utf8_error.start}). "
            "Read it as cp1252. Pass --encoding to choose another codec.",
        )


def _decode_exact(path: Path, data: bytes, encoding: str) -> str:
    try:
        return data.decode(encoding)
    except LookupError as exc:
        raise LoadError(f"unknown encoding {encoding!r}") from exc
    except UnicodeDecodeError as exc:
        raise LoadError(
            f"cannot decode {path} as {encoding}: {exc.reason} at byte {exc.start}"
        ) from exc


def _looks_like_utf16_le(data: bytes) -> bool:
    sample = data[:256]
    if len(sample) < 8 or len(data) % 2 or sample[0] == 0:
        return False
    odds = sample[1::2]
    return bool(odds) and odds.count(0) / len(odds) >= 0.8


def _reject_huge_lines(path: Path, text: str) -> None:
    for number, line in enumerate(text.splitlines(), start=1):
        if len(line) > _MAX_LINE_CHARS:
            raise LoadError(
                f"{path}: line {number} is {len(line)} characters, "
                f"over the {_MAX_LINE_CHARS} character limit"
            )


def _with_path(path: Path, exc: LoadError) -> LoadError:
    message = str(exc)
    if str(path) in message:
        return exc
    return LoadError(f"{path}: {message}")


def _used_batch(result: LoadResult) -> bool:
    if result.source_format == "openai-batch":
        return True
    return any(record.source_format == "openai-batch" for record in result.records)


def _is_json_array(text: str) -> bool:
    stripped = text.lstrip()
    if not stripped.startswith("["):
        return False
    try:
        payload = json.loads(stripped)
    except json.JSONDecodeError:
        return False
    return isinstance(payload, list)


def _load_json_array(
    text: str,
    path: Path,
    chosen: str,
    requests: dict[str, _BatchRequest] | None,
) -> LoadResult:
    payload = json.loads(text.lstrip())
    if not isinstance(payload, list):
        raise LoadError(f"{path} is not a JSON array")
    if not payload:
        raise LoadError("input file is empty")
    records: list[LogRecord] = []
    skipped = 0
    formats: list[str] = []
    for index, item in enumerate(payload, start=1):
        if not isinstance(item, dict):
            raise LoadError(f"{path}: item {index} must be a JSON object")
        encoded = json.dumps(item)
        if len(encoded) > _MAX_LINE_CHARS:
            raise LoadError(
                f"{path}: item {index} is {len(encoded)} characters, "
                f"over the {_MAX_LINE_CHARS} character limit"
            )
        kind = chosen if chosen not in {"auto", "jsonl"} else _detect_format(item)
        if kind == "openai-batch-request":
            raise LoadError(
                f"{path} looks like an OpenAI batch request file (no responses). "
                "Pass the batch output as --input and this file as --requests."
            )
        if kind not in formats:
            formats.append(kind)
        parser = _parser_for(kind, path, requests)
        parsed = parser(item, index)
        if parsed is None:
            skipped += 1
            continue
        records.append(parsed)
    source, extra = _source_and_mixed_warning(path, formats)
    warnings = [f"{path} was read as a JSON array of {len(payload)} objects, not JSONL."]
    warnings.extend(extra)
    return LoadResult(tuple(records), source, skipped, tuple(warnings))


def _load_auto_jsonl(
    text: str,
    path: Path,
    requests: dict[str, _BatchRequest] | None,
) -> LoadResult:
    records: list[LogRecord] = []
    skipped = 0
    formats: list[str] = []
    seen = 0
    for line_number, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        seen += 1
        payload = _parse_object(path, line_number, stripped)
        kind = _detect_format(payload)
        if kind == "openai-batch-request":
            raise LoadError(
                f"{path} looks like an OpenAI batch request file (no responses). "
                "Pass the batch output as --input and this file as --requests."
            )
        if kind not in formats:
            formats.append(kind)
        parsed = _parser_for(kind, path, requests)(payload, line_number)
        if parsed is None:
            skipped += 1
            continue
        records.append(parsed)
    if seen == 0:
        raise LoadError("input file is empty")
    source, extra = _source_and_mixed_warning(path, formats)
    return LoadResult(tuple(records), source, skipped, tuple(extra))


def _detect_format(payload: dict[str, Any]) -> str:
    if _is_batch_request(payload):
        return "openai-batch-request"
    if _is_batch_output(payload):
        return "openai-batch"
    if "request" in payload and "response" in payload:
        return "openai"
    if "input" in payload and "output" in payload:
        return "langfuse"
    if "request_id" in payload or "litellm_call_id" in payload or "proxy_server_request" in payload:
        return "litellm"
    return "simple"


def _is_batch_request(payload: dict[str, Any]) -> bool:
    return (
        payload.get("method") == "POST"
        and isinstance(payload.get("body"), dict)
        and "custom_id" in payload
        and "response" not in payload
    )


def _is_batch_output(payload: dict[str, Any]) -> bool:
    response = payload.get("response")
    if "custom_id" not in payload or not isinstance(response, dict):
        return False
    return "body" in response or "status_code" in response


def _source_and_mixed_warning(path: Path, formats: list[str]) -> tuple[str, tuple[str, ...]]:
    if not formats:
        return "simple", ()
    if len(formats) == 1:
        return formats[0], ()
    listed = ", ".join(formats)
    return "mixed", (f"mixed log schemas in {path}: {listed}. Each row was parsed on its own.",)


def _parse_object(path: Path, line_number: int, stripped: str) -> dict[str, Any]:
    try:
        payload = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise LoadError(f"{path}: line {line_number} is not valid JSON: {exc}") from exc
    if isinstance(payload, list):
        raise LoadError(
            f"{path}: top-level JSON arrays are not supported; use JSONL, one object per line"
        )
    if not isinstance(payload, dict):
        raise LoadError(f"{path}: line {line_number} must be a JSON object")
    return payload


def _load_request_index(path: Path, encoding: str | None) -> dict[str, _BatchRequest]:
    if not path.exists():
        raise LoadError(f"batch requests not found: {path}")
    if path.is_dir():
        raise LoadError(f"{path} is a directory, not a batch request file")
    text, _warnings = _read_log_text(path, encoding)
    _reject_huge_lines(path, text)
    index: dict[str, _BatchRequest] = {}
    seen = 0
    rows: list[tuple[int, dict[str, Any]]] = []
    if _is_json_array(text):
        payload = json.loads(text.lstrip())
        if not isinstance(payload, list):
            raise LoadError(f"{path} is not a JSON array")
        for index_number, item in enumerate(payload, start=1):
            if not isinstance(item, dict):
                raise LoadError(f"{path}: item {index_number} must be a JSON object")
            rows.append((index_number, item))
    else:
        for line_number, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if not stripped:
                continue
            rows.append((line_number, _parse_object(path, line_number, stripped)))
    for line_number, payload in rows:
        seen += 1
        custom_id = payload.get("custom_id")
        if not isinstance(custom_id, str) or not custom_id:
            raise LoadError(f"{path}: line {line_number} is missing custom_id")
        if custom_id in index:
            raise LoadError(f"{path}: duplicate custom_id {custom_id!r}")
        body = payload.get("body") if isinstance(payload.get("body"), dict) else payload
        if not isinstance(body, dict):
            raise LoadError(f"{path}: line {line_number} has no request body")
        messages = as_messages(body.get("messages"))
        model = body.get("model")
        if messages is None or not isinstance(model, str) or not model:
            raise LoadError(f"{path}: line {line_number} is missing model or messages")
        index[custom_id] = _BatchRequest(model=model, messages=tuple(messages))
    if seen == 0:
        raise LoadError(f"{path} is empty")
    return index


def _from_openai_batch(
    payload: dict[str, Any],
    line_number: int,
    path: Path,
    requests: dict[str, _BatchRequest] | None,
) -> LogRecord | None:
    custom_id = payload.get("custom_id")
    if not isinstance(custom_id, str) or not custom_id:
        raise LoadError(f"{path}: line {line_number} is missing custom_id")
    error = payload.get("error")
    if error not in (None, "", {}):
        return None
    response = payload.get("response")
    if not isinstance(response, dict):
        return None
    status = response.get("status_code")
    if isinstance(status, int) and not isinstance(status, bool) and status >= 400:
        return None
    body = response.get("body") if isinstance(response.get("body"), dict) else response
    if not isinstance(body, dict):
        return None
    text = response_text(body)
    if text is None:
        return None
    joined = requests.get(custom_id) if requests is not None else None
    embedded = payload.get("request") if isinstance(payload.get("request"), dict) else None
    messages: tuple[tuple[str, str], ...] | None = None
    model: object = None
    if joined is not None:
        messages = joined.messages
        model = joined.model
    elif isinstance(embedded, dict):
        raw_body = embedded.get("body")
        request_body = raw_body if isinstance(raw_body, dict) else embedded
        parsed_messages = as_messages(request_body.get("messages"))
        if parsed_messages:
            messages = tuple(parsed_messages)
        model = request_body.get("model")
    if messages is None:
        raise LoadError(
            f"{path}: line {line_number} is OpenAI batch output (custom_id {custom_id!r}) "
            "and has no prompt. Pass --requests with the batch input JSONL."
        )
    if not isinstance(model, str) or not model:
        model = body.get("model") or payload.get("model")
    if not isinstance(model, str) or not model:
        raise LoadError(f"{path}: line {line_number} is missing model")
    prompt_tokens, completion_tokens = usage_tokens(body)
    if prompt_tokens is None:
        prompt_tokens, completion_tokens = usage_tokens(payload)
    return _finish(
        record_id=custom_id,
        model=model,
        messages=tuple(Message(role, content) for role, content in messages),
        response=text,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        latency=latency_ms(payload),
        source_format="openai-batch",
        timestamp=None,
    )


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
