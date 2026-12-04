"""Self-contained HTML report. No remote fonts, scripts, or images."""

from __future__ import annotations

import html

from llm_offramp_audit.models import AuditReport, GroupResult
from llm_offramp_audit.pricing import format_money

_CSS = """
:root {
  --ink: #1c1915;
  --muted: #5e584e;
  --paper: #f3efe6;
  --card: #fbf8f2;
  --line: #e2dacb;
  --green: #1d6b45;
  --green-bg: #e7f3ec;
  --amber: #8a5b10;
  --amber-bg: #f8f0d8;
  --rust: #8d3b2c;
  --rust-bg: #f8ebe7;
  --banner: #2c261c;
  --banner-ink: #f3e6c8;
  --shadow: 0 1px 0 rgba(28, 25, 21, 0.04);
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
main { max-width: 1080px; margin: 0 auto; padding: 28px 22px 72px; }
h1, h2, .figure, .tile strong {
  font-family: Palatino, "Palatino Linotype", "Iowan Old Style", Georgia, serif;
  font-weight: 600;
  letter-spacing: -0.02em;
}
h1 { font-size: 46px; line-height: 1.05; margin: 8px 0 12px; }
h2 { font-size: 28px; margin: 36px 0 10px; }
p { margin: 0 0 10px; }
a { color: var(--green); }
.banner {
  background: var(--banner);
  color: var(--banner-ink);
  padding: 14px 22px;
  font-size: 15px;
}
.banner strong { font-family: Palatino, Georgia, serif; font-size: 18px; letter-spacing: 0.04em; }
.kicker {
  text-transform: uppercase;
  letter-spacing: 0.14em;
  font-size: 12px;
  color: var(--muted);
  margin: 0;
}
.lede { font-size: 18px; max-width: 68ch; color: var(--ink); }
.tiles { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; margin: 22px 0; }
.tile {
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 16px 16px 14px;
  box-shadow: var(--shadow);
}
.tile span { display: block; color: var(--muted); font-size: 13px; text-transform: uppercase; letter-spacing: 0.08em; }
.tile strong { display: block; font-size: 34px; margin-top: 6px; }
.tile em { font-style: normal; color: var(--muted); font-size: 13px; }
.lanes { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; }
.lane { border-radius: 14px; padding: 14px 16px; border: 1px solid var(--line); background: var(--card); }
.lane h3 { margin: 0 0 8px; font-size: 16px; }
.lane ul { margin: 0; padding-left: 18px; }
.lane.move { background: var(--green-bg); }
.lane.review { background: var(--amber-bg); }
.lane.keep { background: var(--rust-bg); }
table { width: 100%; border-collapse: collapse; background: var(--card); border-radius: 12px; overflow: hidden; }
th, td { text-align: left; padding: 10px 12px; border-bottom: 1px solid var(--line); vertical-align: top; font-size: 14.5px; }
th { font-size: 12px; letter-spacing: 0.06em; text-transform: uppercase; color: var(--muted); font-weight: 600; }
.tag { display: inline-block; border-radius: 999px; padding: 2px 8px; font-size: 12px; font-weight: 650; }
.tag.move { background: var(--green-bg); color: var(--green); }
.tag.review, .tag.insufficient, .tag.not_scored { background: var(--amber-bg); color: var(--amber); }
.tag.keep { background: var(--rust-bg); color: var(--rust); }
.note { color: var(--muted); font-size: 14px; }
.card {
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 14px 16px;
  margin: 10px 0;
}
.card h3 { margin: 0 0 6px; font-size: 18px; }
ul.plain { margin: 8px 0 0; padding-left: 18px; }
code, .mono { font-family: ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace; font-size: 13px; }
footer { margin-top: 28px; color: var(--muted); font-size: 13px; }
@media (max-width: 800px) {
  h1 { font-size: 34px; }
  .tiles, .lanes { grid-template-columns: 1fr; }
  main { padding: 18px 14px 48px; }
  table { display: block; overflow-x: auto; }
}
"""


def render_html(report: AuditReport) -> str:
    banner = ""
    if report.synthetic:
        banner = (
            "<div class='banner'><strong>SYNTHETIC DEMO.</strong> "
            "Fixture logs and authored replies. Not a benchmark. Not your bill. "
            "No provider was contacted.</div>"
        )
    title = "What can move off the frontier model"
    parts = [
        "<!DOCTYPE html>",
        "<html lang='en'>",
        "<head>",
        "<meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width, initial-scale=1'>",
        f"<title>{html.escape(title)}</title>",
        f"<style>{_CSS}</style>",
        "</head>",
        "<body>",
        banner,
        "<main>",
        "<p class='kicker'>llm-offramp-audit</p>",
        f"<h1>{html.escape(title)}</h1>",
        (
            "<p class='lede'>An offline reading of this sample: which task types cleared "
            "a conservative bar, what the published list price of that mix would be, "
            "and which endpoint can keep inference in the EU. "
            "A move here is a suggestion about this sample, not a production guarantee.</p>"
        ),
        _tiles(report),
        "<h2>Where the sample landed</h2>",
        _lanes(report),
        "<h2>By task</h2>",
        "<p class='note'>Cost per 1,000 requests uses the mean token mix of that task in this file. "
        "Quality uses the scored sample only. Sample confidence is a label, not a confidence interval.</p>",
        _task_table(report),
        "<h2>Candidates on the scored sample</h2>",
        "<p class='note'>A zero API price for a machine you run is not counted as a saving. "
        "EUR prices stay in euros unless you set eur_to_usd in pricing.yaml.</p>",
        _candidate_table(report),
        "<h2>EU data residency</h2>",
        (
            "<p class='note'>These notes quote provider documentation retrieved while this "
            "package was written. They are not legal advice and not a data-processing agreement. "
            "Control planes, support, and billing can sit in a different place from inference.</p>"
        ),
        _residency(report),
        "<h2>How the score is built</h2>",
        _method(),
        "<h2>Limits</h2>",
        _limits(report),
        "<footer>",
        f"Generated {html.escape(report.generated_at)} by llm-offramp-audit "
        f"{html.escape(report.tool_version)}. Pricing table retrieved "
        f"{html.escape(report.pricing_retrieved)}. Mode {html.escape(report.mode)}.",
        "</footer>",
        "</main>",
        "</body>",
        "</html>",
        "",
    ]
    return "\n".join(parts)


def _tiles(report: AuditReport) -> str:
    totals = report.totals
    tiles = [
        ("Per 1,000, before", totals.per_1k_before_usd, "logged models, list price"),
        ("Per 1,000, after", totals.per_1k_after_usd, "move only where the sample cleared the bar"),
        ("List-price difference", totals.per_1k_difference_usd, "not a bill, not a forecast"),
    ]
    body = ["<section class='tiles'>"]
    for label, amount, caption in tiles:
        body.append(
            "<div class='tile'>"
            f"<span>{html.escape(label)}</span>"
            f"<strong>{html.escape(format_money(amount, 'USD'))}</strong>"
            f"<em>{html.escape(caption)}</em>"
            "</div>"
        )
    body.append("</section>")
    observed = (
        f"On this file ({totals.requests} requests, {totals.priced_requests} with a USD list price): "
        f"{format_money(totals.observed_before_usd, 'USD')} before, "
        f"{format_money(totals.observed_after_usd, 'USD')} after."
    )
    body.append(f"<p class='note'>{html.escape(observed)}</p>")
    return "\n".join(body)


def _lanes(report: AuditReport) -> str:
    buckets: dict[str, list[GroupResult]] = {"move": [], "review": [], "keep": []}
    for group in report.groups:
        if group.action == "move":
            buckets["move"].append(group)
        elif group.action in {"review", "insufficient", "not_scored"}:
            buckets["review"].append(group)
        else:
            buckets["keep"].append(group)
    labels = {
        "move": "Clear on this sample",
        "review": "Look before you switch",
        "keep": "Keep the logged model",
    }
    body = ["<section class='lanes'>"]
    for key in ("move", "review", "keep"):
        items = buckets[key]
        if items:
            lis = "".join(
                f"<li>{html.escape(group.task)} <span class='note'>({html.escape(group.action)})</span></li>"
                for group in items
            )
        else:
            lis = "<li class='note'>None in this file.</li>"
        body.append(
            f"<div class='lane {key}'><h3>{html.escape(labels[key])}</h3><ul>{lis}</ul></div>"
        )
    body.append("</section>")
    return "\n".join(body)


def _task_table(report: AuditReport) -> str:
    rows = [
        "<table>",
        "<thead><tr><th>Task</th><th>Logged</th><th>Scored</th><th>Confidence</th>"
        "<th>Logged / 1k</th><th>Action</th><th>Chosen</th></tr></thead>",
        "<tbody>",
    ]
    for group in report.groups:
        chosen = group.chosen_model or "-"
        rows.append(
            "<tr>"
            f"<td>{html.escape(group.task)}<div class='note'>{html.escape('; '.join(group.reasons))}</div></td>"
            f"<td>{group.count}</td>"
            f"<td>{group.sample_size}</td>"
            f"<td>{html.escape(group.sample_confidence)}</td>"
            f"<td>{html.escape(format_money(group.original_cost_per_1k_usd, 'USD'))}</td>"
            f"<td>{_tag(group.action)}</td>"
            f"<td>{html.escape(chosen)}<div class='note'>{html.escape(group.action_reason)}</div></td>"
            "</tr>"
        )
    rows.append("</tbody></table>")
    return "\n".join(rows)


def _candidate_table(report: AuditReport) -> str:
    rows = [
        "<table>",
        "<thead><tr><th>Task</th><th>Candidate</th><th>Mean score</th><th>Blocked share</th>"
        "<th>Decision</th><th>List price / 1k</th><th>Latency</th></tr></thead>",
        "<tbody>",
    ]
    for group in report.groups:
        for candidate in group.candidates:
            score = "n/a" if candidate.mean_score is None else f"{candidate.mean_score:.2f}"
            blocked = (
                "n/a" if candidate.format_fail_rate is None else f"{candidate.format_fail_rate:.0%}"
            )
            latency = (
                "not measured"
                if candidate.mean_latency_ms is None
                else f"{candidate.mean_latency_ms:.0f} ms"
            )
            price = format_money(candidate.cost_per_1k, candidate.currency)
            if candidate.billing == "self_hosted":
                price = "API fee not priced"
            rows.append(
                "<tr>"
                f"<td>{html.escape(group.task)}</td>"
                f"<td>{html.escape(candidate.provider_id)}<div class='mono'>{html.escape(candidate.model)}</div>"
                f"<div class='note'>{html.escape(' '.join(candidate.notes))}</div></td>"
                f"<td>{html.escape(score)}</td>"
                f"<td>{html.escape(blocked)}</td>"
                f"<td>{_tag(candidate.decision)}</td>"
                f"<td>{html.escape(price)}</td>"
                f"<td>{html.escape(latency)}</td>"
                "</tr>"
            )
    rows.append("</tbody></table>")
    return "\n".join(rows)


def _residency(report: AuditReport) -> str:
    blocks = []
    for note in report.residency:
        blocks.append(
            "<article class='card'>"
            f"<h3>{html.escape(note.display_name)}</h3>"
            f"<p class='mono'>{html.escape(note.base_url)} · {html.escape(note.model)}</p>"
            f"<p><strong>Where:</strong> {html.escape(note.where)}</p>"
            f"<p>{html.escape(note.summary)}</p>"
            f"<p><a href='{html.escape(note.docs_url, quote=True)}'>{html.escape(note.docs_url)}</a></p>"
            "</article>"
        )
    blocks.append(
        "<article class='card'><h3>OpenRouter is not an EU switch</h3>"
        "<p>OpenRouter documents in-region routing on eu.openrouter.ai for Business and "
        "Enterprise plans. Requests stay in-region only for endpoints OpenRouter has onboarded "
        "there, and the Auto Router (openrouter/auto) is excluded from those regional lists. "
        "The exported snippet is a model list with data_collection set to deny. "
        "It is not a residency guarantee. For Mistral's or Scaleway's own statements, call their endpoints.</p>"
        "<p><a href='https://openrouter.ai/docs/guides/features/in-region-routing'>"
        "https://openrouter.ai/docs/guides/features/in-region-routing</a></p>"
        "</article>"
    )
    return "\n".join(blocks)


def _method() -> str:
    return """
<div class="card">
<p>Each scored reply gets a 0 to 1 number from three checks: the reply is non-empty (0.15), a task format check (0.35), and similarity to the logged reply (0.50). Similarity is an exact match when the normalized text matches, JSON leaf recall for extraction, and a sequence ratio otherwise.</p>
<ul class="plain">
<li>Extraction: the candidate must parse as JSON. A mismatched number caps the score at 0.64.</li>
<li>Classification: the first line must match the logged label after case and punctuation folding.</li>
<li>Code: identifiers in backticks in the prompt must appear in the reply.</li>
<li>Summary length must sit between 25% and 150% of the logged reply. A reasoning reply must be at least half as long.</li>
<li>Any failed format check blocks a move. Fewer than 3 scored replies is an insufficient sample.</li>
<li>Move needs a mean of at least 0.82 with no blocked reply. Review is 0.65 to that bar. Below that, keep.</li>
<li>The optional judge uses a 1 to 5 rubric and is advisory. It cannot change the decision.</li>
</ul>
</div>
"""


def _limits(report: AuditReport) -> str:
    items = [
        "The sample is a stable hash sample, not a random draw and not a confidence interval.",
        "Quality is task-dependent. A pass on extraction says nothing about code or long reasoning.",
        "The logged reply is a reference for format and overlap, not proof that the original model was right.",
        "Prices are the editable YAML estimates. Cached, batch, and long-context rates are not applied.",
        "Demo latency is not measured. Live latency is the client round trip, not provider time-to-first-token.",
        "Judge bias is unmeasured. A fluent judge can prefer its own style.",
        *report.warnings,
        *report.totals.notes,
    ]
    lis = "".join(f"<li>{html.escape(item)}</li>" for item in items)
    return f"<ul class='plain'>{lis}</ul>"


def _tag(action: str) -> str:
    safe = html.escape(action)
    kind = (
        action if action in {"move", "review", "keep", "insufficient", "not_scored"} else "review"
    )
    return f"<span class='tag {kind}'>{safe}</span>"
