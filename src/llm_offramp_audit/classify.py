"""Explainable task labels: keyword rules, plus a local hashing embedding as a second opinion.

The embedding never overrides a keyword label. It is a disagreement flag, not a model.
"""

from __future__ import annotations

import hashlib
import math
import re

from llm_offramp_audit.models import Classification, Message

TASKS: tuple[str, ...] = (
    "code",
    "extraction",
    "classification",
    "summarization",
    "long_reasoning",
    "short_qa",
)

_PRIORITY: tuple[str, ...] = TASKS

_PROTOTYPES: dict[str, str] = {
    "extraction": "extract the fields and return json with keys",
    "classification": "classify the label sentiment category one of",
    "summarization": "summarize the passage into a short summary",
    "short_qa": "answer this short factual question briefly",
    "code": "implement a python function and return the code",
    "long_reasoning": "reason step by step through a long problem",
}

_DIM = 32


def classify(messages: tuple[Message, ...], *, use_embedding: bool = True) -> Classification:
    text = "\n".join(message.content for message in messages).lower()
    scores, bucket = _keyword_scores(text)
    best_score = max(scores.values()) if scores else 0.0
    if best_score >= 2:
        task = max(_PRIORITY, key=lambda name: (scores[name], -_PRIORITY.index(name)))
        reasons = tuple(bucket[task])
        keyword_score = scores[task]
    elif "?" in text and len(text) <= 600:
        task = "short_qa"
        reasons = ("short question and no stronger task keyword",)
        keyword_score = 1.0
    else:
        task = "other"
        reasons = ("no task keyword cleared the bar",)
        keyword_score = 0.0

    embedding_task = task
    embedding_cosine = 0.0
    if use_embedding:
        embedding_task, embedding_cosine = _nearest_prototype(text)
    agreement = embedding_task == task
    if use_embedding and not agreement and task != "other":
        reasons = (
            *reasons,
            (
                f"hashing-trick embedding is closer to {embedding_task} "
                f"(cosine {embedding_cosine:.2f}). Keyword label kept."
            ),
        )
    if task == "other" and use_embedding:
        reasons = (
            *reasons,
            (
                f"nearest hashing prototype is {embedding_task} "
                f"(cosine {embedding_cosine:.2f}), not used as the label"
            ),
        )
    return Classification(
        task=task,
        keyword_score=keyword_score,
        reasons=reasons,
        embedding_task=embedding_task,
        embedding_cosine=embedding_cosine,
        embedding_agreement=agreement,
    )


def _keyword_scores(text: str) -> tuple[dict[str, float], dict[str, list[str]]]:
    scores = {task: 0.0 for task in TASKS}
    reasons: dict[str, list[str]] = {task: [] for task in TASKS}

    def add(task: str, points: float, reason: str) -> None:
        scores[task] += points
        reasons[task].append(reason)

    if any(
        phrase in text
        for phrase in (
            "extract",
            "return json",
            "as json",
            "json with keys",
            "output json",
            "key-value",
        )
    ):
        add("extraction", 3, "asks to extract fields or return JSON")
    if "```json" in text or "json schema" in text:
        add("extraction", 2, "contains a JSON schema or a json fence")

    if any(
        phrase in text
        for phrase in ("classify", "sentiment", "which category", "label this", "one of:")
    ):
        add("classification", 3, "asks for a class or a label")

    if any(phrase in text for phrase in ("summarize", "summary", "tl;dr", "tldr", "condense")):
        add("summarization", 3, "asks for a summary")

    if (
        any(
            phrase in text
            for phrase in (
                "implement",
                "python function",
                "write a function",
                "debug this",
                "refactor",
                "sql query",
                "stack trace",
            )
        )
        or "```" in text
        or "def " in text
    ):
        add("code", 3, "asks for code or already contains code")
    if re.search(r"`[a-z_][a-z0-9_]*`", text):
        add("code", 1, "names an identifier in backticks")

    if any(
        phrase in text
        for phrase in (
            "step by step",
            "chain of thought",
            "reason carefully",
            "long reasoning",
            "prove that",
        )
    ):
        add("long_reasoning", 3, "asks for multi-step reasoning")
    if len(text) > 1800:
        add("long_reasoning", 1, "prompt is long")

    return scores, reasons


def _nearest_prototype(text: str) -> tuple[str, float]:
    vector = _embed(text)
    best_task = "other"
    best_score = -1.0
    for task, prototype in _PROTOTYPES.items():
        score = _cosine(vector, _embed(prototype))
        if score > best_score:
            best_task = task
            best_score = score
    return best_task, best_score


def _embed(text: str) -> list[float]:
    vector = [0.0] * _DIM
    for token in re.findall(r"[a-z0-9]+", text.lower()):
        digest = hashlib.blake2s(token.encode("utf-8"), digest_size=8).digest()
        index = int.from_bytes(digest[:2], "little") % _DIM
        sign = 1.0 if digest[2] % 2 == 0 else -1.0
        vector[index] += sign
    norm = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / norm for value in vector]


def _cosine(left: list[float], right: list[float]) -> float:
    return sum(a * b for a, b in zip(left, right, strict=True))
