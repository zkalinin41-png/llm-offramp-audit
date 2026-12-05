from pathlib import Path

import pytest

from llm_offramp_audit.errors import LoadError
from llm_offramp_audit.pricing import load_pricing, quote


def test_table_has_sources_and_a_retrieved_date() -> None:
    table = load_pricing()
    assert table.retrieved == "2026-12-05"
    assert table.eur_to_usd is None
    assert "not a quote" in table.disclaimer.lower() or "not a quote" in table.disclaimer
    for model in table.models.values():
        assert model.source.startswith("https://")
        assert model.input_per_million >= 0
        assert model.output_per_million >= 0


def test_gpt4o_and_mistral_eu_multiplier() -> None:
    table = load_pricing()
    original = quote(table, "gpt-4o", 1000, 1000)
    assert original.priced is True
    assert original.amount == (1000 * 2.50 + 1000 * 10.00) / 1_000_000
    regional = quote(table, "mistral-small-2603", 1_000_000, 0, eu=True)
    base = quote(table, "mistral-small-2603", 1_000_000, 0, eu=False)
    assert base.amount == 0.15
    assert regional.amount is not None and base.amount is not None
    assert abs(regional.amount - base.amount * 1.1) < 1e-9


def test_rows_checked_on_2026_12_05() -> None:
    table = load_pricing()
    large = table.models["mistral-large-4-0"]
    assert large.input_per_million == 0.70
    assert large.output_per_million == 2.10
    assert large.eu_multiplier == 1.1
    assert large.source == "https://docs.mistral.ai/inference/pricing"
    assert table.models["mistral-large-latest"].input_per_million == 0.70
    llama = table.models["llama-3.3-70b-instruct"]
    assert llama.currency == "EUR"
    assert llama.input_per_million == 0.90
    assert llama.output_per_million == 0.90
    oss = table.models["gpt-oss-120b"]
    assert oss.input_per_million == 0.15
    assert oss.output_per_million == 0.60
    assert "2026-12-04" in table.models["gpt-4o"].notes
    assert "Not re-checked" in table.models["gpt-4o"].notes


def test_bad_pricing_file_is_a_load_error(tmp_path: Path) -> None:
    broken = tmp_path / "pricing.yaml"
    broken.write_text("retrieved: [\n", encoding="utf-8")
    with pytest.raises(LoadError, match="not valid YAML"):
        load_pricing(broken)
    raw = tmp_path / "latin.yaml"
    raw.write_bytes("retrieved: caf\xe9\n".encode("cp1252"))
    with pytest.raises(LoadError, match=raw.name):
        load_pricing(raw)


def test_unknown_model_is_unpriced() -> None:
    quote_result = quote(load_pricing(), "not-a-real-model", 10, 10)
    assert quote_result.priced is False
    assert quote_result.amount is None
