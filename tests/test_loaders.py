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
