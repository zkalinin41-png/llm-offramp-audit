from llm_offramp_audit.pricing import load_pricing, quote


def test_table_has_sources_and_a_retrieved_date() -> None:
    table = load_pricing()
    assert table.retrieved == "2026-12-04"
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


def test_unknown_model_is_unpriced() -> None:
    quote_result = quote(load_pricing(), "not-a-real-model", 10, 10)
    assert quote_result.priced is False
    assert quote_result.amount is None
