import json
from pathlib import Path

import pytest

from llm_offramp_audit.cli import main
from llm_offramp_audit.errors import LoadError
from llm_offramp_audit.report_diff import load_report


def _report(path: Path, *, action: str, difference: float) -> None:
    payload = {
        "schema_version": 1,
        "tool_version": "0.2.0",
        "mode": "dry_run",
        "synthetic": False,
        "generated_at": "2026-12-05T00:00:00Z",
        "pricing_retrieved": "2026-12-05",
        "groups": [
            {
                "task": "extraction",
                "action": action,
                "chosen_model": "mistral-small-2603" if action == "move" else None,
                "chosen_provider": "mistral-eu" if action == "move" else None,
            }
        ],
        "totals": {
            "requests": 4,
            "priced_requests": 4,
            "unpriced_requests": 0,
            "per_1k_before_usd": 2.0,
            "per_1k_after_usd": 2.0 - difference,
            "per_1k_difference_usd": difference,
            "observed_before_usd": 0.01,
            "observed_after_usd": 0.01,
            "moved_tasks": ["extraction"] if action == "move" else [],
        },
    }
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_diff_writes_html_and_markdown(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    before = tmp_path / "before.json"
    after = tmp_path / "after.json"
    _report(before, action="keep", difference=0.0)
    _report(after, action="move", difference=0.4)
    out = tmp_path / "diff-out"
    code = main(["diff", str(before), str(after), "-o", str(out)])
    captured = capsys.readouterr()
    assert code == 0
    assert "Traceback" not in captured.err
    html = (out / "diff.html").read_text(encoding="utf-8")
    markdown = (out / "diff.md").read_text(encoding="utf-8")
    assert "keep" in html and "move" in html
    assert "changed" in html
    assert "$0.40" in markdown or "0.40" in markdown
    assert "mistral-small-2603" in markdown


def test_identical_reports_say_nothing_changed(tmp_path: Path) -> None:
    first = tmp_path / "a" / "report.json"
    second = tmp_path / "b" / "report.json"
    first.parent.mkdir()
    second.parent.mkdir()
    assert main(["--demo", "-o", str(first.parent)]) == 0
    assert main(["--demo", "-o", str(second.parent)]) == 0
    out = tmp_path / "same"
    assert main(["diff", str(first), str(second), "-o", str(out)]) == 0
    html = (out / "diff.html").read_text(encoding="utf-8")
    assert "No task action or chosen model changed." in html


def test_bad_report_json_names_the_file(tmp_path: Path) -> None:
    path = tmp_path / "nope.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(LoadError, match=path.name):
        load_report(path)
