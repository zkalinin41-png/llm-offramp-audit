"""Editable list-price table. Numbers come from pricing.yaml, never from the network."""

from __future__ import annotations

from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from typing import Any, cast

import yaml

from llm_offramp_audit.errors import LoadError


@dataclass(frozen=True)
class ModelPrice:
    model: str
    provider: str
    currency: str
    input_per_million: float
    output_per_million: float
    source: str
    notes: str
    eu_multiplier: float | None = None
    regional_source: str | None = None


@dataclass(frozen=True)
class PriceTable:
    retrieved: str
    disclaimer: str
    eur_to_usd: float | None
    models: dict[str, ModelPrice]


@dataclass(frozen=True)
class CostQuote:
    amount: float | None
    currency: str
    priced: bool
    notes: str


def default_pricing_path() -> Path:
    resource = files("llm_offramp_audit.data").joinpath("pricing.yaml")
    return Path(str(resource))


def load_pricing(path: Path | None = None) -> PriceTable:
    pricing_path = path if path is not None else default_pricing_path()
    try:
        raw_text = pricing_path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise LoadError(
            f"cannot decode pricing table {pricing_path} as UTF-8 "
            f"({exc.reason} at byte {exc.start})"
        ) from exc
    except OSError as exc:
        raise LoadError(f"cannot read pricing table {pricing_path}: {exc.strerror or exc}") from exc
    try:
        loaded = yaml.safe_load(raw_text)
    except yaml.YAMLError as exc:
        raise LoadError(f"pricing table {pricing_path} is not valid YAML: {exc}") from exc
    if not isinstance(loaded, dict):
        raise LoadError(f"pricing table {pricing_path} must be a mapping")
    data = cast(dict[str, Any], loaded)
    retrieved = data.get("retrieved")
    disclaimer = data.get("disclaimer")
    if not isinstance(retrieved, str) or not retrieved:
        raise LoadError("pricing table is missing retrieved")
    if not isinstance(disclaimer, str) or not disclaimer.strip():
        raise LoadError("pricing table is missing disclaimer")
    eur_to_usd = _optional_rate(data.get("eur_to_usd"))
    models_raw = data.get("models")
    if not isinstance(models_raw, dict) or not models_raw:
        raise LoadError("pricing table has no models")
    models: dict[str, ModelPrice] = {}
    for name, item in models_raw.items():
        if not isinstance(name, str) or not isinstance(item, dict):
            raise LoadError(f"bad pricing row for {name!r}")
        row = cast(dict[str, Any], item)
        models[name] = _model_price(name, row)
    return PriceTable(
        retrieved=retrieved,
        disclaimer=" ".join(disclaimer.split()),
        eur_to_usd=eur_to_usd,
        models=models,
    )


def quote(
    table: PriceTable,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    *,
    eu: bool = False,
) -> CostQuote:
    price = table.models.get(model)
    if price is None:
        return CostQuote(
            amount=None,
            currency="USD",
            priced=False,
            notes=f"no list price for {model!r} in the pricing table",
        )
    multiplier = 1.0
    note = price.notes
    if eu:
        if price.eu_multiplier is None:
            return CostQuote(
                amount=None,
                currency=price.currency,
                priced=False,
                notes=f"{model} has no EU multiplier in the pricing table",
            )
        multiplier = price.eu_multiplier
        note = f"{note} EU multiplier {multiplier:g} applied."
    amount = (
        (prompt_tokens * price.input_per_million + completion_tokens * price.output_per_million)
        * multiplier
        / 1_000_000
    )
    return CostQuote(amount=amount, currency=price.currency, priced=True, notes=note)


def per_thousand(amount_per_request: float) -> float:
    return amount_per_request * 1000.0


def format_money(amount: float | None, currency: str) -> str:
    if amount is None:
        return "n/a"
    sign = "-" if amount < 0 else ""
    value = abs(amount)
    if currency == "USD":
        prefix = "$"
    elif currency == "EUR":
        prefix = "EUR "
    else:
        prefix = f"{currency} "
    if value >= 1:
        body = f"{value:,.2f}"
    else:
        body = f"{value:.4f}"
    return sign + prefix + body


def _model_price(name: str, row: dict[str, Any]) -> ModelPrice:
    try:
        provider = _str_field(row, "provider")
        currency = _str_field(row, "currency")
        source = _str_field(row, "source")
        notes = _str_field(row, "notes")
        input_price = _float_field(row, "input_per_million")
        output_price = _float_field(row, "output_per_million")
    except (KeyError, TypeError, ValueError) as exc:
        raise LoadError(f"pricing row {name} is incomplete: {exc}") from exc
    eu_multiplier: float | None = None
    if row.get("eu_multiplier") is not None:
        eu_multiplier = _float_field(row, "eu_multiplier")
    regional = row.get("regional_source")
    regional_source = regional if isinstance(regional, str) else None
    return ModelPrice(
        model=name,
        provider=provider,
        currency=currency,
        input_per_million=input_price,
        output_per_million=output_price,
        source=source,
        notes=" ".join(notes.split()),
        eu_multiplier=eu_multiplier,
        regional_source=regional_source,
    )


def _str_field(row: dict[str, Any], key: str) -> str:
    value = row[key]
    if not isinstance(value, str) or not value.strip():
        raise TypeError(key)
    return value


def _float_field(row: dict[str, Any], key: str) -> float:
    value = row[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(key)
    return float(value)


def _optional_rate(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LoadError("eur_to_usd must be a number or null")
    rate = float(value)
    if rate <= 0:
        raise LoadError("eur_to_usd must be positive when set")
    return rate
