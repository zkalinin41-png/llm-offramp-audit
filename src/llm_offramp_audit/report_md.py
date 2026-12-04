"""Markdown twin of the HTML report."""

from __future__ import annotations

from llm_offramp_audit.models import AuditReport
from llm_offramp_audit.pricing import format_money


def render_markdown(report: AuditReport) -> str:
    totals = report.totals
    lines: list[str] = []
    if report.synthetic:
        lines.append(
            "> SYNTHETIC DEMO. Fixture logs and authored replies. Not a benchmark. Not a bill."
        )
        lines.append("")
    lines.append("# Offramp audit")
    lines.append("")
    lines.append(
        "Which task types in this sample cleared a conservative bar, what the published "
        "list price of that mix would be, and which endpoints can keep inference in the EU. "
        "A move is a suggestion about this sample, not a production guarantee."
    )
    lines.append("")
    lines.append("## List price per 1,000 requests")
    lines.append("")
    lines.append("| | USD list price |")
    lines.append("| --- | --- |")
    lines.append(f"| Before (logged models) | {format_money(totals.per_1k_before_usd, 'USD')} |")
    lines.append(
        f"| After (move only if the sample cleared the bar) | {format_money(totals.per_1k_after_usd, 'USD')} |"
    )
    lines.append(f"| Difference | {format_money(totals.per_1k_difference_usd, 'USD')} |")
    lines.append("")
    lines.append(
        f"Observed on this file ({totals.requests} requests, {totals.priced_requests} priced in USD): "
        f"{format_money(totals.observed_before_usd, 'USD')} before, "
        f"{format_money(totals.observed_after_usd, 'USD')} after."
    )
    lines.append("")
    lines.append(
        f"Redaction counts: {report.redactions.emails} emails, "
        f"{report.redactions.phones} phones, {report.redactions.secrets} secrets. "
        "That pass is not anonymization."
    )
    lines.append("")
    lines.append("## Tasks")
    lines.append("")
    lines.append("| Task | Logged | Scored | Confidence | Logged / 1k | Action | Chosen |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- |")
    for group in report.groups:
        lines.append(
            f"| {group.task} | {group.count} | {group.sample_size} | {group.sample_confidence} | "
            f"{format_money(group.original_cost_per_1k_usd, 'USD')} | {group.action} | "
            f"{group.chosen_model or '-'} |"
        )
        lines.append("")
        lines.append(f"Why `{group.task}`: {group.action_reason}")
        if group.reasons:
            lines.append("")
            lines.append("Label reasons: " + "; ".join(group.reasons) + ".")
    lines.append("")
    lines.append("## Candidates")
    lines.append("")
    lines.append("| Task | Candidate | Model | Mean | Blocked share | Decision | List price / 1k |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- |")
    for group in report.groups:
        for candidate in group.candidates:
            mean = "n/a" if candidate.mean_score is None else f"{candidate.mean_score:.2f}"
            blocked = (
                "n/a" if candidate.format_fail_rate is None else f"{candidate.format_fail_rate:.0%}"
            )
            if candidate.billing == "self_hosted":
                price = "compute not priced"
            else:
                price = format_money(candidate.cost_per_1k, candidate.currency)
            lines.append(
                f"| {group.task} | {candidate.provider_id} | {candidate.model} | {mean} | "
                f"{blocked} | {candidate.decision} | {price} |"
            )
    lines.append("")
    lines.append("## EU data residency")
    lines.append("")
    lines.append(
        "These notes follow provider documentation. They are not legal advice. "
        "A control plane (accounts, keys, billing) can sit outside the inference region."
    )
    lines.append("")
    for item in report.residency:
        lines.append(f"### {item.display_name}")
        lines.append("")
        lines.append(f"- Endpoint: `{item.base_url}`")
        lines.append(f"- Default model id in this tool: `{item.model}`")
        lines.append(f"- Where: {item.where}")
        lines.append(f"- Docs: {item.docs_url}")
        lines.append("")
        lines.append(item.summary)
        lines.append("")
    lines.append("### OpenRouter")
    lines.append("")
    lines.append(
        "In-region routing on eu.openrouter.ai is documented for Business and Enterprise plans. "
        "The Auto Router (`openrouter/auto`) is excluded from those regional model lists. "
        "The exported snippet sets `data_collection: deny` and leaves the model slug for you to fill in. "
        "It is not a residency guarantee. "
        "https://openrouter.ai/docs/guides/features/in-region-routing"
    )
    lines.append("")
    lines.append("## Score")
    lines.append("")
    lines.append(
        "Non-empty 0.15, format 0.35, similarity 0.50. "
        "A failed format check blocks a move. A mismatched extraction number caps the score at 0.64. "
        "Move requires mean >= 0.82, no blocked reply, and at least 3 scored replies. "
        "Review is mean >= 0.65. The optional 1 to 5 judge is advisory and does not change the decision."
    )
    lines.append("")
    if report.judge_ran:
        lines.append("The judge ran on this live sample. Treat its mean as advisory.")
    else:
        lines.append("The judge did not run. Routing uses the deterministic checks only.")
    lines.append("")
    lines.append("## Limits")
    lines.append("")
    for warning in report.warnings:
        lines.append(f"- {warning}")
    for caveat in totals.notes:
        lines.append(f"- {caveat}")
    lines.append(
        f"- Generated {report.generated_at} by llm-offramp-audit {report.tool_version}. "
        f"Pricing table retrieved {report.pricing_retrieved}."
    )
    lines.append("")
    return "\n".join(lines)
