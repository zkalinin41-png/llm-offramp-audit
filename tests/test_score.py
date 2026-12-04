import json

from llm_offramp_audit.decide import decide_candidate
from llm_offramp_audit.models import LogRecord, Message
from llm_offramp_audit.score import score_pair


def _record(task_response: str, user: str = "Extract JSON with keys a and n.") -> LogRecord:
    return LogRecord(
        id="r",
        model="gpt-4o",
        messages=(Message("user", user),),
        response=task_response,
        prompt_tokens=10,
        completion_tokens=10,
        latency_ms=None,
        source_format="test",
        tokens_estimated=False,
    )


def test_matching_json_scores_full() -> None:
    original = json.dumps({"a": "x", "n": 1})
    candidate = json.dumps({"n": 1, "a": "x"}, indent=2)
    scored = score_pair("extraction", _record(original), candidate, "mistral-eu")
    assert scored.score == 1.0
    assert scored.capped is False


def test_wrong_number_cannot_clear_the_move_bar() -> None:
    original = json.dumps({"a": "x", "n": 1})
    candidate = json.dumps({"a": "x", "n": 99})
    scored = score_pair("extraction", _record(original), candidate, "ollama-local")
    assert scored.score <= 0.64
    assert scored.capped is True
    assert decide_candidate((scored,) * 4) == "keep"


def test_invalid_json_is_blocked() -> None:
    scored = score_pair(
        "extraction",
        _record(json.dumps({"a": "x", "n": 1})),
        "not json",
        "hetzner-vllm",
    )
    assert scored.format_score == 0.0
    assert scored.score <= 0.55


def test_classification_label_folding() -> None:
    record = _record("positive", user="Classify the sentiment as one of: positive, negative.")
    scored = score_pair("classification", record, "Positive.", "mistral-eu")
    assert scored.score == 1.0


def test_missing_function_name_blocks_code() -> None:
    user = "Implement a Python function `normalize_invoice` and keep the name."
    original = "def normalize_invoice(text: str) -> str:\n    return text\n"
    record = _record(original, user=user)
    scored = score_pair("code", record, "def fixture_stub():\n    return None\n", "mistral-eu")
    assert scored.capped is True
    assert decide_candidate((scored,) * 4) == "keep"


def test_fewer_than_three_samples_is_insufficient() -> None:
    scored = score_pair("classification", _record("positive", user="Classify."), "positive", "x")
    assert decide_candidate((scored, scored)) == "insufficient"
