"""Replay a redacted sample. Demo reads a cassette. Live calls require --yes and a cap."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Protocol

from llm_offramp_audit.errors import LiveCallError, SpendRefused
from llm_offramp_audit.judge import judge_messages, judge_prompt_token_estimate, parse_judge_score
from llm_offramp_audit.models import LogRecord
from llm_offramp_audit.pricing import CostQuote, PriceTable, quote
from llm_offramp_audit.providers import Provider
from llm_offramp_audit.redact import redact_text


class UrlOpener(Protocol):
    def __call__(self, request: urllib.request.Request, timeout: float) -> bytes: ...


@dataclass(frozen=True)
class ReplayReply:
    request_id: str
    provider_id: str
    model: str
    text: str
    latency_ms: float | None
    prompt_tokens: int
    completion_tokens: int
    tokens_estimated: bool
    judge_score: float | None
    cost: CostQuote


def default_opener(request: urllib.request.Request, timeout: float) -> bytes:
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return bytes(response.read())
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:500]
        raise LiveCallError(f"HTTP {exc.code} from {exc.url}: {body}") from exc
    except urllib.error.URLError as exc:
        raise LiveCallError(f"request failed: {exc.reason}") from exc
    except TimeoutError as exc:
        raise LiveCallError("request timed out") from exc
    except OSError as exc:
        raise LiveCallError(f"request failed: {exc}") from exc


def confirm_spend(
    *,
    estimate: float,
    cap: float,
    calls: int,
    yes: bool,
    stdin_is_tty: bool,
    prompter: PromptFn | None = None,
) -> None:
    if calls < 1:
        raise SpendRefused("nothing to replay")
    if cap < 0:
        raise SpendRefused("--max-spend must be >= 0")
    if estimate > cap + 1e-9:
        raise SpendRefused(
            f"worst-case estimate {estimate:.6f} USD exceeds --max-spend {cap:.6f}. "
            "No request was sent. Lower --sample-size or --max-output-tokens, or raise the cap."
        )
    if yes:
        return
    if not stdin_is_tty:
        raise SpendRefused(
            "refusing live replay without --yes because stdin is not a terminal. No request was sent."
        )
    ask = prompter or input
    try:
        answer = ask("Type replay to send the redacted sample: ")
    except EOFError as exc:
        raise SpendRefused(
            "confirmation ended before 'replay' was typed. No request was sent."
        ) from exc
    if answer.strip() != "replay":
        raise SpendRefused("confirmation was not 'replay'. No request was sent.")


class PromptFn(Protocol):
    def __call__(self, prompt: str) -> str: ...


def estimate_call_usd(
    table: PriceTable,
    provider: Provider,
    prompt_tokens: int,
    max_output_tokens: int,
    *,
    judge: bool,
) -> float:
    if provider.billing == "self_hosted":
        return 0.0
    completion_quote = quote(
        table,
        provider.default_model,
        prompt_tokens,
        max_output_tokens,
        eu=provider.apply_eu_multiplier,
    )
    if not completion_quote.priced or completion_quote.currency != "USD":
        # Non-USD calls are blocked from the USD cap by converting only when a rate exists.
        # The caller handles EUR. Here we return 0 only for self-hosted; unpriced raises.
        if completion_quote.currency != "USD":
            return 0.0
        raise SpendRefused(
            f"cannot estimate spend for {provider.default_model}: {completion_quote.notes}"
        )
    total = completion_quote.amount or 0.0
    if judge:
        judge_quote = quote(
            table,
            provider.default_model,
            judge_prompt_token_estimate(),
            max_output_tokens,
            eu=provider.apply_eu_multiplier,
        )
        if judge_quote.priced and judge_quote.amount is not None and judge_quote.currency == "USD":
            total += judge_quote.amount
    return total


def resolve_api_key(provider: Provider, env: dict[str, str], override_env: str | None) -> str:
    if provider.env_key == "" and not override_env:
        return env.get("OLLAMA_API_KEY", provider.default_api_key) or provider.default_api_key
    name = override_env or provider.env_key
    if not name:
        return provider.default_api_key
    key = env.get(name, "")
    if not key:
        raise SpendRefused(
            f"missing environment variable {name} for {provider.id}. No request was sent."
        )
    return key


def replay_live(
    *,
    samples: tuple[tuple[str, LogRecord], ...],
    providers: tuple[Provider, ...],
    table: PriceTable,
    max_output_tokens: int,
    max_spend: float,
    timeout: float,
    judge: bool,
    opener: UrlOpener,
    eur_to_usd: float | None,
    env: dict[str, str],
    key_env_override: str | None,
) -> tuple[ReplayReply, ...]:
    """Send redacted prompts. Call confirm_spend before this. Stops before a call that would pass the cap."""

    replies: list[ReplayReply] = []
    spent = 0.0
    for provider in providers:
        key = resolve_api_key(provider, env, key_env_override)
        for _task, record in samples:
            reserve = _reserve_usd(table, provider, record, max_output_tokens, judge, eur_to_usd)
            if spent + reserve > max_spend + 1e-9:
                raise SpendRefused(
                    f"stopping before {record.id} on {provider.id}: "
                    f"spent {spent:.6f} plus worst case {reserve:.6f} exceeds --max-spend {max_spend:.6f}. "
                    f"{len(replies)} calls already finished."
                )
            reply, actual = _one_call(
                provider=provider,
                record=record,
                api_key=key,
                max_output_tokens=max_output_tokens,
                timeout=timeout,
                table=table,
                judge=judge,
                opener=opener,
                eur_to_usd=eur_to_usd,
            )
            spent += actual
            replies.append(reply)
            if spent > max_spend + 1e-9:
                raise SpendRefused(
                    f"stopping after {record.id}: actual spend {spent:.6f} passed "
                    f"--max-spend {max_spend:.6f}. Earlier calls in this batch were kept."
                )
    return tuple(replies)


def _reserve_usd(
    table: PriceTable,
    provider: Provider,
    record: LogRecord,
    max_output_tokens: int,
    judge: bool,
    eur_to_usd: float | None,
) -> float:
    if provider.billing == "self_hosted":
        return 0.0
    amount = estimate_call_usd(
        table,
        provider,
        record.prompt_tokens,
        max_output_tokens,
        judge=judge,
    )
    if provider.billing == "api_eur":
        if eur_to_usd is None:
            raise SpendRefused(
                f"{provider.id} is priced in EUR. Set eur_to_usd in pricing.yaml "
                "so the spend cap can be checked, or drop this provider from --live."
            )
        return (
            amount
            if amount
            else _eur_as_usd(
                table, provider, record.prompt_tokens, max_output_tokens, judge, eur_to_usd
            )
        )
    return amount


def _eur_as_usd(
    table: PriceTable,
    provider: Provider,
    prompt_tokens: int,
    max_output_tokens: int,
    judge: bool,
    eur_to_usd: float,
) -> float:
    completion = quote(
        table,
        provider.default_model,
        prompt_tokens,
        max_output_tokens,
        eu=False,
    )
    if not completion.priced or completion.amount is None:
        raise SpendRefused(f"cannot price {provider.default_model}: {completion.notes}")
    total = completion.amount
    if judge:
        judged = quote(
            table,
            provider.default_model,
            judge_prompt_token_estimate(),
            max_output_tokens,
            eu=False,
        )
        if judged.priced and judged.amount is not None:
            total += judged.amount
    return total * eur_to_usd


def _one_call(
    *,
    provider: Provider,
    record: LogRecord,
    api_key: str,
    max_output_tokens: int,
    timeout: float,
    table: PriceTable,
    judge: bool,
    opener: UrlOpener,
    eur_to_usd: float | None,
) -> tuple[ReplayReply, float]:
    messages = [{"role": message.role, "content": message.content} for message in record.messages]
    started = time.perf_counter()
    payload = _post_chat(
        provider=provider,
        api_key=api_key,
        model=provider.default_model,
        messages=messages,
        max_tokens=max_output_tokens,
        timeout=timeout,
        opener=opener,
    )
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    text, prompt_tokens, completion_tokens, estimated = _parse_completion(
        payload, record, max_output_tokens
    )
    redacted, _counts = redact_text(text)
    cost = quote(
        table,
        provider.default_model,
        prompt_tokens,
        completion_tokens,
        eu=provider.apply_eu_multiplier,
    )
    actual = _to_usd(cost, eur_to_usd) if provider.billing != "self_hosted" else 0.0
    judge_score: float | None = None
    if judge:
        graded, judge_cost = _run_judge(
            provider=provider,
            api_key=api_key,
            record=record,
            candidate=redacted,
            max_output_tokens=max_output_tokens,
            timeout=timeout,
            table=table,
            opener=opener,
        )
        judge_score = graded
        if judge_cost is not None:
            actual += _to_usd(judge_cost, eur_to_usd)
    reply = ReplayReply(
        request_id=record.id,
        provider_id=provider.id,
        model=provider.default_model,
        text=redacted,
        latency_ms=elapsed_ms,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        tokens_estimated=estimated,
        judge_score=judge_score,
        cost=cost,
    )
    return reply, actual


def _run_judge(
    *,
    provider: Provider,
    api_key: str,
    record: LogRecord,
    candidate: str,
    max_output_tokens: int,
    timeout: float,
    table: PriceTable,
    opener: UrlOpener,
) -> tuple[float | None, CostQuote | None]:
    payload = _post_chat(
        provider=provider,
        api_key=api_key,
        model=provider.default_model,
        messages=judge_messages(record.user_text(), record.response, candidate),
        max_tokens=max_output_tokens,
        timeout=timeout,
        opener=opener,
    )
    text, prompt_tokens, completion_tokens, _estimated = _parse_completion(
        payload, record, max_output_tokens
    )
    redacted, _counts = redact_text(text)
    cost = quote(
        table,
        provider.default_model,
        prompt_tokens,
        completion_tokens,
        eu=provider.apply_eu_multiplier,
    )
    return parse_judge_score(redacted), cost


def _post_chat(
    *,
    provider: Provider,
    api_key: str,
    model: str,
    messages: list[dict[str, str]],
    max_tokens: int,
    timeout: float,
    opener: UrlOpener,
) -> dict[str, object]:
    url = provider.base_url.rstrip("/") + "/chat/completions"
    body = json.dumps(
        {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": 0,
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        raw = opener(request, timeout)
    except LiveCallError:
        raise
    except OSError as exc:
        reason = getattr(exc, "reason", None)
        detail = reason if reason not in (None, "") else exc
        raise LiveCallError(f"request failed: {detail}") from exc
    try:
        decoded = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise LiveCallError(f"provider response from {url} is not UTF-8") from exc
    try:
        parsed = json.loads(decoded)
    except json.JSONDecodeError as exc:
        raise LiveCallError("provider returned non-JSON") from exc
    if not isinstance(parsed, dict):
        raise LiveCallError("provider JSON was not an object")
    return parsed


def _parse_completion(
    payload: dict[str, object],
    record: LogRecord,
    max_output_tokens: int,
) -> tuple[str, int, int, bool]:
    choices = payload.get("choices")
    text = ""
    if isinstance(choices, list) and choices:
        first = choices[0]
        if isinstance(first, dict):
            message = first.get("message")
            if isinstance(message, dict):
                content = message.get("content")
                if isinstance(content, str):
                    text = content
                elif isinstance(content, list):
                    parts: list[str] = []
                    for part in content:
                        if isinstance(part, dict) and isinstance(part.get("text"), str):
                            parts.append(str(part["text"]))
                    text = "".join(parts)
    usage = payload.get("usage")
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    if isinstance(usage, dict):
        prompt = usage.get("prompt_tokens")
        completion = usage.get("completion_tokens")
        if isinstance(prompt, int) and not isinstance(prompt, bool):
            prompt_tokens = prompt
        if isinstance(completion, int) and not isinstance(completion, bool):
            completion_tokens = completion
    estimated = prompt_tokens is None or completion_tokens is None
    if prompt_tokens is None:
        prompt_tokens = record.prompt_tokens
    if completion_tokens is None:
        completion_tokens = max_output_tokens
    return text, prompt_tokens, completion_tokens, estimated


def _to_usd(cost: CostQuote, eur_to_usd: float | None) -> float:
    if not cost.priced or cost.amount is None:
        return 0.0
    if cost.currency == "USD":
        return cost.amount
    if cost.currency == "EUR" and eur_to_usd is not None:
        return cost.amount * eur_to_usd
    return 0.0


def worst_case_usd(
    *,
    samples: tuple[LogRecord, ...],
    providers: tuple[Provider, ...],
    table: PriceTable,
    max_output_tokens: int,
    judge: bool,
    eur_to_usd: float | None,
) -> tuple[float, int]:
    total = 0.0
    calls = 0
    for provider in providers:
        for record in samples:
            calls += 1 + (1 if judge else 0)
            total += _reserve_usd(table, provider, record, max_output_tokens, judge, eur_to_usd)
    return total, calls
