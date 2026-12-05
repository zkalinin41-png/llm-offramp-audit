# Agent notes

Offline audit of stored LLM logs: which requests could move to a cheaper open model you can run in the EU. Default path does not open a socket. `--live` is the only path that sends data.

Update `docs/agent-memory/WORKLOG.md` and, when a choice is durable, `docs/agent-memory/DECISIONS.md` at each milestone and before ending a turn. Keep each file under about 150 lines. Do not invent prices, benchmarks, or residency claims.

## Layout

| Path | Role |
| --- | --- |
| `src/llm_offramp_audit/cli.py` | Flags, output writes, `diff` subcommand |
| `src/llm_offramp_audit/pipeline.py` | Load, redact, group, score, price |
| `src/llm_offramp_audit/loaders.py` | JSONL, CSV, OpenAI, batch, LiteLLM, Langfuse |
| `src/llm_offramp_audit/redact.py` | Email, phone, and key-shaped strings |
| `src/llm_offramp_audit/classify.py` | Keyword task label; hashing is a second opinion |
| `src/llm_offramp_audit/score.py` | Deterministic 0 to 1 checks |
| `src/llm_offramp_audit/decide.py` | move / review / keep |
| `src/llm_offramp_audit/pricing.py` | Reads `data/pricing.yaml`. No network |
| `src/llm_offramp_audit/providers.py` | Four documented endpoints |
| `src/llm_offramp_audit/replay.py` | Spend cap, then one OpenAI-compatible call |
| `src/llm_offramp_audit/report_html.py` | Self-contained HTML. No remote assets |
| `src/llm_offramp_audit/report_diff.py` | Compare two `report.json` files |
| `src/llm_offramp_audit/data/demo/` | Synthetic log and authored cassette |
| `tests/` | Offline. No paid APIs |

## Commands

Python 3.11 or 3.12.

```bash
python3.11 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"   # setup
make check                # lint, format check, typecheck, test
make format               # ruff fix and format
make demo                 # offline demo into offramp-report/
pytest                    # tests only
ruff check . && ruff format --check .
mypy --strict src/llm_offramp_audit
llm-offramp-audit --demo -o offramp-report
```

Release: bump `version` in `pyproject.toml` and `__version__` in `src/llm_offramp_audit/__init__.py` together. There is no tag or publish script. Do not publish to PyPI from an agent turn unless asked.

After editing `demo_source.py`, regenerate the cassette with `python -m llm_offramp_audit.demo_source` and commit both files.

## Conventions

- `AuditError` subclasses carry the exit code. `main` prints the message. Do not let `UnicodeDecodeError` or `OSError` escape the CLI.
- Prices stay in `data/pricing.yaml` with a source URL and the day they were checked. OpenAI rows copied on 2026-12-04 were not re-checked on 2026-12-05.
- No em dash (U+2014). `tests/test_hygiene.py` enforces it.
- Tests must not call the network. Live HTTP is covered by a fake opener.
- `--demo` stays offline. Do not replace cassette replies with live model output.
- No secrets, no customer logs, no emoji in the README.

## Memory

- [docs/agent-memory/WORKLOG.md](docs/agent-memory/WORKLOG.md)
- [docs/agent-memory/DECISIONS.md](docs/agent-memory/DECISIONS.md)
- [README.md](README.md), [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md)
