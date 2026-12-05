"""Run one audit: load, redact, group, replay or read the cassette, score, price."""

from __future__ import annotations

import json
import os
import sys
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.resources import files
from pathlib import Path

from llm_offramp_audit import __version__
from llm_offramp_audit.classify import classify
from llm_offramp_audit.decide import choose_action, decide_candidate
from llm_offramp_audit.errors import LoadError, SpendRefused
from llm_offramp_audit.loaders import load_path
from llm_offramp_audit.messages import NOT_A_BENCHMARK
from llm_offramp_audit.models import (
    AuditReport,
    CandidateResult,
    GroupResult,
    LogRecord,
    RedactionTotals,
    ResidencyNote,
    SampleScore,
    Totals,
)
from llm_offramp_audit.pricing import PriceTable, format_money, load_pricing, quote
from llm_offramp_audit.providers import PROVIDERS, Provider, get_provider, with_base_url
from llm_offramp_audit.redact import redact_records, redact_text
from llm_offramp_audit.replay import (
    ReplayReply as LiveReply,
)
from llm_offramp_audit.replay import (
    UrlOpener,
    confirm_spend,
    default_opener,
    replay_live,
    worst_case_usd,
)
from llm_offramp_audit.sampling import sample_confidence, sample_records
from llm_offramp_audit.score import score_pair

_TASK_ORDER = (
    "extraction",
    "classification",
    "summarization",
    "short_qa",
    "code",
    "long_reasoning",
    "other",
)


@dataclass(frozen=True)
class AuditOptions:
    demo: bool
    input_path: Path | None
    output_dir: Path
    fmt: str | None
    live: bool
    yes: bool
    max_spend: float | None
    providers: tuple[str, ...]
    sample_size: int
    seed: int
    max_output_tokens: int
    judge: bool
    pricing_path: Path | None
    base_url: str | None
    api_key_env: str | None
    timeout: float
    stdin_is_tty: bool = False
    encoding: str | None = None
    requests_path: Path | None = None


def run_audit(options: AuditOptions, opener: UrlOpener | None = None) -> AuditReport:
    table = load_pricing(options.pricing_path)
    if options.demo:
        records = _demo_logs()
        mode = "demo"
    else:
        if options.input_path is None:
            raise LoadError("pass a log file, or pass --demo")
        loaded = load_path(
            options.input_path,
            options.fmt,
            encoding=options.encoding,
            requests_path=options.requests_path,
        )
        records = loaded.records
        mode = "live" if options.live else "dry_run"
        for warning in loaded.warnings:
            print(f"WARNING: {warning}", file=sys.stderr)

    redacted, redaction_totals = redact_records(records)
    synthetic = options.demo or (bool(redacted) and all(record.synthetic for record in redacted))
    providers = _providers(options)
    grouped = _group(redacted)
    samples = {
        task: sample_records(rows, options.sample_size, options.seed) for task, rows in grouped
    }
    live_replies: tuple[LiveReply, ...] = ()
    cassette: dict[str, dict[str, str]] = {}
    judge_ran = False
    if mode == "demo":
        cassette = _load_cassette()
        _require_cassette(samples, providers, cassette)
    elif mode == "live":
        if options.max_spend is None:
            raise SpendRefused("--live requires --max-spend. No request was sent.")
        flat = tuple(record for rows in samples.values() for record in rows)
        estimate, calls = worst_case_usd(
            samples=flat,
            providers=providers,
            table=table,
            max_output_tokens=options.max_output_tokens,
            judge=options.judge,
            eur_to_usd=table.eur_to_usd,
        )
        _print_live_plan(providers, flat, estimate, options.max_spend, calls)
        confirm_spend(
            estimate=estimate,
            cap=options.max_spend,
            calls=calls,
            yes=options.yes,
            stdin_is_tty=options.stdin_is_tty,
        )
        paired = tuple((task, record) for task, rows in samples.items() for record in rows)
        live_replies = replay_live(
            samples=paired,
            providers=providers,
            table=table,
            max_output_tokens=options.max_output_tokens,
            max_spend=options.max_spend,
            timeout=options.timeout,
            judge=options.judge,
            opener=opener or default_opener,
            eur_to_usd=table.eur_to_usd,
            env=_environ(),
            key_env_override=options.api_key_env,
        )
        judge_ran = options.judge

    groups = tuple(
        _build_group(
            task=task,
            rows=rows,
            sampled=samples[task],
            providers=providers,
            table=table,
            mode=mode,
            cassette=cassette,
            live_replies=live_replies,
        )
        for task, rows in grouped
    )
    totals = _totals(redacted, groups, table)
    warnings = _report_warnings(redacted, redaction_totals, synthetic, table)
    return AuditReport(
        schema_version=1,
        tool_version=__version__,
        mode=mode,
        synthetic=synthetic,
        generated_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        pricing_retrieved=table.retrieved,
        pricing_disclaimer=table.disclaimer,
        redactions=redaction_totals,
        groups=groups,
        totals=totals,
        residency=_residency(),
        judge_ran=judge_ran,
        warnings=warnings,
    )


def render_summary(report: AuditReport) -> str:
    totals = report.totals
    lines = [
        (
            "SYNTHETIC DEMO. No network calls. Fixture replies, not model output."
            if report.synthetic
            else f"Mode: {report.mode}."
        ),
        (
            f"Requests: {totals.requests}. "
            f"Priced: {totals.priced_requests}. Unpriced: {totals.unpriced_requests}."
        ),
        (
            "Redacted: "
            f"{report.redactions.emails} email, "
            f"{report.redactions.phones} phone, "
            f"{report.redactions.secrets} secret."
        ),
        "List-price difference per 1,000 requests at this mix (not a bill):",
        f"  before:     {format_money(totals.per_1k_before_usd, 'USD')}",
        f"  after:      {format_money(totals.per_1k_after_usd, 'USD')}",
        f"  difference: {format_money(totals.per_1k_difference_usd, 'USD')}",
        (
            "Observed on this file: "
            f"{format_money(totals.observed_before_usd, 'USD')} -> "
            f"{format_money(totals.observed_after_usd, 'USD')}."
        ),
        "Tasks (sample confidence is not a confidence interval):",
    ]
    for group in report.groups:
        chosen = group.chosen_provider or "-"
        lines.append(
            f"  {group.task:<16} n={group.count:<3} scored={group.sample_size:<3} "
            f"{group.sample_confidence:<28} {group.action:<12} {chosen}"
        )
    if report.judge_ran:
        lines.append("Judge: ran as an advisory score. It does not change move or keep.")
    else:
        lines.append("Judge: not run. Routing uses deterministic checks only.")
    lines.append(
        "Wrote report.html, report.md, report.json, routing-policy.yaml, "
        "litellm.config.yaml, openrouter-models.yaml, redacted.jsonl"
    )
    return "\n".join(lines) + "\n"


def write_redacted(path: Path, records: tuple[LogRecord, ...]) -> None:
    lines: list[str] = []
    for record in records:
        payload = {
            "id": record.id,
            "model": record.model,
            "messages": [
                {"role": message.role, "content": message.content} for message in record.messages
            ],
            "response": record.response,
            "prompt_tokens": record.prompt_tokens,
            "completion_tokens": record.completion_tokens,
            "tokens_estimated": record.tokens_estimated,
            "synthetic": record.synthetic,
        }
        lines.append(json.dumps(payload, ensure_ascii=False))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _demo_logs() -> tuple[LogRecord, ...]:
    path = Path(str(files("llm_offramp_audit.data").joinpath("demo", "logs.jsonl")))
    return load_path(path, "simple").records


def _load_cassette() -> dict[str, dict[str, str]]:
    raw = (
        files("llm_offramp_audit.data").joinpath("demo", "replays.json").read_text(encoding="utf-8")
    )
    payload = json.loads(raw)
    if not isinstance(payload, dict) or payload.get("synthetic") is not True:
        raise LoadError("demo cassette is missing synthetic: true")
    replies = payload.get("replies")
    if not isinstance(replies, dict):
        raise LoadError("demo cassette has no replies object")
    parsed: dict[str, dict[str, str]] = {}
    for request_id, candidates in replies.items():
        if not isinstance(request_id, str) or not isinstance(candidates, dict):
            raise LoadError("demo cassette replies are malformed")
        parsed[request_id] = {}
        for provider_id, text in candidates.items():
            if not isinstance(provider_id, str) or not isinstance(text, str):
                raise LoadError(f"demo cassette reply {request_id} is malformed")
            parsed[request_id][provider_id] = text
    return parsed


def _require_cassette(
    samples: dict[str, tuple[LogRecord, ...]],
    providers: tuple[Provider, ...],
    cassette: dict[str, dict[str, str]],
) -> None:
    for rows in samples.values():
        for record in rows:
            found = cassette.get(record.id)
            if found is None:
                raise LoadError(f"demo cassette has no replies for {record.id}")
            for provider in providers:
                if provider.id not in found:
                    raise LoadError(
                        f"demo cassette has no {provider.id} reply for {record.id}. "
                        "Refusing to invent one."
                    )


def _providers(options: AuditOptions) -> tuple[Provider, ...]:
    ids = options.providers or tuple(provider.id for provider in PROVIDERS)
    if options.live and not options.providers:
        raise SpendRefused("--live requires at least one --provider. No request was sent.")
    if options.base_url and len(ids) != 1:
        raise LoadError("--base-url applies to a single --provider")
    resolved: list[Provider] = []
    for provider_id in ids:
        try:
            provider = get_provider(provider_id)
        except KeyError as exc:
            raise LoadError(str(exc)) from exc
        if options.base_url:
            provider = with_base_url(provider, options.base_url)
        resolved.append(provider)
    return tuple(resolved)


def _group(records: tuple[LogRecord, ...]) -> tuple[tuple[str, tuple[LogRecord, ...]], ...]:
    buckets: dict[str, list[LogRecord]] = {}
    for record in records:
        label = classify(record.messages).task
        buckets.setdefault(label, []).append(record)
    ordered = [task for task in _TASK_ORDER if task in buckets]
    ordered.extend(sorted(task for task in buckets if task not in _TASK_ORDER))
    return tuple((task, tuple(buckets[task])) for task in ordered)


def _build_group(
    *,
    task: str,
    rows: tuple[LogRecord, ...],
    sampled: tuple[LogRecord, ...],
    providers: tuple[Provider, ...],
    table: PriceTable,
    mode: str,
    cassette: dict[str, dict[str, str]],
    live_replies: tuple[LiveReply, ...],
) -> GroupResult:
    labels = [classify(record.messages) for record in rows]
    reason_counts: Counter[str] = Counter()
    for label in labels:
        for reason in label.reasons:
            if "hashing-trick" in reason or "nearest hashing" in reason:
                continue
            reason_counts[reason] += 1
    reasons = tuple(reason for reason, _count in reason_counts.most_common(4))
    original_cost, unpriced = _mean_usd(
        rows, table, model_for=lambda record: record.model, eu=False
    )
    latencies = [record.latency_ms for record in rows if record.latency_ms is not None]
    logged_latency = sum(latencies) / len(latencies) if latencies else None
    candidates = tuple(
        _candidate(
            task=task,
            rows=rows,
            sampled=sampled,
            provider=provider,
            table=table,
            mode=mode,
            cassette=cassette,
            live_replies=live_replies,
        )
        for provider in providers
    )
    action, reason, chosen_provider, chosen_model = choose_action(candidates)
    if chosen_provider is not None:
        others = [
            candidate.provider_id
            for candidate in candidates
            if candidate.decision == "move" and candidate.provider_id != chosen_provider
        ]
        if others:
            reason += (
                " Also cleared the bar on this sample, not used for the USD difference: "
                + ", ".join(others)
                + "."
            )
    return GroupResult(
        task=task,
        count=len(rows),
        sample_size=len(sampled),
        sample_confidence=sample_confidence(len(sampled)),
        reasons=reasons,
        original_models=tuple(sorted({record.model for record in rows})),
        mean_prompt_tokens=sum(record.prompt_tokens for record in rows) / len(rows),
        mean_completion_tokens=sum(record.completion_tokens for record in rows) / len(rows),
        tokens_estimated_count=sum(1 for record in rows if record.tokens_estimated),
        logged_latency_ms=logged_latency,
        original_cost_per_1k_usd=original_cost,
        unpriced_count=unpriced,
        candidates=candidates,
        action=action,
        action_reason=reason,
        chosen_provider=chosen_provider,
        chosen_model=chosen_model,
    )


def _candidate(
    *,
    task: str,
    rows: tuple[LogRecord, ...],
    sampled: tuple[LogRecord, ...],
    provider: Provider,
    table: PriceTable,
    mode: str,
    cassette: dict[str, dict[str, str]],
    live_replies: tuple[LiveReply, ...],
) -> CandidateResult:
    cost, currency = _candidate_cost(rows, provider, table)
    notes: list[str] = []
    if provider.billing == "self_hosted":
        notes.append(
            "API list price is not a saving. Compute, power, and operations are not priced."
        )
    if currency == "EUR":
        notes.append("EUR list price. Not added to the USD difference unless eur_to_usd is set.")
    if mode == "dry_run":
        notes.append("Not replayed.")
        return CandidateResult(
            provider_id=provider.id,
            model=provider.default_model,
            billing=provider.billing,
            currency=currency,
            mean_score=None,
            sample_size=0,
            format_fail_rate=None,
            decision="not_scored",
            cost_per_1k=cost,
            mean_latency_ms=None,
            notes=tuple(notes),
        )
    scores: list[SampleScore] = []
    judge_scores: list[float] = []
    latencies: list[float] = []
    by_id = {(reply.request_id, reply.provider_id): reply for reply in live_replies}
    for record in sampled:
        if mode == "demo":
            text, _extra = redact_text(cassette[record.id][provider.id])
            reply_latency = None
            judge_score = None
        else:
            reply = by_id[(record.id, provider.id)]
            text = reply.text
            reply_latency = reply.latency_ms
            judge_score = reply.judge_score
        scored = score_pair(task, record, text, provider.id)
        scores.append(scored)
        if judge_score is not None:
            judge_scores.append(judge_score)
        if reply_latency is not None:
            latencies.append(reply_latency)
    mean = sum(sample.score for sample in scores) / len(scores)
    blocked = sum(1 for sample in scores if sample.capped or sample.format_score < 0.999) / len(
        scores
    )
    if mode == "demo":
        notes.append("Score is on an authored fixture reply, not a provider response.")
    return CandidateResult(
        provider_id=provider.id,
        model=provider.default_model,
        billing=provider.billing,
        currency=currency,
        mean_score=mean,
        sample_size=len(scores),
        format_fail_rate=blocked,
        decision=decide_candidate(tuple(scores)),
        cost_per_1k=cost,
        mean_latency_ms=(sum(latencies) / len(latencies)) if latencies else None,
        notes=tuple(notes),
        samples=tuple(scores),
        judge_mean=(sum(judge_scores) / len(judge_scores)) if judge_scores else None,
        judge_sample_size=len(judge_scores),
    )


def _candidate_cost(
    rows: tuple[LogRecord, ...], provider: Provider, table: PriceTable
) -> tuple[float | None, str]:
    if provider.billing == "self_hosted":
        return None, "USD"
    amounts: list[float] = []
    currency = provider.currency
    for record in rows:
        priced = quote(
            table,
            provider.default_model,
            record.prompt_tokens,
            record.completion_tokens,
            eu=provider.apply_eu_multiplier,
        )
        if not priced.priced or priced.amount is None:
            return None, currency
        currency = priced.currency
        amounts.append(priced.amount)
    if not amounts:
        return None, currency
    return sum(amounts) / len(amounts) * 1000.0, currency


def _mean_usd(
    rows: tuple[LogRecord, ...],
    table: PriceTable,
    *,
    model_for: Callable[[LogRecord], str],
    eu: bool,
) -> tuple[float | None, int]:
    amounts: list[float] = []
    unpriced = 0
    for record in rows:
        priced = quote(
            table,
            model_for(record),
            record.prompt_tokens,
            record.completion_tokens,
            eu=eu,
        )
        if priced.priced and priced.currency == "USD" and priced.amount is not None:
            amounts.append(priced.amount)
        else:
            unpriced += 1
    if not amounts:
        return None, unpriced
    return sum(amounts) / len(amounts) * 1000.0, unpriced


def _totals(
    records: tuple[LogRecord, ...],
    groups: tuple[GroupResult, ...],
    table: PriceTable,
) -> Totals:
    chosen = {group.task: group for group in groups}
    labels = {record.id: classify(record.messages).task for record in records}
    before = 0.0
    after = 0.0
    priced = 0
    unpriced = 0
    for record in records:
        original = quote(table, record.model, record.prompt_tokens, record.completion_tokens)
        if not original.priced or original.currency != "USD" or original.amount is None:
            unpriced += 1
            continue
        priced += 1
        before += original.amount
        group = chosen[labels[record.id]]
        if group.action == "move" and group.chosen_model and group.chosen_provider:
            provider = get_provider(group.chosen_provider)
            moved = quote(
                table,
                group.chosen_model,
                record.prompt_tokens,
                record.completion_tokens,
                eu=provider.apply_eu_multiplier,
            )
            if moved.priced and moved.currency == "USD" and moved.amount is not None:
                after += moved.amount
            else:
                after += original.amount
        else:
            after += original.amount
    if priced == 0:
        return Totals(
            requests=len(records),
            per_1k_before_usd=None,
            per_1k_after_usd=None,
            per_1k_difference_usd=None,
            observed_before_usd=None,
            observed_after_usd=None,
            observed_difference_usd=None,
            priced_requests=0,
            unpriced_requests=unpriced,
            moved_tasks=tuple(group.task for group in groups if group.action == "move"),
            notes=("No logged model had a USD list price, so no dollar difference is shown.",),
        )
    per_before = before / priced * 1000.0
    per_after = after / priced * 1000.0
    notes = [
        "Per 1,000 request figures scale the mean priced request in this file. They are not a forecast of your traffic.",
        "The after price keeps the logged model unless that task's sample cleared the move bar on a USD-priced API.",
        "Self-hosted compute is not included. EUR list prices are not converted unless eur_to_usd is set.",
    ]
    if unpriced:
        notes.append(
            f"{unpriced} requests were left out of the dollar totals because the model is not in pricing.yaml."
        )
    return Totals(
        requests=len(records),
        per_1k_before_usd=per_before,
        per_1k_after_usd=per_after,
        per_1k_difference_usd=per_before - per_after,
        observed_before_usd=before,
        observed_after_usd=after,
        observed_difference_usd=before - after,
        priced_requests=priced,
        unpriced_requests=unpriced,
        moved_tasks=tuple(group.task for group in groups if group.action == "move"),
        notes=tuple(notes),
    )


def _residency() -> tuple[ResidencyNote, ...]:
    return tuple(
        ResidencyNote(
            provider_id=provider.id,
            display_name=provider.display_name,
            base_url=provider.base_url,
            model=provider.default_model,
            where=provider.where,
            docs_url=provider.docs_url,
            summary=provider.summary,
        )
        for provider in PROVIDERS
    )


def _report_warnings(
    records: tuple[LogRecord, ...],
    redactions: RedactionTotals,
    synthetic: bool,
    table: PriceTable,
) -> tuple[str, ...]:
    warnings = [
        "The redactor is a pattern pass, not anonymization, and not a legal determination.",
        table.disclaimer,
    ]
    if redactions.total == 0:
        warnings.append(
            "No common email, phone, or key pattern was found. That does not mean the log is free of personal data."
        )
    if any(record.tokens_estimated for record in records):
        count = sum(1 for record in records if record.tokens_estimated)
        warnings.append(
            f"{count} requests had no token counts. Those rows use a 4-characters-per-token estimate, marked in the JSON."
        )
    if synthetic:
        warnings.append(NOT_A_BENCHMARK)
    return tuple(warnings)


def _print_live_plan(
    providers: tuple[Provider, ...],
    records: tuple[LogRecord, ...],
    estimate: float,
    cap: float,
    calls: int,
) -> None:
    names = ", ".join(f"{provider.id} ({provider.base_url})" for provider in providers)
    print(
        (
            f"About to send {len(records)} redacted prompts "
            f"to {len(providers)} provider(s): {names}.\n"
            f"Calls: {calls}. Worst-case list-price estimate: {estimate:.6f} USD. "
            f"Cap: {cap:.6f} USD.\n"
            "The estimate uses pricing.yaml and --max-output-tokens. It is not a quote."
        ),
        file=sys.stderr,
    )


def _environ() -> dict[str, str]:
    return dict(os.environ)
