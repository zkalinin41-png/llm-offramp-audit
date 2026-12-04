from llm_offramp_audit.classify import classify
from llm_offramp_audit.models import Message


def _label(text: str) -> str:
    return classify((Message("user", text),)).task


def test_keyword_labels() -> None:
    assert _label("Extract JSON with keys invoice_id and total from this text.") == "extraction"
    assert (
        _label("Classify the sentiment as one of: positive, negative, neutral.") == "classification"
    )
    assert _label("Summarize the following fixture note about crates.") == "summarization"
    assert _label("Implement a Python function `crate_weight` that returns a string.") == "code"
    assert _label("Reason step by step through the crate transfers.") == "long_reasoning"
    assert _label("What time does the fixture warehouse close?") == "short_qa"


def test_embedding_does_not_override_keywords() -> None:
    result = classify((Message("user", "Extract JSON with keys a and b from the note."),))
    assert result.task == "extraction"
    assert result.reasons[0].startswith("asks to extract")


def test_other_when_nothing_matches() -> None:
    result = classify((Message("user", "Hello there, this fixture has no task words at all."),))
    assert result.task == "other"
