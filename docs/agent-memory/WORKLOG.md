# Work log

Last 3 to 5 milestones. Brief diffs only. About 60 lines. Older notes live in `archive/` and are not auto-loaded. No logs. No code.

## 2026-12-05 memory

- Added `AGENTS.md`, this log, and `DECISIONS.md`, then cut them to the token budget: this file keeps 3 to 5 milestones, archive holds the rest.
- Open: GitHub topics still unset. The owner will set them.

## 2026-12-05 polish (`3bf613e`, PR #1, v0.2.0)

- Named errors for non-UTF-8 input and unwritable output. cp1252 fallback. Spend-cap and other I/O edges covered. 55 tests. CI `47565354579` and main `47565428416` green.
- Batch join via `--requests`. Report diff does not re-score. Prices checked 2026-12-05: Small 4 unchanged, Large 4 $0.70/$2.10, two Scaleway EUR rows. OpenAI rows not re-checked.
- Open: Large 4 is priced, not a replay target. No FX rate. Redaction is not anonymization.

## 2026-12-04

- Initial package, README, and offline demo. Detail is in `archive/2026-12-04.md`.
