# Contributing

Thanks for looking. This is a small offline audit tool. Changes should keep the default path free of network calls.

## Setup

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Python 3.11 or 3.12.

## Checks

```bash
make check
```

That runs ruff, `mypy --strict` on `src/llm_offramp_audit`, and pytest. Tests are offline. Do not add a test that calls a paid API or a live endpoint.

## Demo fixtures

The synthetic log and the authored replies live in `src/llm_offramp_audit/data/demo/`. The authoring source is `demo_source.py`. After you change it, regenerate and commit both files:

```bash
python -m llm_offramp_audit.demo_source
```

Replies in that cassette are fixtures. Do not replace them with output from a live model and then describe the report as a benchmark.

## Pricing

`src/llm_offramp_audit/data/pricing.yaml` is an editable estimate. If you change a number, update `retrieved`, keep the source URL, and say so in the pull request. Do not invent a price.

## Secrets

Do not commit API keys, `.env` files, or real prompt logs. The redactor is a helper, not a reason to commit customer data.

## Reports

Keep the long dash character (U+2014) out of the repo. Use a period, a comma, a colon, or a hyphen.
