# Work log

Newest first. At each milestone, and before ending a turn, add a dated entry: what changed, why, what is next, and what is still open. Keep this file under about 150 lines. Drop or fold old detail instead of letting it grow.

## 2026-12-05

### Project memory

Added `AGENTS.md`, this log, and `DECISIONS.md` so a later session can resume without re-reading the whole tree.

Next: none for this note. Open: GitHub topics are still unset. The owner will set them.

### Polish pass (merged as `3bf613e`, PR #1)

What: non-UTF-8 logs and an unwritable output directory no longer traceback. Encoding is UTF-8, then a BOM or UTF-16 detection, then cp1252 with a warning that names the file. `--encoding` forces one codec. Output is probed before the audit. Lines over 1,000,000 characters, empty files, bad JSONL, mixed schemas, missing fields, bad pricing YAML, and live transport errors exit with `LoadError` or `LiveCallError`.

Why: an external stress test found those two crashes while install, demo, tests, and CI already passed. The same pass covered the other I/O and spend-cap edges so the next failure is a named error.

Also shipped, still offline by default:

- OpenAI Batch output joined with `--requests` on `custom_id`. JSON arrays of objects load too.
- `llm-offramp-audit diff older.json newer.json` writes `diff.html` and `diff.md` from saved reports. It does not re-score.
- Price table date 2026-12-05. Mistral Small 4 re-checked at $0.15 / $0.60. Mistral Large 4 added at $0.70 / $2.10. Scaleway `llama-3.3-70b-instruct` (EUR 0.90 / 0.90) and `gpt-oss-120b` (EUR 0.15 / 0.60) copied from the serverless page. OpenAI rows remain the 2026-12-04 copy.

Version is 0.2.0. Local suite was 55 tests. PR CI run `47565354579` and main CI run `47565428416` both succeeded.

Next: more log exporters only if a real export shows up. A designed sample and a human spot-check sheet are still roadmap, not started.

Open:

- GitHub topics were not set (`llm`, `cost-optimization`, `open-source-llm`, `mistral`, `ollama`, `eu`, `gdpr`). Owner will do that.
- Regional model availability is not checked live. Large 4 is priced, not a replay target.
- No exchange rate ships in `pricing.yaml`. Scaleway stays in EUR until `eur_to_usd` is set by hand.
- Redaction is still a pattern pass. It is not anonymization.

## 2026-12-04

Initial package and README. Offline demo, synthetic cassette, list prices copied that day, CI on 3.11 and 3.12. Screenshot and terminal recording are fixture output, not a benchmark.
