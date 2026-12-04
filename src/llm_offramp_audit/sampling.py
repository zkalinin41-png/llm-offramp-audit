"""Reproducible samples. This is a hash sample, not a probability sample."""

from __future__ import annotations

import hashlib

from llm_offramp_audit.models import LogRecord


def sample_records(records: tuple[LogRecord, ...], size: int, seed: int) -> tuple[LogRecord, ...]:
    if size < 1:
        raise ValueError("sample size must be >= 1")
    if len(records) <= size:
        return tuple(sorted(records, key=lambda record: record.id))
    ranked = sorted(
        records,
        key=lambda record: hashlib.sha256(f"{seed}:{record.id}".encode()).hexdigest(),
    )
    return tuple(ranked[:size])


def sample_confidence(sample_size: int) -> str:
    """A label for how much weight to put on the sample. Never 'high' or 'proven'."""

    if sample_size < 3:
        return "insufficient"
    if sample_size < 8:
        return "low"
    if sample_size < 30:
        return "moderate"
    return "larger_sample_still_a_snapshot"
