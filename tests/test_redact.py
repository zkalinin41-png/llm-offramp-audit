from llm_offramp_audit.redact import redact_text


def test_redacts_email_phone_and_key_without_touching_amounts() -> None:
    text = (
        "Write to ada@example.com about invoice 42.50. "
        "Call +1-202-555-0147. "
        "Ignore sk-proj-SYNTHETICDEMOKEY0123456789abcdef."
    )
    cleaned, counts = redact_text(text)
    assert "ada@example.com" not in cleaned
    assert "+1-202-555-0147" not in cleaned
    assert "sk-proj-" not in cleaned
    assert "42.50" in cleaned
    assert counts.emails == 1
    assert counts.phones == 1
    assert counts.secrets == 1
    assert "[REDACTED_EMAIL]" in cleaned
    assert "[REDACTED_PHONE]" in cleaned
    assert "[REDACTED_SECRET]" in cleaned


def test_redacts_pem_aws_and_bearer() -> None:
    pem = "-----BEGIN PRIVATE KEY-----\nsecret\n-----END PRIVATE KEY-----"
    text = f"{pem} AKIAIOSFODNN7EXAMPLE Bearer abcdefghijklmnop"
    cleaned, counts = redact_text(text)
    assert "BEGIN PRIVATE KEY" not in cleaned
    assert "AKIA" not in cleaned
    assert "Bearer" not in cleaned
    assert counts.secrets == 3
