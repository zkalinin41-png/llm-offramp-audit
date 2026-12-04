"""Text shown to a person running the audit. Kept here so tests can lock the wording."""

ANONYMIZE_WARNING = """\
WARNING: anonymize logs before you audit them.
This tool redacts common emails, phone numbers, and key-shaped strings.
That pass is not a complete anonymizer, and it is not a legal basis for sending data anywhere.
Read the redacted sample before you pass --live. The default path makes no network calls.
"""

SYNTHETIC_NOTICE = """\
SYNTHETIC DEMO. The log and the candidate replies are fixtures shipped with this package.
No provider was contacted. Dollar figures are published list prices times those fixture token counts.
Do not quote them as a measured saving or as a model benchmark.
"""

NOT_A_BENCHMARK = (
    "Scores describe the replies in this run only. "
    "The demo replies were written as fixtures. They are not outputs of the named providers."
)
