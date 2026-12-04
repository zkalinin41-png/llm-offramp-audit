"""Domain types for one audit run."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, cast


@dataclass(frozen=True)
class Message:
    role: str
    content: str


@dataclass(frozen=True)
class LogRecord:
    """One logged request and the response that was stored with it."""

    id: str
    model: str
    messages: tuple[Message, ...]
    response: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: float | None
    source_format: str
    tokens_estimated: bool
    timestamp: str | None = None
    synthetic: bool = False

    def user_text(self) -> str:
        parts = [message.content for message in self.messages]
        return "\n".join(parts)


@dataclass(frozen=True)
class LoadResult:
    records: tuple[LogRecord, ...]
    source_format: str
    skipped_no_response: int
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class RedactionTotals:
    emails: int = 0
    phones: int = 0
    secrets: int = 0

    def __add__(self, other: RedactionTotals) -> RedactionTotals:
        return RedactionTotals(
            emails=self.emails + other.emails,
            phones=self.phones + other.phones,
            secrets=self.secrets + other.secrets,
        )

    def as_dict(self) -> dict[str, int]:
        return {"emails": self.emails, "phones": self.phones, "secrets": self.secrets}

    @property
    def total(self) -> int:
        return self.emails + self.phones + self.secrets


@dataclass(frozen=True)
class Classification:
    task: str
    keyword_score: float
    reasons: tuple[str, ...]
    embedding_task: str
    embedding_cosine: float
    embedding_agreement: bool


@dataclass(frozen=True)
class SampleScore:
    request_id: str
    provider_id: str
    score: float
    format_score: float
    similarity: float
    checks: tuple[str, ...]
    capped: bool


@dataclass(frozen=True)
class CandidateResult:
    provider_id: str
    model: str
    billing: str
    currency: str
    mean_score: float | None
    sample_size: int
    format_fail_rate: float | None
    decision: str
    cost_per_1k: float | None
    mean_latency_ms: float | None
    notes: tuple[str, ...]
    samples: tuple[SampleScore, ...] = ()
    judge_mean: float | None = None
    judge_sample_size: int = 0


@dataclass(frozen=True)
class GroupResult:
    task: str
    count: int
    sample_size: int
    sample_confidence: str
    reasons: tuple[str, ...]
    original_models: tuple[str, ...]
    mean_prompt_tokens: float
    mean_completion_tokens: float
    tokens_estimated_count: int
    logged_latency_ms: float | None
    original_cost_per_1k_usd: float | None
    unpriced_count: int
    candidates: tuple[CandidateResult, ...]
    action: str
    action_reason: str
    chosen_provider: str | None
    chosen_model: str | None


@dataclass(frozen=True)
class Totals:
    requests: int
    per_1k_before_usd: float | None
    per_1k_after_usd: float | None
    per_1k_difference_usd: float | None
    observed_before_usd: float | None
    observed_after_usd: float | None
    observed_difference_usd: float | None
    priced_requests: int
    unpriced_requests: int
    moved_tasks: tuple[str, ...]
    notes: tuple[str, ...]


@dataclass(frozen=True)
class ResidencyNote:
    provider_id: str
    display_name: str
    base_url: str
    model: str
    where: str
    docs_url: str
    summary: str


@dataclass(frozen=True)
class AuditReport:
    schema_version: int
    tool_version: str
    mode: str
    synthetic: bool
    generated_at: str
    pricing_retrieved: str
    pricing_disclaimer: str
    redactions: RedactionTotals
    groups: tuple[GroupResult, ...]
    totals: Totals
    residency: tuple[ResidencyNote, ...]
    judge_ran: bool
    warnings: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        plain = _as_plain(self)
        if not isinstance(plain, dict):
            raise TypeError("report did not serialize to an object")
        return cast(dict[str, Any], plain)


def _as_plain(value: object) -> object:
    if hasattr(value, "__dataclass_fields__"):
        data = {}
        fields = value.__dataclass_fields__
        for name in fields:
            data[name] = _as_plain(getattr(value, name))
        return data
    if isinstance(value, tuple):
        return [_as_plain(item) for item in value]
    if isinstance(value, list):
        return [_as_plain(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _as_plain(item) for key, item in value.items()}
    return value


def with_messages(record: LogRecord, messages: tuple[Message, ...], response: str) -> LogRecord:
    return replace(record, messages=messages, response=response)
