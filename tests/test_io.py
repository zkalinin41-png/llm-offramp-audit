import json
from pathlib import Path

import pytest

from llm_offramp_audit.cli import main


def _log(path: Path) -> None:
    path.write_text(
        json.dumps(
            {
                "id": "io-1",
                "model": "gpt-4o",
                "messages": [{"role": "user", "content": "Say hi"}],
                "response": "hi",
            }
        )
        + "\n",
        encoding="utf-8",
    )


def test_non_utf8_cli_does_not_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "latin.jsonl"
    line = (
        '{"id":"c1","model":"gpt-4o","messages":[{"role":"user","content":"caf\u00e9"}],'
        '"response":"ok"}\n'
    )
    path.write_bytes(line.encode("cp1252"))
    out = tmp_path / "out"
    code = main(["--input", str(path), "-o", str(out)])
    captured = capsys.readouterr()
    assert code == 0
    assert "Traceback" not in captured.err
    assert "cp1252" in captured.err
    assert path.name in captured.err
    forced = main(["--input", str(path), "--encoding", "utf-8", "-o", str(out)])
    forced_err = capsys.readouterr().err
    assert forced == 2
    assert "Traceback" not in forced_err
    assert path.name in forced_err


def test_output_file_is_a_clean_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    blocked = tmp_path / "not-a-directory"
    blocked.write_text("x", encoding="utf-8")
    code = main(["--demo", "-o", str(blocked)])
    err = capsys.readouterr().err
    assert code == 1
    assert "Traceback" not in err
    assert "not a directory" in err
    assert blocked.name in err


def test_unwritable_parent_is_a_clean_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parent = tmp_path / "file-not-dir"
    parent.write_text("x", encoding="utf-8")
    code = main(["--demo", "-o", str(parent / "out")])
    err = capsys.readouterr().err
    assert code == 1
    assert "Traceback" not in err
    assert parent.name in err


def test_permission_error_on_write_is_clean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def boom(self: Path, *args: object, **kwargs: object) -> int:
        del self, args, kwargs
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(Path, "write_text", boom)
    out = tmp_path / "out"
    code = main(["--demo", "-o", str(out)])
    err = capsys.readouterr().err
    assert code == 1
    assert "Traceback" not in err
    assert "Permission denied" in err
    assert out.name in err


def test_cli_rejects_empty_and_malformed_logs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    empty = tmp_path / "empty.jsonl"
    empty.write_text("", encoding="utf-8")
    code = main(["--input", str(empty), "-o", str(tmp_path / "out")])
    err = capsys.readouterr().err
    assert code == 2
    assert "Traceback" not in err
    assert "empty" in err
    assert empty.name in err

    broken = tmp_path / "broken.jsonl"
    broken.write_text("{not json}\n", encoding="utf-8")
    code = main(["--input", str(broken), "-o", str(tmp_path / "out2")])
    err = capsys.readouterr().err
    assert code == 2
    assert "Traceback" not in err
    assert "line 1" in err
    assert broken.name in err


def test_negative_spend_cap_is_a_clean_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    log = tmp_path / "logs.jsonl"
    _log(log)
    code = main(
        [
            "--input",
            str(log),
            "--live",
            "--provider",
            "mistral-eu",
            "--max-spend",
            "-1",
            "--yes",
            "-o",
            str(tmp_path / "out"),
        ]
    )
    err = capsys.readouterr().err
    assert code == 1
    assert "Traceback" not in err
    assert "--max-spend" in err
