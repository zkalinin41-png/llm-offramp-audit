import json
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from llm_offramp_audit.errors import LiveCallError, SpendRefused
from llm_offramp_audit.pipeline import AuditOptions, run_audit
from llm_offramp_audit.pricing import load_pricing, quote
from llm_offramp_audit.providers import get_provider
from llm_offramp_audit.replay import confirm_spend, estimate_call_usd


def _log(path: Path) -> None:
    path.write_text(
        "\n".join(
            json.dumps(
                {
                    "id": f"live-{index}",
                    "model": "gpt-4o",
                    "messages": [
                        {
                            "role": "user",
                            "content": "Classify the sentiment as one of: positive, negative, neutral. Fine.",
                        }
                    ],
                    "response": "positive",
                    "prompt_tokens": 1000,
                    "completion_tokens": 8,
                }
            )
            for index in range(4)
        )
        + "\n",
        encoding="utf-8",
    )


def _options(path: Path, **overrides: object) -> AuditOptions:
    values: dict[str, object] = {
        "demo": False,
        "input_path": path,
        "output_dir": path.parent / "out",
        "fmt": None,
        "live": True,
        "yes": True,
        "max_spend": 1.0,
        "providers": ("mistral-eu",),
        "sample_size": 4,
        "seed": 0,
        "max_output_tokens": 32,
        "judge": False,
        "pricing_path": None,
        "base_url": None,
        "api_key_env": None,
        "timeout": 5.0,
        "stdin_is_tty": False,
    }
    values.update(overrides)
    return AuditOptions(**values)  # type: ignore[arg-type]


def test_live_refuses_without_yes_on_a_pipe() -> None:
    with pytest.raises(SpendRefused, match="--yes"):
        confirm_spend(estimate=0.01, cap=1.0, calls=1, yes=False, stdin_is_tty=False)


def test_live_refuses_when_the_estimate_exceeds_the_cap() -> None:
    with pytest.raises(SpendRefused, match="exceeds"):
        confirm_spend(estimate=2.0, cap=1.0, calls=1, yes=True, stdin_is_tty=False)


def test_live_does_not_call_out_without_a_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = tmp_path / "logs.jsonl"
    _log(log)
    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
    called = {"n": 0}

    def opener(request: urllib.request.Request, timeout: float) -> bytes:
        del request, timeout
        called["n"] += 1
        raise AssertionError("network")

    with pytest.raises(SpendRefused, match="MISTRAL_API_KEY"):
        run_audit(_options(log), opener=opener)
    assert called["n"] == 0


def test_cap_stops_before_the_second_call(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    log = tmp_path / "logs.jsonl"
    _log(log)
    monkeypatch.setenv("MISTRAL_API_KEY", "test-key-not-real")
    calls: list[str] = []

    # The pre-call estimate uses max_tokens=1, so four calls fit under the cap.
    # The fake usage reports a huge completion, so the running total stops the rest.
    def opener(request: urllib.request.Request, timeout: float) -> bytes:
        del timeout
        body = json.loads(request.data.decode("utf-8")) if isinstance(request.data, bytes) else {}
        calls.append(str(body.get("messages")))
        payload = {
            "choices": [{"message": {"content": "positive"}}],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 100000},
        }
        return json.dumps(payload).encode("utf-8")

    with pytest.raises(SpendRefused, match="stopping"):
        run_audit(_options(log, max_spend=0.01, max_output_tokens=1), opener=opener)
    assert len(calls) == 1
    assert "Bearer test-key-not-real" not in calls[0]


def test_redacted_prompt_is_what_would_be_sent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = tmp_path / "logs.jsonl"
    log.write_text(
        "\n".join(
            json.dumps(
                {
                    "id": f"pii-{index}",
                    "model": "gpt-4o",
                    "messages": [
                        {
                            "role": "user",
                            "content": (
                                "Classify the sentiment as one of: positive, negative, neutral. "
                                "ada@example.com said the lid fits."
                            ),
                        }
                    ],
                    "response": "positive",
                    "prompt_tokens": 40,
                    "completion_tokens": 2,
                }
            )
            for index in range(3)
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("MISTRAL_API_KEY", "test-key-not-real")
    seen: list[str] = []

    def opener(request: urllib.request.Request, timeout: float) -> bytes:
        del timeout
        assert isinstance(request.data, bytes)
        raw = request.data.decode("utf-8")
        seen.append(raw)
        assert "ada@example.com" not in raw
        assert "[REDACTED_EMAIL]" in raw
        header = request.get_header("Authorization")
        assert header is not None and header.startswith("Bearer ")
        return json.dumps(
            {
                "choices": [{"message": {"content": "positive"}}],
                "usage": {"prompt_tokens": 40, "completion_tokens": 2},
            }
        ).encode("utf-8")

    report = run_audit(_options(log, max_spend=1.0, sample_size=3), opener=opener)
    assert seen
    assert report.redactions.emails == 3
    assert report.judge_ran is False


def test_cap_equality_sends_and_a_smaller_cap_sends_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = tmp_path / "logs.jsonl"
    _log(log)
    monkeypatch.setenv("MISTRAL_API_KEY", "test-key-not-real")
    table = load_pricing()
    one = estimate_call_usd(
        table, get_provider("mistral-eu"), prompt_tokens=1000, max_output_tokens=32, judge=False
    )
    calls: list[int] = []

    def opener(request: urllib.request.Request, timeout: float) -> bytes:
        del request, timeout
        calls.append(1)
        return json.dumps(
            {
                "choices": [{"message": {"content": "positive"}}],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 1},
            }
        ).encode("utf-8")

    with pytest.raises(SpendRefused, match="exceeds"):
        run_audit(_options(log, max_spend=one * 4 - 1e-6, sample_size=4), opener=opener)
    assert calls == []

    over = quote(table, "mistral-small-2603", 1000, 200, eu=True)
    assert over.amount is not None
    assert one < over.amount < one * 2

    def expensive(request: urllib.request.Request, timeout: float) -> bytes:
        del request, timeout
        calls.append(1)
        return json.dumps(
            {
                "choices": [{"message": {"content": "positive"}}],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 200},
            }
        ).encode("utf-8")

    calls.clear()
    with pytest.raises(SpendRefused, match="stopping before"):
        run_audit(
            _options(log, max_spend=one * 2, max_output_tokens=32, sample_size=2),
            opener=expensive,
        )
    assert len(calls) == 1

    calls.clear()
    report = run_audit(
        _options(log, max_spend=one * 4 + 1e-6, max_output_tokens=32, sample_size=4),
        opener=opener,
    )
    assert len(calls) == 4
    assert report.mode == "live"


def test_confirm_spend_allows_an_estimate_equal_to_the_cap() -> None:
    confirm_spend(estimate=1.0, cap=1.0, calls=1, yes=True, stdin_is_tty=False)
    with pytest.raises(SpendRefused, match="exceeds"):
        confirm_spend(estimate=1.0 + 1e-6, cap=1.0, calls=1, yes=True, stdin_is_tty=False)


def test_confirmation_eof_is_a_refusal() -> None:
    def prompter(_prompt: str) -> str:
        raise EOFError

    with pytest.raises(SpendRefused, match="confirmation"):
        confirm_spend(
            estimate=0.01,
            cap=1.0,
            calls=1,
            yes=False,
            stdin_is_tty=True,
            prompter=prompter,
        )


def test_network_failures_are_live_call_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = tmp_path / "logs.jsonl"
    _log(log)
    monkeypatch.setenv("MISTRAL_API_KEY", "test-key-not-real")

    def url_error(request: urllib.request.Request, timeout: float) -> bytes:
        del request, timeout
        raise urllib.error.URLError("name resolution failed")

    with pytest.raises(LiveCallError, match="name resolution failed"):
        run_audit(_options(log, sample_size=1), opener=url_error)

    def timed_out(request: urllib.request.Request, timeout: float) -> bytes:
        del request, timeout
        raise TimeoutError("timed out")

    with pytest.raises(LiveCallError, match="timed out"):
        run_audit(_options(log, sample_size=1), opener=timed_out)

    def reset(request: urllib.request.Request, timeout: float) -> bytes:
        del request, timeout
        raise ConnectionResetError("connection reset")

    with pytest.raises(LiveCallError, match="connection reset"):
        run_audit(_options(log, sample_size=1), opener=reset)

    def bad_bytes(request: urllib.request.Request, timeout: float) -> bytes:
        del request, timeout
        return b"\xff\xfe"

    with pytest.raises(LiveCallError, match="not UTF-8"):
        run_audit(_options(log, sample_size=1), opener=bad_bytes)

    def bad_json(request: urllib.request.Request, timeout: float) -> bytes:
        del request, timeout
        return b"not-json"

    with pytest.raises(LiveCallError, match="non-JSON"):
        run_audit(_options(log, sample_size=1), opener=bad_json)


def test_self_hosted_cap_of_zero_still_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = tmp_path / "logs.jsonl"
    _log(log)
    monkeypatch.delenv("OLLAMA_API_KEY", raising=False)
    calls: list[int] = []

    def opener(request: urllib.request.Request, timeout: float) -> bytes:
        del request, timeout
        calls.append(1)
        return json.dumps(
            {
                "choices": [{"message": {"content": "positive"}}],
                "usage": {"prompt_tokens": 8, "completion_tokens": 1},
            }
        ).encode("utf-8")

    report = run_audit(
        _options(log, providers=("ollama-local",), max_spend=0, sample_size=1),
        opener=opener,
    )
    assert calls
    assert report.mode == "live"
