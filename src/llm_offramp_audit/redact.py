"""Best-effort redaction. This is not anonymization and not a GDPR compliance step."""

from __future__ import annotations

import re

from llm_offramp_audit.models import LogRecord, Message, RedactionTotals, with_messages

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
        re.DOTALL,
    ),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\bsk-(?:proj-|ant-|ant-api\d+-)?[A-Za-z0-9_\-]{16,}\b"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{12,}\b", re.IGNORECASE),
    re.compile(
        r"(?i)\b(?:api[_-]?key|secret|token)\b\s*[:=]\s*[^\s\"']{8,}",
    ),
)

_EMAIL = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_PHONE = re.compile(
    r"(?<!\w)(?:\+\d{1,3}[\s.\-]?)?(?:\(\d{2,4}\)[\s.\-]?)?\d{3}[\s.\-]\d{3}[\s.\-]\d{4}(?!\w)"
)


def redact_text(text: str) -> tuple[str, RedactionTotals]:
    secrets = 0
    updated = text
    for pattern in _SECRET_PATTERNS:
        updated, count = pattern.subn("[REDACTED_SECRET]", updated)
        secrets += count
    updated, emails = _EMAIL.subn("[REDACTED_EMAIL]", updated)
    updated, phones = _PHONE.subn("[REDACTED_PHONE]", updated)
    return updated, RedactionTotals(emails=emails, phones=phones, secrets=secrets)


def redact_record(record: LogRecord) -> tuple[LogRecord, RedactionTotals]:
    totals = RedactionTotals()
    messages: list[Message] = []
    for message in record.messages:
        content, counts = redact_text(message.content)
        totals += counts
        messages.append(Message(message.role, content))
    response, response_counts = redact_text(record.response)
    totals += response_counts
    return with_messages(record, tuple(messages), response), totals


def redact_records(
    records: tuple[LogRecord, ...],
) -> tuple[tuple[LogRecord, ...], RedactionTotals]:
    totals = RedactionTotals()
    redacted: list[LogRecord] = []
    for record in records:
        cleaned, counts = redact_record(record)
        totals += counts
        redacted.append(cleaned)
    return tuple(redacted), totals
