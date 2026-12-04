"""Command line. Default path is offline. --live is an explicit spend."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from llm_offramp_audit import __version__
from llm_offramp_audit.errors import AuditError
from llm_offramp_audit.export_config import litellm_config, openrouter_snippet, routing_policy
from llm_offramp_audit.loaders import load_path
from llm_offramp_audit.messages import ANONYMIZE_WARNING, SYNTHETIC_NOTICE
from llm_offramp_audit.models import AuditReport, LogRecord
from llm_offramp_audit.pipeline import (
    AuditOptions,
    _demo_logs,
    render_summary,
    run_audit,
    write_redacted,
)
from llm_offramp_audit.redact import redact_records
from llm_offramp_audit.report_html import render_html
from llm_offramp_audit.report_md import render_markdown


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.version:
        print(__version__)
        return 0
    try:
        options = _options(args)
    except AuditError as exc:
        print(str(exc), file=sys.stderr)
        return exc.code
    print(ANONYMIZE_WARNING, file=sys.stderr)
    if options.demo:
        print(SYNTHETIC_NOTICE, file=sys.stderr)
    try:
        report = run_audit(options)
    except AuditError as exc:
        print(str(exc), file=sys.stderr)
        return exc.code
    _write(report, options)
    sys.stdout.write(render_summary(report))
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="llm-offramp-audit",
        description=(
            "Offline audit of which logged LLM requests can move to a cheaper "
            "open model you can run in the EU. Writes a report and starter router configs. "
            "Does not call a provider unless you pass --live."
        ),
    )
    parser.add_argument("--version", action="store_true", help="print the version and exit")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="offline run on the shipped SYNTHETIC log and authored replies",
    )
    parser.add_argument("--input", help="JSONL or CSV log file")
    parser.add_argument(
        "--format",
        choices=("auto", "simple", "csv", "openai", "litellm", "langfuse"),
        default="auto",
        help="log shape (default: auto)",
    )
    parser.add_argument("-o", "--output", default="offramp-report", help="output directory")
    parser.add_argument(
        "--live",
        action="store_true",
        help="replay a redacted sample. Requires --provider, --max-spend, and --yes or a TTY confirmation",
    )
    parser.add_argument("--yes", action="store_true", help="confirm a live replay without a prompt")
    parser.add_argument(
        "--max-spend",
        type=float,
        default=None,
        help="hard USD cap for --live, checked before every call",
    )
    parser.add_argument(
        "--provider",
        action="append",
        dest="providers",
        default=[],
        help="candidate id, repeatable: mistral-eu, scaleway-paris, ollama-local, hetzner-vllm",
    )
    parser.add_argument(
        "--sample-size", type=int, default=5, help="replies scored per task (default 5)"
    )
    parser.add_argument("--seed", type=int, default=0, help="hash-sample seed")
    parser.add_argument(
        "--max-output-tokens",
        type=int,
        default=256,
        help="max_tokens sent on a live call, also used for the worst-case spend estimate",
    )
    parser.add_argument(
        "--judge",
        action="store_true",
        help="with --live, also ask the candidate for an advisory 1-5 score. Does not change move/keep",
    )
    parser.add_argument("--pricing", help="replacement pricing YAML")
    parser.add_argument("--base-url", help="override the base URL of the single --provider")
    parser.add_argument("--api-key-env", help="environment variable that holds the live API key")
    parser.add_argument("--timeout", type=float, default=60.0, help="live HTTP timeout in seconds")
    return parser


def _options(args: argparse.Namespace) -> AuditOptions:
    if args.demo and args.input:
        raise AuditError("pass either --demo or --input, not both")
    if args.demo and args.live:
        raise AuditError("--demo never calls a provider. Drop --live.")
    if not args.demo and not args.input:
        raise AuditError("pass --demo, or pass --input path/to/logs.jsonl")
    if args.sample_size < 1:
        raise AuditError("--sample-size must be >= 1")
    if args.max_output_tokens < 1:
        raise AuditError("--max-output-tokens must be >= 1")
    if args.timeout <= 0:
        raise AuditError("--timeout must be positive")
    if args.max_spend is not None and args.max_spend < 0:
        raise AuditError("--max-spend must be >= 0")
    if args.judge and not args.live:
        raise AuditError("--judge only runs with --live, because it is another paid call")
    fmt = None if args.format == "auto" else args.format
    return AuditOptions(
        demo=bool(args.demo),
        input_path=Path(args.input) if args.input else None,
        output_dir=Path(args.output),
        fmt=fmt,
        live=bool(args.live),
        yes=bool(args.yes),
        max_spend=args.max_spend,
        providers=tuple(args.providers),
        sample_size=args.sample_size,
        seed=args.seed,
        max_output_tokens=args.max_output_tokens,
        judge=bool(args.judge),
        pricing_path=Path(args.pricing) if args.pricing else None,
        base_url=args.base_url,
        api_key_env=args.api_key_env,
        timeout=args.timeout,
        stdin_is_tty=sys.stdin.isatty(),
    )


def _write(report: AuditReport, options: AuditOptions) -> None:
    output = options.output_dir
    output.mkdir(parents=True, exist_ok=True)
    (output / "report.html").write_text(render_html(report), encoding="utf-8")
    (output / "report.md").write_text(render_markdown(report), encoding="utf-8")
    payload = report.to_dict()
    (output / "report.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (output / "routing-policy.yaml").write_text(routing_policy(report), encoding="utf-8")
    (output / "litellm.config.yaml").write_text(litellm_config(report), encoding="utf-8")
    (output / "openrouter-models.yaml").write_text(openrouter_snippet(report), encoding="utf-8")
    records: tuple[LogRecord, ...]
    if options.demo:
        records, _totals = redact_records(_demo_logs())
    elif options.input_path is not None:
        records, _totals = redact_records(load_path(options.input_path, options.fmt).records)
    else:
        records = ()
    write_redacted(output / "redacted.jsonl", records)
