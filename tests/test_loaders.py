import json
from pathlib import Path

import pytest

from llm_offramp_audit.errors import LoadError
from llm_offramp_audit.loaders import load_path

_ROOT = Path(__file__).resolve().parents[1] / "examples"


def test_simple_jsonl_and_csv() -> None:
    simple = load_path(_ROOT / "sample.jsonl")
    assert simple.source_format == "simple"
    assert len(simple.records) == 2
    assert simple.records[0].model == "gpt-4o"
    assert simple.records[0].prompt_tokens == 40
    csv_rows = load_path(_ROOT / "sample.csv")
    assert csv_rows.source_format == "csv"
    assert csv_rows.records[1].response == "positive"
    assert csv_rows.records[1].messages[0].role == "user"


def test_openai_litellm_and_langfuse() -> None:
    pair = load_path(_ROOT / "openai_pair.jsonl")
    assert pair.source_format == "openai"
    assert pair.records[0].response == "18:00 UTC."
    assert pair.records[0].prompt_tokens == 24
    lite = load_path(_ROOT / "litellm.jsonl")
    assert lite.source_format == "litellm"
    assert "shipped the crate" in lite.records[0].response
    lang = load_path(_ROOT / "langfuse.jsonl")
    assert lang.source_format == "langfuse"
    assert lang.records[0].model == "gpt-4o-mini"
    assert lang.records[0].latency_ms == pytest.approx(400.0)
    assert lang.records[0].prompt_tokens == 90


def test_estimates_tokens_when_usage_is_missing(tmp_path: Path) -> None:
    path = tmp_path / "no-usage.jsonl"
    path.write_text(
        json.dumps(
            {
                "id": "n1",
                "model": "gpt-4o",
                "messages": [{"role": "user", "content": "Hello fixture"}],
                "response": "Hi",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    loaded = load_path(path)
    assert loaded.records[0].tokens_estimated is True
    assert loaded.records[0].prompt_tokens > 0


def test_skips_rows_without_a_response(tmp_path: Path) -> None:
    path = tmp_path / "partial.jsonl"
    path.write_text(
        "\n".join(
            [
                json.dumps(
                    {"id": "a", "model": "gpt-4o", "messages": [{"role": "user", "content": "Hi"}]}
                ),
                json.dumps(
                    {
                        "id": "b",
                        "model": "gpt-4o",
                        "messages": [{"role": "user", "content": "What time?"}],
                        "response": "18:00 UTC.",
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    loaded = load_path(path)
    assert loaded.skipped_no_response == 1
    assert [record.id for record in loaded.records] == ["b"]


def test_bad_json_names_the_line(tmp_path: Path) -> None:
    path = tmp_path / "bad.jsonl"
    path.write_text("{not json}\n", encoding="utf-8")
    with pytest.raises(LoadError, match="line 1"):
        load_path(path)


def test_empty_file_names_the_path(tmp_path: Path) -> None:
    path = tmp_path / "empty.jsonl"
    path.write_text("\n\n", encoding="utf-8")
    with pytest.raises(LoadError, match="empty"):
        load_path(path)


def test_directory_input_is_a_load_error(tmp_path: Path) -> None:
    with pytest.raises(LoadError, match="directory"):
        load_path(tmp_path)


def test_missing_model_names_the_line(tmp_path: Path) -> None:
    path = tmp_path / "no-model.jsonl"
    path.write_text(
        json.dumps(
            {
                "id": "x",
                "messages": [{"role": "user", "content": "Hi"}],
                "response": "ok",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    with pytest.raises(LoadError, match="missing model"):
        load_path(path)


def test_huge_line_is_rejected_before_parse(tmp_path: Path) -> None:
    path = tmp_path / "huge.jsonl"
    path.write_text("{" + ("x" * 1_000_001), encoding="utf-8")
    with pytest.raises(LoadError, match="character limit"):
        load_path(path)


def test_mixed_schemas_parse_per_row(tmp_path: Path) -> None:
    path = tmp_path / "mixed.jsonl"
    simple = {
        "id": "s1",
        "model": "gpt-4o",
        "messages": [{"role": "user", "content": "What time?"}],
        "response": "18:00 UTC.",
    }
    langfuse = {
        "id": "lf-2",
        "type": "GENERATION",
        "model": "gpt-4o-mini",
        "input": [{"role": "user", "content": "Say hi"}],
        "output": "hi",
        "usage": {"input": 4, "output": 1},
    }
    path.write_text(json.dumps(simple) + "\n" + json.dumps(langfuse) + "\n", encoding="utf-8")
    loaded = load_path(path)
    assert loaded.source_format == "mixed"
    assert [record.id for record in loaded.records] == ["s1", "lf-2"]
    assert loaded.records[0].source_format == "simple"
    assert loaded.records[1].source_format == "langfuse"
    assert any("mixed log schemas" in warning for warning in loaded.warnings)


def test_json_array_of_langfuse_objects(tmp_path: Path) -> None:
    path = tmp_path / "export.json"
    payload = [
        {
            "id": "lf-a",
            "type": "GENERATION",
            "model": "gpt-4o-mini",
            "input": "Hello fixture",
            "output": "Hi",
            "usage": {"promptTokens": 3, "completionTokens": 1},
        }
    ]
    path.write_text(json.dumps(payload), encoding="utf-8")
    loaded = load_path(path)
    assert loaded.source_format == "langfuse"
    assert loaded.records[0].response == "Hi"
    assert any("JSON array" in warning for warning in loaded.warnings)


def test_openai_batch_joins_on_custom_id() -> None:
    loaded = load_path(
        _ROOT / "openai_batch_output.jsonl",
        requests_path=_ROOT / "openai_batch_input.jsonl",
    )
    assert loaded.source_format == "openai-batch"
    assert len(loaded.records) == 1
    assert loaded.records[0].id == "batch-1"
    assert loaded.records[0].model == "gpt-4o-mini"
    assert loaded.records[0].response == "positive"
    assert loaded.records[0].prompt_tokens == 28
    assert loaded.skipped_no_response == 1


def test_openai_batch_without_requests_names_the_file(tmp_path: Path) -> None:
    path = tmp_path / "out.jsonl"
    path.write_text(
        (_ROOT / "openai_batch_output.jsonl").read_text(encoding="utf-8"), encoding="utf-8"
    )
    with pytest.raises(LoadError, match="--requests"):
        load_path(path)


def test_cp1252_fallback_names_the_file(tmp_path: Path) -> None:
    path = tmp_path / "latin.jsonl"
    line = (
        '{"id":"c1","model":"gpt-4o","messages":[{"role":"user","content":"caf\u00e9"}],'
        '"response":"ok"}\n'
    )
    path.write_bytes(line.encode("cp1252"))
    loaded = load_path(path)
    assert "café" in loaded.records[0].user_text()
    assert any("cp1252" in warning and path.name in warning for warning in loaded.warnings)
    with pytest.raises(LoadError, match=path.name):
        load_path(path, encoding="utf-8")


def test_unknown_encoding_is_a_load_error(tmp_path: Path) -> None:
    path = tmp_path / "ok.jsonl"
    path.write_text('{"id":"a","model":"gpt-4o","response":"x","prompt":"y"}\n', encoding="utf-8")
    with pytest.raises(LoadError, match="unknown encoding"):
        load_path(path, encoding="not-a-codec")
