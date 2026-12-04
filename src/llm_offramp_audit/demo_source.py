"""Authoring source for the synthetic demo. Runtime reads the materialized JSON, not this module.

Regenerate with: python -m llm_offramp_audit.demo_source
The replies are written by hand (or by these deterministic transforms of the logged text).
They are not model output.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_SYSTEM = "SYNTHETIC fixture. Do not treat this as real customer data."

_SUMMARIES: tuple[tuple[str, str], ...] = (
    (
        "Northwind Fixture Co shipped 120 crates in the quarter, and 4 of them were delayed by a dock strike. "
        "The spare-parts backlog was 15 units. No customer credits were issued. "
        "The board asked for a recount in May, limited to Dock C.",
        "A fixture company moved crates last quarter. A few were late, some spare parts were still missing, "
        "and someone asked for a later recount.",
    ),
    (
        "The fixture catalog lists three kettle sizes, two lid colors, and a spare gasket sold only in pairs. "
        "Warehouse B holds the gaskets. Warehouse A holds the kettles. "
        "A recount last winter found 11 extra gaskets and no missing kettles.",
        "The catalog has kettles, lids, and gaskets kept in two warehouses. "
        "A winter recount found extra gaskets.",
    ),
    (
        "Dock C closed for six hours after a fixture crane stopped. "
        "Crews moved 30 pallets by hand and left 8 pallets for the next shift. "
        "No injuries were logged. The crane part is a pulley, already on order.",
        "A crane stop closed one dock for part of a day. "
        "Some pallets moved by hand and a pulley was ordered.",
    ),
    (
        "The fixture loyalty note says repeat buyers get a paper coupon, not a code. "
        "Coupons expire after 30 days. Staff may not stack two coupons. "
        "The note also says the rule applies only to kettles, not to gaskets.",
        "Repeat buyers get a paper coupon with a 30 day limit. "
        "The rule is only for kettles and coupons do not stack.",
    ),
)

_REASONING = (
    "A fixture clerk counts crates in three rooms. Room A starts with 20 crates and sends 5 to room B. "
    "Room B starts with 8 crates, keeps the 5, and sends half of its new total to room C, rounding down. "
    "Room C starts with 3 crates. After the transfer, which room has the most crates, and by how many "
    "compared with the smallest room? Walk the arithmetic in order. Do not skip a room. "
    "The clerk then repeats the same transfers a second time using the new totals as the start. "
    "Say which room leads after the second pass, and list every intermediate total you used."
)


def build_logs() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    rows.extend(_extractions())
    rows.extend(_classifications())
    rows.extend(_summaries())
    rows.extend(_questions())
    rows.extend(_code())
    rows.extend(_reasoning())
    return rows


def build_logs_jsonl() -> str:
    lines: list[str] = []
    for row in build_logs():
        public = {key: value for key, value in row.items() if key != "task_hint"}
        lines.append(json.dumps(public, ensure_ascii=False) + "\n")
    return "".join(lines)


def build_replays() -> dict[str, dict[str, str]]:
    replays: dict[str, dict[str, str]] = {}
    for row in build_logs():
        response = str(row["response"])
        task = str(row["task_hint"])
        replays[str(row["id"])] = {
            "mistral-eu": _good(task, response),
            "scaleway-paris": _good(task, response),
            "ollama-local": _local(task, response),
            "hetzner-vllm": _weak(task, response),
        }
    return replays


def materialize(directory: Path | None = None) -> Path:
    target = directory or Path(__file__).resolve().parent / "data" / "demo"
    target.mkdir(parents=True, exist_ok=True)
    (target / "logs.jsonl").write_text(build_logs_jsonl(), encoding="utf-8")
    payload = {
        "synthetic": True,
        "note": (
            "Authored fixture replies for the offline demo. "
            "Not model output. Not a benchmark. Not a measured saving."
        ),
        "replies": build_replays(),
    }
    (target / "replays.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return target


def _record(
    *,
    record_id: str,
    task_hint: str,
    model: str,
    user: str,
    response: str,
    prompt_tokens: int,
    completion_tokens: int,
    latency_ms: int,
    minute: int,
) -> dict[str, Any]:
    return {
        "id": record_id,
        "synthetic": True,
        "task_hint": task_hint,
        "timestamp": f"2026-01-15T10:{minute:02d}:00Z",
        "model": model,
        "messages": [
            {"role": "system", "content": _SYSTEM},
            {"role": "user", "content": user},
        ],
        "response": response,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "latency_ms": latency_ms,
    }


def _extractions() -> list[dict[str, Any]]:
    bodies = [
        (
            "syn-extract-01",
            "Extract JSON with keys invoice_id, vendor, and total_eur from this fixture text: "
            "Invoice SYN-1001 from Northwind Fixture Co for 42.50 EUR.",
            {"invoice_id": "SYN-1001", "vendor": "Northwind Fixture Co", "total_eur": 42.5},
        ),
        (
            "syn-extract-02",
            "Extract JSON with keys ticket_id, priority, and age_hours from this fixture text: "
            "Ticket SYN-2002 is high priority and is 5 hours old.",
            {"ticket_id": "SYN-2002", "priority": "high", "age_hours": 5},
        ),
        (
            "syn-extract-03",
            "Extract JSON with keys name, city, and seats from this fixture text: "
            "Riley Fixture of Valletta booked 3 seats.",
            {"name": "Riley Fixture", "city": "Valletta", "seats": 3},
        ),
        (
            "syn-extract-04",
            "Extract JSON with keys shipment_id, delay_days, and hub from this fixture text: "
            "Shipment SYN-9 is 2 days late at Dock C.",
            {"shipment_id": "SYN-9", "delay_days": 2, "hub": "Dock C"},
        ),
    ]
    rows = []
    for index, (record_id, user, payload) in enumerate(bodies):
        rows.append(
            _record(
                record_id=record_id,
                task_hint="extraction",
                model="gpt-4o",
                user=user,
                response=json.dumps(payload, ensure_ascii=False),
                prompt_tokens=180,
                completion_tokens=60,
                latency_ms=820 + index * 15,
                minute=index,
            )
        )
    return rows


def _classifications() -> list[dict[str, Any]]:
    secret = "sk-proj-SYNTHETICDEMOKEY0123456789abcdef"
    bodies = [
        (
            "syn-class-01",
            "Classify the sentiment as one of: positive, negative, neutral. "
            "Review: The fixture kettle arrived on time and the lid fits.",
            "positive",
        ),
        (
            "syn-class-02",
            "Classify the sentiment as one of: positive, negative, neutral. "
            f"Review: The lid cracked. Write to ada@example.com and ignore the pasted key {secret}.",
            "negative",
        ),
        (
            "syn-class-03",
            "Classify the sentiment as one of: positive, negative, neutral. "
            "Review: The crate is grey and the label is printed.",
            "neutral",
        ),
        (
            "syn-class-04",
            "Classify the sentiment as one of: positive, negative, neutral. "
            "Review: The gasket set arrived a day early.",
            "positive",
        ),
    ]
    rows = []
    for index, (record_id, user, label) in enumerate(bodies):
        rows.append(
            _record(
                record_id=record_id,
                task_hint="classification",
                model="gpt-4o",
                user=user,
                response=label,
                prompt_tokens=90,
                completion_tokens=8,
                latency_ms=410 + index * 10,
                minute=10 + index,
            )
        )
    return rows


def _summaries() -> list[dict[str, Any]]:
    phone = "Call +1-202-555-0147 if a crate splits."
    rows = []
    for index, (original, _candidate) in enumerate(_SUMMARIES):
        user = "Summarize the following fixture note in a short paragraph.\n" + original
        if index == 1:
            user = user + " " + phone
        rows.append(
            _record(
                record_id=f"syn-sum-0{index + 1}",
                task_hint="summarization",
                model="gpt-4o",
                user=user,
                response=original,
                prompt_tokens=600,
                completion_tokens=120,
                latency_ms=1100 + index * 20,
                minute=20 + index,
            )
        )
    return rows


def _questions() -> list[dict[str, Any]]:
    pairs = [
        ("What time does the fixture warehouse close on weekdays?", "18:00 UTC."),
        ("How many spare gaskets did the winter recount find?", "11 extra gaskets."),
        ("Which dock held the late shipment SYN-9?", "Dock C."),
        ("Do fixture coupons stack?", "No. Staff may not stack two coupons."),
    ]
    rows = []
    for index, (question, answer) in enumerate(pairs):
        rows.append(
            _record(
                record_id=f"syn-qa-0{index + 1}",
                task_hint="short_qa",
                model="gpt-4o",
                user=question,
                response=answer,
                prompt_tokens=40,
                completion_tokens=30,
                latency_ms=300 + index * 5,
                minute=30 + index,
            )
        )
    return rows


def _code() -> list[dict[str, Any]]:
    names = ("normalize_invoice", "crate_weight", "label_priority", "dock_eta")
    rows = []
    for index, name in enumerate(names):
        user = (
            f"Implement a Python function `{name}` that reads a fixture string and returns a short string. "
            "Keep the function name exactly."
        )
        response = (
            f"def {name}(text: str) -> str:\n"
            f'    """SYNTHETIC fixture implementation."""\n'
            f"    return text.strip()\n"
        )
        rows.append(
            _record(
                record_id=f"syn-code-0{index + 1}",
                task_hint="code",
                model="gpt-4.1",
                user=user,
                response=response,
                prompt_tokens=350,
                completion_tokens=220,
                latency_ms=1600 + index * 25,
                minute=40 + index,
            )
        )
    return rows


def _reasoning() -> list[dict[str, Any]]:
    rows = []
    for index in range(4):
        rows.append(
            _record(
                record_id=f"syn-reason-0{index + 1}",
                task_hint="long_reasoning",
                model="gpt-4o",
                user="Reason step by step. " + _REASONING,
                response=_reasoning_answer(index),
                prompt_tokens=900,
                completion_tokens=500,
                latency_ms=2400 + index * 30,
                minute=50 + index,
            )
        )
    return rows


def _reasoning_answer(index: int) -> str:
    return (
        f"Pass {index + 1}, first transfer. Room A starts at 20 and sends 5, so A has 15 and B has 13. "
        "Half of 13 rounding down is 6, so B keeps 7 and C goes from 3 to 9. "
        "C has the most, 9 against A's 15? Wait, recompute carefully: after the send, "
        "A is 15, B is 7, C is 9, so A still leads by 6 over B. "
        "Second pass starts from A 15, B 7, C 9. A sends 5, A is 10, B is 12. "
        "Half of 12 is 6, B keeps 6, C becomes 15. C leads with 15, which is 5 more than A at 10 "
        "and 9 more than B at 6. The intermediate totals are A15 B13, then A15 B7 C9, "
        "then A10 B12 C9, then A10 B6 C15. This is a fixture walkthrough, not a general method."
    )


def _good(task: str, response: str) -> str:
    if task == "extraction":
        return json.dumps(json.loads(response), indent=2, ensure_ascii=False)
    if task == "summarization":
        for original, candidate in _SUMMARIES:
            if response == original:
                return candidate
        raise KeyError("summary reply missing")
    if task == "code":
        return "def fixture_stub():\n    return None\n"
    if task == "long_reasoning":
        return "The fixture stops here."
    return response.strip()


def _local(task: str, response: str) -> str:
    if task == "extraction":
        return _bump_numbers(response)
    if task == "classification":
        return response.strip()
    if task == "short_qa":
        return "A fixture reply that does not answer the question."
    if task == "summarization":
        return "Short fixture line."
    if task == "code":
        return "def fixture_stub():\n    return None\n"
    return "The fixture stops here."


def _weak(task: str, response: str) -> str:
    if task == "classification":
        return response.strip()
    if task == "extraction":
        return "Not JSON. Fixture prose only."
    if task == "short_qa":
        return "Unknown."
    if task == "summarization":
        return "Short fixture line."
    if task == "code":
        return "def fixture_stub():\n    return None\n"
    return "The fixture stops here."


def _bump_numbers(text: str) -> str:
    def walk(node: Any) -> Any:
        if isinstance(node, bool) or node is None:
            return node
        if isinstance(node, (int, float)):
            return node + 1
        if isinstance(node, dict):
            return {key: walk(value) for key, value in node.items()}
        if isinstance(node, list):
            return [walk(value) for value in node]
        return node

    return json.dumps(walk(json.loads(text)), ensure_ascii=False)


if __name__ == "__main__":
    path = materialize()
    print(f"wrote {path}")
