"""Deterministic comparison of a logged response and a candidate reply.

The number is a sample check, not a quality guarantee and not a benchmark.
"""

from __future__ import annotations

import difflib
import json
import re
from typing import Any

from llm_offramp_audit.models import LogRecord, SampleScore
from llm_offramp_audit.textutil import canonical_json, normalize_space, parse_json_value

# A failed format check cannot clear the move bar. 0.55 sits under the review threshold
# only when similarity is also weak; the decider blocks "move" on any format failure.
FORMAT_FAIL_CAP = 0.55
# A wrong number in an extraction must not look like parity.
NUMERIC_MISMATCH_CAP = 0.64

_WEIGHT_NONEMPTY = 0.15
_WEIGHT_FORMAT = 0.35
_WEIGHT_SIMILARITY = 0.50


def score_pair(task: str, record: LogRecord, candidate_text: str, provider_id: str) -> SampleScore:
    checks: list[str] = []
    if not candidate_text.strip():
        return SampleScore(
            request_id=record.id,
            provider_id=provider_id,
            score=0.0,
            format_score=0.0,
            similarity=0.0,
            checks=("candidate reply is empty",),
            capped=True,
        )

    format_score, similarity, extra, capped = _task_scores(task, record, candidate_text)
    checks.extend(extra)
    total = _WEIGHT_NONEMPTY + _WEIGHT_FORMAT * format_score + _WEIGHT_SIMILARITY * similarity
    if format_score < 0.999:
        total = min(total, FORMAT_FAIL_CAP)
        capped = True
        checks.append("format check failed; score capped at 0.55")
    if any(check.startswith("a number does not match") for check in checks):
        total = min(total, NUMERIC_MISMATCH_CAP)
        capped = True
        checks.append("numeric mismatch caps the score at 0.64")
    total = max(0.0, min(1.0, total))
    return SampleScore(
        request_id=record.id,
        provider_id=provider_id,
        score=total,
        format_score=format_score,
        similarity=similarity,
        checks=tuple(checks),
        capped=capped,
    )


def _task_scores(
    task: str, record: LogRecord, candidate_text: str
) -> tuple[float, float, list[str], bool]:
    if task == "extraction":
        return _score_extraction(record.response, candidate_text)
    if task == "classification":
        return _score_classification(record.response, candidate_text)
    if task == "code":
        return _score_code(record, candidate_text)
    if task in {"summarization", "long_reasoning"}:
        return _score_length_band(record.response, candidate_text, task)
    similarity = _similarity(record.response, candidate_text)
    return 1.0, similarity, ["text similarity against the logged reply"], False


def _score_extraction(original: str, candidate: str) -> tuple[float, float, list[str], bool]:
    left = parse_json_value(original)
    right = parse_json_value(candidate)
    if left is None:
        return (
            1.0,
            _similarity(original, candidate),
            ["logged reply is not JSON; extraction format check skipped"],
            False,
        )
    if right is None:
        return (
            0.0,
            _similarity(original, candidate),
            ["candidate is not valid JSON"],
            True,
        )
    if canonical_json(left) == canonical_json(right):
        return 1.0, 1.0, ["JSON matches after key sort and number normalization"], False
    similarity = _leaf_recall(left, right)
    checks = [f"JSON leaf recall against the logged object is {similarity:.2f}"]
    if _numerics_differ(left, right):
        checks.append("a number does not match; the total score is capped")
    return 1.0, similarity, checks, False


def _score_classification(original: str, candidate: str) -> tuple[float, float, list[str], bool]:
    left = _label(original)
    right = _label(candidate)
    if left and left == right:
        return 1.0, 1.0, [f"label matches ({left})"], False
    return 0.0, _similarity(original, candidate), [f"label {right!r} != logged {left!r}"], True


def _score_code(record: LogRecord, candidate: str) -> tuple[float, float, list[str], bool]:
    prompt = record.user_text()
    idents = re.findall(r"`([A-Za-z_][A-Za-z0-9_]*)`", prompt)
    if idents:
        found = sum(1 for ident in idents if ident in candidate)
        format_score = found / len(idents)
        check = f"{found}/{len(idents)} required identifiers from the prompt appear in the reply"
    elif re.search(r"```|\bdef |\bfunction |\bclass ", candidate):
        format_score = 1.0
        check = "reply contains a code form and the prompt named no identifier"
    else:
        format_score = 0.0
        check = "reply has no code form"
    return format_score, _similarity(record.response, candidate), [check], format_score < 0.999


def _score_length_band(
    original: str, candidate: str, task: str
) -> tuple[float, float, list[str], bool]:
    original_len = max(len(original.strip()), 1)
    ratio = len(candidate.strip()) / original_len
    if task == "long_reasoning":
        ok = ratio >= 0.50
        band = "at least half as long as the logged reply"
    else:
        ok = 0.25 <= ratio <= 1.50
        band = "between 25% and 150% of the logged reply length"
    format_score = 1.0 if ok else 0.0
    check = f"length ratio {ratio:.2f} ({band})"
    return format_score, _similarity(original, candidate), [check], not ok


def _similarity(left: str, right: str) -> float:
    a = normalize_space(left)
    b = normalize_space(right)
    if a == b:
        return 1.0
    if not a and not b:
        return 1.0
    return difflib.SequenceMatcher(a=a, b=b).ratio()


def _label(text: str) -> str:
    stripped = text.strip()
    if not stripped:
        return ""
    line = stripped.splitlines()[0].strip().strip("`").strip(".").strip().lower()
    return line


def _leaf_recall(original: Any, candidate: Any) -> float:
    src = _leaves(original)
    if not src:
        return 1.0 if not _leaves(candidate) else 0.0
    dst = _leaves(candidate)
    return len(src & dst) / len(src)


def _leaves(value: Any) -> set[str]:
    found: set[str] = set()

    def walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            for key, child in node.items():
                walk(child, f"{path}.{key}")
            return
        if isinstance(node, list):
            for index, child in enumerate(node):
                walk(child, f"{path}[{index}]")
            return
        found.add(path + "=" + json.dumps(node, sort_keys=True, ensure_ascii=False))

    walk(value, "$")
    return found


def _numerics_differ(left: Any, right: Any) -> bool:
    left_numbers = dict(_numeric_leaves(left))
    right_numbers = dict(_numeric_leaves(right))
    for path in set(left_numbers) | set(right_numbers):
        if path not in left_numbers or path not in right_numbers:
            return True
        if abs(left_numbers[path] - right_numbers[path]) > 1e-9:
            return True
    return False


def _numeric_leaves(value: Any) -> list[tuple[str, float]]:
    found: list[tuple[str, float]] = []

    def walk(node: Any, path: str) -> None:
        if isinstance(node, bool) or node is None:
            return
        if isinstance(node, (int, float)):
            found.append((path, float(node)))
            return
        if isinstance(node, dict):
            for key, child in node.items():
                walk(child, f"{path}.{key}")
        elif isinstance(node, list):
            for index, child in enumerate(node):
                walk(child, f"{path}[{index}]")

    walk(value, "$")
    return found
