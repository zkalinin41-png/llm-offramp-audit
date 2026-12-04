import json
import urllib.request
from pathlib import Path

import pytest

from llm_offramp_audit.errors import SpendRefused
from llm_offramp_audit.pipeline import AuditOptions, run_audit
from llm_offramp_audit.replay import confirm_spend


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
