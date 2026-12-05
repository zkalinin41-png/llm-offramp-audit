# Agent notes

Offline audit of stored LLM logs: which requests could move to a cheaper open model you can run in the EU. The default path does not open a socket. `--live` is the only path that sends data.

## After compaction

Read only this file and the head of `docs/agent-memory/WORKLOG.md`. Open other files only when the task needs them. Do not auto-load `docs/agent-memory/DECISIONS.md` or `docs/agent-memory/archive/`.

## Update

At a milestone only, add a brief diff to the work log. Keep the last 3 to 5 milestones, about 60 lines. Move older entries to `docs/agent-memory/archive/`. Add a decision only when the choice should outlive the turn. Never put logs or code in these files. Do not invent prices, benchmarks, or residency claims.

## Layout

| Path | Role |
| --- | --- |
| `src/llm_offramp_audit/cli.py` | Flags, output writes, `diff` |
| `src/llm_offramp_audit/pipeline.py` | Load, redact, group, score, price |
| `src/llm_offramp_audit/loaders.py` | JSONL, CSV, OpenAI, batch, LiteLLM, Langfuse |
| `src/llm_offramp_audit/redact.py` | Email, phone, and key-shaped strings |
| `src/llm_offramp_audit/classify.py` | Keyword label; hashing does not override |
| `src/llm_offramp_audit/score.py` | Deterministic 0 to 1 checks |
| `src/llm_offramp_audit/decide.py` | move / review / keep |
| `src/llm_offramp_audit/pricing.py` | `data/pricing.yaml` only. No fetch |
| `src/llm_offramp_audit/providers.py` | Four documented endpoints |
| `src/llm_offramp_audit/replay.py` | Spend cap, then one compatible call |
| `src/llm_offramp_audit/report_html.py` | HTML with no remote assets |
| `src/llm_offramp_audit/report_diff.py` | Compare two saved reports |
| `src/llm_offramp_audit/data/demo/` | Synthetic log and authored cassette |
| `tests/` | Offline. No paid APIs |

## Commands

Python 3.11 or 3.12.

- setup: `python3.11 -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]"`
- check: `make check` (ruff, format check, `mypy --strict`, pytest)
- format: `make format`
- test: `pytest`
- lint: `ruff check . && ruff format --check .`
- typecheck: `mypy --strict src/llm_offramp_audit`
- demo: `llm-offramp-audit --demo -o offramp-report`
- release: bump `version` in `pyproject.toml` and `__version__` in `src/llm_offramp_audit/__init__.py` together. No tag script. Do not publish unless asked.
- cassette: after editing `demo_source.py`, run `python -m llm_offramp_audit.demo_source` and commit both files.

## Conventions

- `AuditError` carries the exit code. `main` prints the message. Do not let decode or write errors escape as a traceback.
- Prices stay in `data/pricing.yaml` with a source URL and the day checked. OpenAI rows copied 2026-12-04 were not re-checked on 2026-12-05.
- No em dash (U+2014). `tests/test_hygiene.py` enforces it.
- Tests must not call the network. Live HTTP uses a fake opener.
- `--demo` stays offline. Do not replace cassette replies with live model output.
- No secrets, no customer logs, no emoji in the README.

## Links

- [docs/agent-memory/WORKLOG.md](docs/agent-memory/WORKLOG.md) (head only after compaction)
- [docs/agent-memory/DECISIONS.md](docs/agent-memory/DECISIONS.md) (open only when a decision is in question)
- [docs/agent-memory/archive/](docs/agent-memory/archive/) (never auto-load)
- [README.md](README.md), [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md)
