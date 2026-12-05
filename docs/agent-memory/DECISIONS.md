# Decisions

Not auto-loaded. Open only when a decision is in question. Add one when a choice should outlive the turn. Status is accepted unless marked otherwise. No logs. No code.

## D1. Offline unless `--live`

Default and `--demo` do not open a socket. `--live` needs `--provider`, `--max-spend`, and `--yes` or the word `replay` on a TTY. The worst-case estimate is checked before the first call. A later call that would pass the cap is not sent.

Why: the tool audits a log you already have. A surprise bill or a surprise upload is a product bug.

## D2. Prices are a checked-in table

`data/pricing.yaml` is the only price source. Each row has a source URL and notes that say when it was checked. The tool does not fetch prices. Do not invent a number or an FX rate. `eur_to_usd` stays null until a person sets it.

Why: a made-up price would show up as a saving in the report.

## D3. Demo replies are authored fixtures

`data/demo/` is generated from `demo_source.py`. The cassette is not Mistral, Scaleway, Ollama, or vLLM output. The report banner says so. Do not paste live completions in and call the dollars a benchmark.

## D4. Keyword label wins

Task labels are keyword rules. A local hashing embedding is recorded when it disagrees and does not override the keyword label. No embedding model is downloaded.

## D5. Quality bar is deterministic

Score is non-empty 0.15, format 0.35, similarity 0.50. A failed format check blocks a move. Move needs mean >= 0.82, no blocked reply, and at least 3 scored replies. The optional judge is advisory and cannot change move or keep.

## D6. Self-hosted API price is not a saving

Ollama and vLLM have no token price. Their cost per 1,000 stays unset. A $0 API fee is not added to the headline difference. Compute is not estimated.

## D7. Encoding falls back, then names the file

UTF-8 first, including a BOM. UTF-16 is detected from a BOM or from NUL bytes. Other non-UTF-8 bytes are read as cp1252 and a warning names the file and the offset. `--encoding` disables the fallback. Decode and write failures are `LoadError` or `WriteError`, not a traceback.

Why: the stress test crashed on cp1252 logs and on an unwritable directory.

## D8. Batch prompts come from `--requests`

OpenAI Batch output has `custom_id` and `response.body` but not the prompt. Join the input JSONL with `--requests`. Rows with `error` set, or status >= 400, are skipped. A whole-file JSON array is accepted. Mixed schemas are parsed per row.

## D9. Report diff does not re-score

`diff` reads two `report.json` files and writes `diff.html` and `diff.md`. It compares stored totals and per-task actions. It does not reload logs or call a provider.

## D10. This repo is not the hackathon project

Mozilla's write-up mentions Offramp by Hari. This repository does not write an Otari policy and does not reuse that code. Say so if the origin comes up. Do not claim their benchmark numbers.
