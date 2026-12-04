"""Turn sample scores into a conservative move / review / keep label.

Self-hosted API price is not treated as a saving. EUR prices stay out of the USD
headline unless pricing.yaml sets eur_to_usd.
"""

from __future__ import annotations

from llm_offramp_audit.models import CandidateResult, SampleScore

MOVE_THRESHOLD = 0.82
REVIEW_THRESHOLD = 0.65
MIN_SAMPLE = 3


def decide_candidate(samples: tuple[SampleScore, ...]) -> str:
    if len(samples) < MIN_SAMPLE:
        return "insufficient"
    mean = sum(sample.score for sample in samples) / len(samples)
    blocked = any(sample.capped or sample.format_score < 0.999 for sample in samples)
    if blocked:
        return "review" if mean >= REVIEW_THRESHOLD else "keep"
    if mean >= MOVE_THRESHOLD:
        return "move"
    if mean >= REVIEW_THRESHOLD:
        return "review"
    return "keep"


def choose_action(
    candidates: tuple[CandidateResult, ...],
) -> tuple[str, str, str | None, str | None]:
    """Pick a USD API candidate that cleared the bar, if any.

    Returns action, reason, provider id, model.
    """

    if candidates and all(candidate.decision == "not_scored" for candidate in candidates):
        return (
            "not_scored",
            "Dry run: requests were grouped and priced, not replayed. No quality claim.",
            None,
            None,
        )
    movers = [
        candidate
        for candidate in candidates
        if candidate.decision == "move" and candidate.billing == "api_usd"
    ]
    priced = [candidate for candidate in movers if candidate.cost_per_1k is not None]
    if priced:
        chosen = min(priced, key=lambda candidate: candidate.cost_per_1k or 0.0)
        return (
            "move",
            (
                f"{chosen.provider_id} cleared the sample bar and has a USD list price. "
                "Any format failure blocks this path; none fired on the scored sample."
            ),
            chosen.provider_id,
            chosen.model,
        )
    eur_movers = [
        candidate
        for candidate in candidates
        if candidate.decision == "move" and candidate.billing == "api_eur"
    ]
    if eur_movers:
        chosen = eur_movers[0]
        return (
            "review",
            (
                f"{chosen.provider_id} cleared the sample bar, but its list price is in "
                f"{chosen.currency}. Set eur_to_usd in pricing.yaml before counting it as a USD saving. "
                "Left on the logged model for the headline difference."
            ),
            None,
            None,
        )
    local = [
        candidate
        for candidate in candidates
        if candidate.decision == "move" and candidate.billing == "self_hosted"
    ]
    if local:
        names = ", ".join(candidate.provider_id for candidate in local)
        return (
            "review",
            (
                f"{names} cleared the sample bar, but a zero API price is not a measured saving. "
                "Compute, power, and operations are not in the pricing table. "
                "Left on the logged model for the headline difference."
            ),
            None,
            None,
        )
    if any(candidate.decision == "review" for candidate in candidates):
        return (
            "review",
            "At least one candidate is in the review band, or a check blocked an automatic move.",
            None,
            None,
        )
    if any(candidate.decision == "insufficient" for candidate in candidates):
        return (
            "insufficient",
            "Fewer than 3 scored replies. Not enough to suggest a move.",
            None,
            None,
        )
    if not candidates:
        return (
            "not_scored",
            "Dry run: requests were grouped and priced, not replayed. No quality claim.",
            None,
            None,
        )
    return (
        "keep",
        "No candidate cleared the move bar on this sample. Keep the logged model.",
        None,
        None,
    )
