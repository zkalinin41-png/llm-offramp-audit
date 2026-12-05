# llm-offramp-audit

Point it at a sample of prompt and response logs. It scores which requests could move from a frontier model to a cheaper open model you can run in the EU, estimates the list-price difference, and writes a router config you can edit. It is an offline audit, not a gateway.

[![CI](https://github.com/zkalinin41-png/llm-offramp-audit/actions/workflows/ci.yml/badge.svg)](https://github.com/zkalinin41-png/llm-offramp-audit/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

![Synthetic demo report](docs/demo-report.png)

Synthetic demo. The dollars in that screenshot are list prices from `pricing.yaml` (retrieved 2026-12-04) times the fixture's token counts. They are not a measured customer saving and not a model benchmark. Re-run `--demo` to reproduce them.

![Synthetic demo terminal](docs/demo-terminal.gif)

The same run, as text: [docs/demo-terminal.svg](docs/demo-terminal.svg).

## Quickstart

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e .
llm-offramp-audit --demo -o offramp-report
```

Open `offramp-report/report.html`. Nothing in that command calls a model provider.

## What you get

| File | What it is |
| --- | --- |
| `report.html` | The reading: list-price difference, what to move, scores, residency notes |
| `report.md` | The same report in Markdown |
| `report.json` | The same report, including per-reply checks |
| `routing-policy.yaml` | A task to model map your app can read. It does not classify prompts |
| `litellm.config.yaml` | A LiteLLM proxy `model_list` for the routes the sample cleared |
| `openrouter-models.yaml` | A model-list snippet. The slug is a placeholder you must fill in |
| `redacted.jsonl` | The log after the pattern pass, so you can see what a live replay would send |

## How it works

```mermaid
flowchart TD
  logs[JSONL or CSV logs] --> redact[Redact emails, phones, and key-shaped strings]
  redact --> group[Label a task with keyword rules]
  group --> sample[Hash-sample N replies per task]
  sample --> mode{Mode}
  mode -->|demo| cassette[Authored fixture replies]
  mode -->|dry-run, the default| none[No replay]
  mode -->|live, after a cap and a confirmation| http[OpenAI-compatible endpoint]
  cassette --> score[Deterministic score]
  none --> price[List price only]
  http --> score
  group --> price
  score --> report[HTML, Markdown, JSON]
  price --> report
  report --> configs[Routing YAML, LiteLLM config, OpenRouter snippet]
```

Task labels are keyword rules: extraction, classification, summarization, short QA, code, long reasoning, or other. A local hashing embedding is a second opinion. It is recorded when it disagrees, and it does not override the keyword label. There is no downloaded embedding model.

The sample is a stable hash of the request id, not a random draw and not a probability sample. The report says how many replies were scored and labels that confidence `insufficient`, `low`, `moderate`, or `larger_sample_still_a_snapshot`. None of those words means the result is proven.

## Input

One JSON object per line:

```json
{"id":"req-1","model":"gpt-4o","messages":[{"role":"user","content":"Extract JSON with keys invoice_id and total_eur."}],"response":"{\"invoice_id\":\"SYN-1\",\"total_eur\":10}","prompt_tokens":80,"completion_tokens":20,"latency_ms":400}
```

`prompt_tokens` and `completion_tokens` are optional. Missing counts are estimated at about 4 characters per token and flagged. CSV needs a header with `model`, `response`, and `prompt` or `user`.

`--format auto` also reads:

- an OpenAI-style pair: `request.messages` plus `response.choices`
- an OpenAI Batch output file: `custom_id` plus `response.body`. Pass the batch input file with `--requests` so prompts can be joined on `custom_id`. Rows with `error` set, or a status of 400 or higher, are skipped. The shape is the [Batch API](https://developers.openai.com/api/docs/guides/batch) JSONL.
- a LiteLLM spend row with `messages` and `response.choices`
- a Langfuse generation with `input`, `output`, and `usage` (`latency` is treated as seconds)
- a JSON array of those objects, which is how some Langfuse exports are saved
- a file that mixes those shapes. Each row is parsed on its own, and the report run warns that the schemas were mixed

Examples live in `examples/`, including `openai_batch_input.jsonl` and `openai_batch_output.jsonl`. Rows with no stored response are skipped and counted. They cannot be scored.

Logs are read as UTF-8. A UTF-8 or UTF-16 byte-order mark is honored. A UTF-16 LE file without a mark is detected when the ASCII bytes are followed by NULs. If the bytes are not UTF-8, they are read as cp1252 and a warning names the file and the byte offset. `--encoding` forces one codec. If that codec cannot decode the file, the error names the file and the offset. A line longer than 1,000,000 characters is rejected.

```bash
llm-offramp-audit --input batch_output.jsonl --requests batch_input.jsonl -o offramp-report
```

## Demo, dry-run, live

`--demo` is the default thing to run first. It loads a synthetic log of 24 fixture requests and a cassette of authored replies. The cassette is not output from Mistral, Scaleway, Ollama, or vLLM. The report says so in the banner. No socket is opened.

A real file without `--live` is a dry run: redact, label, and price. Quality is not measured, and the list-price difference is zero because nothing has cleared a quality bar.

`--live` is the only path that sends data. It requires all of:

- `--provider` (repeatable): `mistral-eu`, `scaleway-paris`, `ollama-local`, `hetzner-vllm`
- `--max-spend` in USD, checked before every call
- `--yes`, or an interactive confirmation if stdin is a terminal. The word to type is `replay`

The tool prints a worst-case estimate from `pricing.yaml` and `--max-output-tokens` before the first call. If the estimate is over the cap, it sends nothing. If a later call would pass the cap, it stops. `--judge` adds a second call per reply and is advisory: it cannot change move or keep.

```bash
export MISTRAL_API_KEY="paste-your-key-here"
llm-offramp-audit --input logs.jsonl --live --provider mistral-eu \
  --sample-size 5 --max-output-tokens 256 --max-spend 0.50 --yes \
  -o offramp-report
```

Read `redacted.jsonl` before you do that. The redactor is a pattern pass for common emails, phone numbers, and key-shaped strings. It is not anonymization and not a legal basis for sending a log anywhere.

## Compare two reports

```bash
llm-offramp-audit diff offramp-a/report.json offramp-b/report.json -o offramp-diff
```

This writes `diff.html` and `diff.md`. It compares the list-price totals and the per-task action stored in the two report files. It does not re-score the logs and it does not call a provider.

## EU endpoints

These are the four candidates the report documents. Residency follows the provider page linked here, retrieved while this README was written. It is not legal advice. Accounts, API keys, and billing can sit outside the region that runs inference.

| Id | Endpoint | What the provider docs say |
| --- | --- | --- |
| `mistral-eu` | `https://api.eu.mistral.ai/v1` | [Regional inference](https://docs.mistral.ai/inference/regional-inference): EU endpoint runs inference in EU and EFTA data centers, at 1.1x list price. Control-plane data may still be processed outside that region. Not every global feature is on the regional endpoint. Default model id in this tool: `mistral-small-2603`. Price row: [Mistral pricing](https://docs.mistral.ai/inference/pricing), Mistral Small 4 at $0.15 / $0.60 per million tokens, checked 2026-12-05 (unchanged from 2026-12-04). |
| `scaleway-paris` | `https://api.scaleway.ai/v1` | [Generative APIs FAQ](https://www.scaleway.com/en/docs/generative-apis/faq/): serverless models are hosted in Paris, and `api.scaleway.ai` stays in Europe. Dedicated Deployment is what they recommend when processing must stay in one region. [Privacy note](https://www.scaleway.com/en/docs/generative-apis/reference-content/data-privacy/): prompt content is not kept by default, with a documented exception for abuse and rare server errors. Prices are in euros on the [pricing page](https://www.scaleway.com/en/pricing/model-as-a-service/). This tool does not convert them unless you set `eur_to_usd` in `pricing.yaml`. |
| `ollama-local` | `http://127.0.0.1:11434/v1` | [Ollama's OpenAI-compatible local API](https://docs.ollama.com/api/openai-compatibility). Residency is the machine you run. Ollama also documents a hosted API at `https://ollama.com/v1`. This entry does not use it. A zero API price is not a saving: power and hardware are not in the price table. |
| `hetzner-vllm` | `http://127.0.0.1:8000/v1` | A generic [vLLM OpenAI-compatible server](https://docs.vllm.ai/en/latest/serving/openai_compatible_server/). Hetzner Cloud does not publish a token-priced LLM API in the docs this tool cites. Pass `--base-url` with the host you started. [Hetzner locations](https://docs.hetzner.com/cloud/general/locations/) include Falkenstein, Nuremberg, and Helsinki in `eu-central`, plus US and Singapore sites that are not an EU choice. Check the model license before you serve weights. |

`pricing.yaml` also prices Mistral Large 4, checked on the same page on 2026-12-05: input $0.70 and output $2.10 per million tokens, ids `mistral-large-4-0`, `mistral-large-4`, and `mistral-large-latest` ([model selection](https://docs.mistral.ai/inference/model-selection)). Those rows price a log that already used that id. They are not extra replay targets, and a regional endpoint does not host every model. Two more Scaleway serverless ids from the [pricing page](https://www.scaleway.com/en/pricing/model-as-a-service/), checked 2026-12-05, are in the same file: `llama-3.3-70b-instruct` at EUR 0.90 / 0.90 per million tokens, and `gpt-oss-120b` at EUR 0.15 / 0.60. The Scaleway batch discount is not applied. OpenAI rows were copied on 2026-12-04 and were not re-checked.

OpenRouter is a separate case. [In-region routing](https://openrouter.ai/docs/guides/features/in-region-routing) on `eu.openrouter.ai` is a Business and Enterprise feature, fails closed, and does not include the [Auto Router](https://openrouter.ai/docs/guides/routing/routers/auto-router) (`openrouter/auto`). The exported snippet sets `provider.data_collection` to `deny`, which is [their provider-routing field](https://openrouter.ai/docs/guides/routing/provider-selection) for skipping providers that store prompts. It is not a residency guarantee. For Mistral's or Scaleway's own statement, call their endpoint.

```bash
# Scaleway. Set eur_to_usd in pricing.yaml first, or the USD cap cannot be checked.
export SCW_SECRET_KEY="paste-your-key-here"
llm-offramp-audit --input logs.jsonl --live --provider scaleway-paris \
  --max-spend 1 --yes -o offramp-report

# Ollama on this machine. The local server ignores the key. The cap can be 0
# because the API list price is 0. Compute is still not free.
llm-offramp-audit --input logs.jsonl --live --provider ollama-local \
  --max-spend 0 --yes -o offramp-report

# vLLM on a VM. Replace the host.
llm-offramp-audit --input logs.jsonl --live --provider hetzner-vllm \
  --base-url http://10.0.0.8:8000/v1 --api-key-env VLLM_API_KEY \
  --max-spend 0 --yes -o offramp-report
```

## How this differs from a router

Those products sit on the request path, or they are the client you call for each prompt. This tool runs once on a log you already have, then stops. It does not claim their benchmark numbers.

| | This tool | [RouteLLM](https://github.com/lm-sys/RouteLLM) | [Not Diamond](https://docs.notdiamond.ai/docs/what-is-not-diamond) | [Martian](https://withmartian.github.io/martian-sdk-python/index.html) | [OpenRouter Auto](https://openrouter.ai/docs/guides/routing/routers/auto-router) | [Portkey](https://portkey.ai/docs/product/ai-gateway) |
| --- | --- | --- | --- | --- | --- | --- |
| What the public docs say it is | An offline audit of stored logs, plus a report and starter configs | A framework for serving and evaluating routers. Drop-in OpenAI client that routes between a strong model and a weak model | An API model router and prompt optimizer. Their docs page, retrieved 2026-12-04, says the legacy APIs retire on 2026-12-16 as Not Diamond Code rolls out | Routers that direct each request to a model. Training sends your example requests to each candidate | `openrouter/auto` picks a model and a reasoning effort for each request | An AI gateway: one API, fallbacks, conditional routing, load balancing, budgets |
| On the production request path | No | Yes, when you serve with it | Yes | Yes | Yes | Yes |
| A default run calls a provider | No | Yes, when serving | Yes | Yes | Yes | Yes |

RouteLLM's own README reports benchmark results for its routers. Those numbers are theirs. This tool does not repeat them, and they are not measurements of your traffic.

## Methodology

Scores are deterministic and task-specific. Each reply gets a 0 to 1 number: non-empty (0.15), a format check (0.35), and similarity to the logged reply (0.50). Similarity is an exact match, JSON leaf recall, or a sequence ratio.

- Extraction must parse as JSON. A mismatched number caps the score at 0.64, so a fluent object with the wrong amount cannot clear the bar.
- Classification compares the first line to the logged label, after case and punctuation folding.
- Code requires the backtick identifiers from the prompt to appear in the reply.
- A summary must be between 25% and 150% of the logged length. A reasoning reply must be at least half as long.
- Any failed format check blocks a move. Fewer than 3 scored replies is `insufficient`.
- Move needs a mean of at least 0.82 and no blocked reply. Review is a mean of at least 0.65. Otherwise keep.

The headline dollar difference only counts tasks that cleared that bar on a USD-priced API. Self-hosted compute is not priced, so a $0 API fee is not treated as a saving. EUR list prices stay in euros until you set `eur_to_usd` yourself. This file does not ship an exchange rate.

The optional judge returns JSON `{"score": 1 to 5, "because": "..."}`. The rubric is in the report and in `src/llm_offramp_audit/judge.py`. The judge is another model. It is not ground truth, and it does not change the routing suggestion.

List prices are the standard (not batch, not priority) numbers in `src/llm_offramp_audit/data/pricing.yaml`. The file date is 2026-12-05, which is the day it was last updated. OpenAI rows were copied on 2026-12-04 and were not re-checked. Mistral and the Scaleway rows named above were checked on 2026-12-05 against the linked pages. Cached input and long-context tiers are not applied. Edit the file. The tool does not fetch prices.

On the synthetic demo, with that price table, `llm-offramp-audit --demo` prints:

```text
List-price difference per 1,000 requests at this mix (not a bill):
  before:     $2.36
  after:      $2.09
  difference: $0.2732
Observed on this file: $0.0567 -> $0.0501.
```

Extraction, classification, and short QA move. Summarization stays on review. Code and long reasoning stay. That gap is fixture arithmetic. The expensive tasks are the ones the scorer refused to move.

## Limitations

- A handful of scored replies is a small sample. `low` means low. It is not a confidence interval.
- Quality is task-dependent. A pass on extraction says nothing about code or long reasoning.
- The logged reply is a reference for format and overlap, not proof the original model was right.
- Judge bias is unmeasured. Demo mode does not run a judge.
- Prices change. The YAML date is the date the numbers were copied, not a promise.
- Token estimates, when the log has no usage field, are rough.
- Redaction misses plenty of personal data. Read the scrubbed file.
- Where a past request was processed is up to the account you already used. This tool does not inspect that, and it does not rewrite history.

## Where the idea came from

Mozilla's Devs Wilding write-up (Marcus Rein, 4 Dec 2026) lists Offramp by Hari as an honorable mention: point it at an app's real LLM traffic, see which requests could move off expensive frontier models onto open-weight ones, and write an Otari routing policy. [The post](https://blog.mozilla.ai/what-devs-wilding-hackathon-taught-us-about-otari/). The post links the hackathon repo at `https://github.com/hari-hara-sudharsan/Mozilla/tree/otari-hackathon`.

This repository is not that project. It does not write an Otari policy, and it does not reuse that project's code.

## Roadmap

- A designed sample and a human spot-check sheet, still offline.
- More log exporters, behind the same record type. OpenAI Batch output and a JSON array of objects are already read.
- An optional local embedding model that stays a second opinion.
- A price-table check you run by pasting a provider page, still with no fetch inside the audit.

## Development

Python 3.11 or 3.12. Tests do not use the network.

```bash
pip install -e ".[dev]"
make check
```

`make check` runs ruff, `mypy --strict` on the package, and pytest. See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

MIT license. Copyright 2026 Eugene Kalinin.
