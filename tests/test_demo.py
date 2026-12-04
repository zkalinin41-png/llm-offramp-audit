import json
from pathlib import Path

from llm_offramp_audit.cli import main
from llm_offramp_audit.demo_source import build_logs_jsonl, build_replays
from llm_offramp_audit.pipeline import AuditOptions, run_audit

_DATA = Path(__file__).resolve().parents[1] / "src" / "llm_offramp_audit" / "data" / "demo"


def test_committed_cassette_matches_the_authoring_source() -> None:
    assert (_DATA / "logs.jsonl").read_text(encoding="utf-8") == build_logs_jsonl()
    payload = json.loads((_DATA / "replays.json").read_text(encoding="utf-8"))
    assert payload["synthetic"] is True
    assert payload["replies"] == build_replays()


def test_demo_actions_and_savings_are_conservative() -> None:
    report = run_audit(
        AuditOptions(
            demo=True,
            input_path=None,
            output_dir=Path("offramp-report"),
            fmt=None,
            live=False,
            yes=False,
            max_spend=None,
            providers=(),
            sample_size=5,
            seed=0,
            max_output_tokens=256,
            judge=False,
            pricing_path=None,
            base_url=None,
            api_key_env=None,
            timeout=30.0,
        )
    )
    actions = {group.task: group.action for group in report.groups}
    assert actions == {
        "extraction": "move",
        "classification": "move",
        "short_qa": "move",
        "summarization": "review",
        "code": "keep",
        "long_reasoning": "keep",
    }
    assert report.synthetic is True
    assert report.judge_ran is False
    assert report.totals.per_1k_before_usd is not None
    assert report.totals.per_1k_after_usd is not None
    assert report.totals.per_1k_difference_usd is not None
    assert report.totals.per_1k_after_usd < report.totals.per_1k_before_usd
    moved = {group.task for group in report.groups if group.action == "move"}
    assert moved == {"extraction", "classification", "short_qa"}
    for group in report.groups:
        if group.action == "move":
            assert group.chosen_provider == "mistral-eu"
        local = next(
            candidate for candidate in group.candidates if candidate.provider_id == "ollama-local"
        )
        assert local.cost_per_1k is None
    # Self-hosted rows must not be what the headline difference is based on.
    assert report.totals.moved_tasks == ("extraction", "classification", "short_qa")


def test_demo_cli_writes_the_full_bundle(tmp_path: Path) -> None:
    code = main(["--demo", "-o", str(tmp_path)])
    assert code == 0
    html = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert "SYNTHETIC" in html
    assert "not a benchmark" in html.lower() or "Not a benchmark" in html
    assert "api.eu.mistral.ai" in html
    assert "api.scaleway.ai" in html
    assert "eu.openrouter.ai" in html
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert report["synthetic"] is True
    assert report["schema_version"] == 1
    policy = (tmp_path / "routing-policy.yaml").read_text(encoding="utf-8")
    assert "mistral-eu" in policy
    assert "https://api.eu.mistral.ai/v1" in policy
    litellm = (tmp_path / "litellm.config.yaml").read_text(encoding="utf-8")
    assert "offramp-extraction" in litellm
    assert "os.environ/MISTRAL_API_KEY" in litellm
    snippet = (tmp_path / "openrouter-models.yaml").read_text(encoding="utf-8")
    assert "<openrouter-model-slug>" in snippet
    assert "data_collection: deny" in snippet
    assert "not a residency guarantee" in snippet.lower() or "not an EU residency" in snippet
    redacted = (tmp_path / "redacted.jsonl").read_text(encoding="utf-8")
    assert "ada@example.com" not in redacted
    assert "sk-proj-" not in redacted
    assert "+1-202-555-0147" not in redacted
    assert "[REDACTED_EMAIL]" in redacted


def test_dry_run_claims_no_savings(tmp_path: Path) -> None:
    log = tmp_path / "logs.jsonl"
    log.write_text((_DATA / "logs.jsonl").read_text(encoding="utf-8"), encoding="utf-8")
    out = tmp_path / "dry"
    code = main(["--input", str(log), "-o", str(out), "--provider", "mistral-eu"])
    assert code == 0
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["mode"] == "dry_run"
    assert (
        report["totals"]["per_1k_difference_usd"] == 0
        or report["totals"]["per_1k_difference_usd"] == 0.0
    )
    assert all(group["action"] == "not_scored" for group in report["groups"])
