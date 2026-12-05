"""Compare two saved report.json files. Does not re-score and does not use the network."""

from __future__ import annotations

import html
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from llm_offramp_audit.errors import LoadError
from llm_offramp_audit.pricing import format_money

_CSS = """
:root {
  --ink: #1c1915;
  --muted: #5e584e;
  --paper: #f3efe6;
  --card: #fbf8f2;
  --line: #e2dacb;
  --green: #1d6b45;
  --amber: #8a5b10;
  --rust: #8d3b2c;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background: var(--paper);
  color: var(--ink);
  font-family: "Segoe UI", "Helvetica Neue", Helvetica, Arial, sans-serif;
  font-size: 16.5px;
  line-height: 1.5;
}
main { max-width: 980px; margin: 0 auto; padding: 28px 22px 72px; }
h1, h2 { font-family: Palatino, "Palatino Linotype", Georgia, serif; font-weight: 600; }
h1 { font-size: 40px; line-height: 1.05; margin: 8px 0 12px; }
h2 { font-size: 26px; margin: 32px 0 10px; }
table { width: 100%; border-collapse: collapse; background: var(--card); }
th, td { text-align: left; padding: 10px 12px; border-bottom: 1px solid var(--line); vertical-align: top; }
th { font-size: 12px; letter-spacing: 0.06em; text-transform: uppercase; color: var(--muted); }
.note { color: var(--muted); }
.changed { color: var(--amber); font-weight: 650; }
.same { color: var(--green); }
"""


def load_report(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise LoadError(f"report not found: {path}")
    if path.is_dir():
        raise LoadError(f"{path} is a directory, not a report.json")
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise LoadError(
            f"cannot decode {path} as UTF-8 ({exc.reason} at byte {exc.start})"
        ) from exc
    except OSError as exc:
        raise LoadError(f"cannot read {path}: {exc.strerror or exc}") from exc
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise LoadError(f"{path} is not JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise LoadError(f"{path} is not an llm-offramp-audit report.json")
    if payload.get("schema_version") != 1:
        raise LoadError(f"{path} is not schema_version 1")
    if not isinstance(payload.get("groups"), list) or not isinstance(payload.get("totals"), dict):
        raise LoadError(f"{path} is missing groups or totals")
    return payload


def render_diff_html(before: dict[str, Any], after: dict[str, Any]) -> str:
    before_name = _label(before, "before")
    after_name = _label(after, "after")
    rows = _metric_rows(before, after)
    tasks = _task_rows(before, after)
    changed = sum(1 for row in tasks if row[1] != row[2] or row[3] != row[4])
    note = (
        "No task action or chosen model changed."
        if changed == 0
        else f"{changed} task row(s) changed action or chosen model."
    )
    body = [
        "<!DOCTYPE html>",
        "<html lang='en'>",
        "<head>",
        "<meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width, initial-scale=1'>",
        "<title>Offramp report diff</title>",
        f"<style>{_CSS}</style>",
        "</head>",
        "<body><main>",
        "<p class='note'>llm-offramp-audit diff</p>",
        "<h1>What changed between two audits</h1>",
        (
            "<p>This compares the saved reports. It does not re-score the logs and "
            "it does not call a provider. List prices are whatever each report stored.</p>"
        ),
        f"<p><strong>{html.escape(note)}</strong></p>",
        f"<p class='note'>Before: {html.escape(before_name)}. After: {html.escape(after_name)}.</p>",
        "<h2>Totals</h2>",
        _table(("Metric", "Before", "After"), rows),
        "<h2>Tasks</h2>",
        _table(("Task", "Action before", "Action after", "Model before", "Model after"), tasks),
        _notes_html(before, after),
        "</main></body></html>",
        "",
    ]
    return "\n".join(body)


def render_diff_markdown(before: dict[str, Any], after: dict[str, Any]) -> str:
    tasks = _task_rows(before, after)
    changed = sum(1 for row in tasks if row[1] != row[2] or row[3] != row[4])
    note = (
        "No task action or chosen model changed."
        if changed == 0
        else f"{changed} task row(s) changed action or chosen model."
    )
    lines = [
        "# Offramp report diff",
        "",
        "This compares two saved `report.json` files. It does not re-score the logs "
        "and it does not call a provider.",
        "",
        note,
        "",
        f"Before: {_label(before, 'before')}.",
        "",
        f"After: {_label(after, 'after')}.",
        "",
        "## Totals",
        "",
        "| Metric | Before | After |",
        "| --- | --- | --- |",
    ]
    for metric, left, right in _metric_rows(before, after):
        lines.append(f"| {metric} | {left} | {right} |")
    lines.extend(
        [
            "",
            "## Tasks",
            "",
            "| Task | Action before | Action after | Model before | Model after |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for row in tasks:
        lines.append("| " + " | ".join(row) + " |")
    lines.append("")
    for item in _note_lines(before, after):
        lines.append(f"- {item}")
    lines.append("")
    return "\n".join(lines)


def _label(report: dict[str, Any], fallback: str) -> str:
    generated = report.get("generated_at")
    mode = report.get("mode")
    pricing = report.get("pricing_retrieved")
    parts = [str(part) for part in (generated, mode, pricing) if isinstance(part, str) and part]
    return " ".join(parts) if parts else fallback


def _metric_rows(before: dict[str, Any], after: dict[str, Any]) -> list[tuple[str, str, str]]:
    left = _totals(before)
    right = _totals(after)
    names = (
        ("requests", "Requests"),
        ("priced_requests", "Priced in USD"),
        ("unpriced_requests", "Unpriced"),
        ("per_1k_before_usd", "Per 1,000, before"),
        ("per_1k_after_usd", "Per 1,000, after"),
        ("per_1k_difference_usd", "Per 1,000, difference"),
        ("observed_before_usd", "Observed before"),
        ("observed_after_usd", "Observed after"),
    )
    rows: list[tuple[str, str, str]] = []
    for key, label in names:
        money = key.endswith("_usd")
        rows.append((label, _cell(left.get(key), money), _cell(right.get(key), money)))
    rows.append(
        (
            "Moved tasks",
            _joined(left.get("moved_tasks")),
            _joined(right.get("moved_tasks")),
        )
    )
    return rows


def _task_rows(
    before: dict[str, Any], after: dict[str, Any]
) -> list[tuple[str, str, str, str, str]]:
    left = _groups(before)
    right = _groups(after)
    names = list(dict.fromkeys([*left.keys(), *right.keys()]))
    rows: list[tuple[str, str, str, str, str]] = []
    for name in names:
        before_group = left.get(name)
        after_group = right.get(name)
        rows.append(
            (
                name,
                _action(before_group),
                _action(after_group),
                _model(before_group),
                _model(after_group),
            )
        )
    return rows


def _totals(report: dict[str, Any]) -> dict[str, Any]:
    totals = report.get("totals")
    if isinstance(totals, dict):
        return totals
    return {}


def _groups(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    groups = report.get("groups")
    found: dict[str, dict[str, Any]] = {}
    if not isinstance(groups, list):
        return found
    for item in groups:
        if not isinstance(item, dict):
            continue
        task = item.get("task")
        if isinstance(task, str) and task:
            found[task] = item
    return found


def _action(group: dict[str, Any] | None) -> str:
    if group is None:
        return "-"
    action = group.get("action")
    return action if isinstance(action, str) and action else "-"


def _model(group: dict[str, Any] | None) -> str:
    if group is None:
        return "-"
    model = group.get("chosen_model")
    return model if isinstance(model, str) and model else "-"


def _cell(value: object, money: bool) -> str:
    if value is None:
        return "n/a"
    if money:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return "n/a"
        return format_money(float(value), "USD")
    return str(value)


def _joined(value: object) -> str:
    if not isinstance(value, list) or not value:
        return "-"
    parts = [item for item in value if isinstance(item, str)]
    return ", ".join(parts) if parts else "-"


def _note_lines(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    notes: list[str] = []
    if before.get("pricing_retrieved") != after.get("pricing_retrieved"):
        notes.append(
            "Pricing table dates differ: "
            f"{before.get('pricing_retrieved')} then {after.get('pricing_retrieved')}."
        )
    if before.get("mode") != after.get("mode"):
        notes.append(f"Modes differ: {before.get('mode')} then {after.get('mode')}.")
    if bool(before.get("synthetic")) != bool(after.get("synthetic")):
        notes.append("One report is marked synthetic and the other is not.")
    if not notes:
        notes.append("Same mode and the same pricing-table date, as stored on the two reports.")
    return notes


def _notes_html(before: dict[str, Any], after: dict[str, Any]) -> str:
    items = "".join(f"<li>{html.escape(item)}</li>" for item in _note_lines(before, after))
    return f"<h2>Notes</h2><ul>{items}</ul>"


def _row_changed(row: tuple[str, ...]) -> bool:
    if len(row) >= 5:
        return row[1] != row[2] or row[3] != row[4]
    return len(row) >= 3 and row[1] != row[2]


def _table(headers: tuple[str, ...], rows: Sequence[tuple[str, ...]]) -> str:
    head = "".join(f"<th>{html.escape(header)}</th>" for header in headers)
    body: list[str] = []
    for row in rows:
        cells = []
        changed = _row_changed(row)
        for index, cell in enumerate(row):
            css = " class='changed'" if changed and index > 0 else ""
            cells.append(f"<td{css}>{html.escape(cell)}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    return "<table><thead><tr>" + head + "</tr></thead><tbody>" + "".join(body) + "</tbody></table>"
