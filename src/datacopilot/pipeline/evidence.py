"""Evidence for the LLM prompt (Module 6): domain notes + exact values for names in the question.

One place builds the hint so the API (service.py) and the evaluation (eval_questions.py) send the
same prompt. Modes: "none" (Module 4/5 prompt), "notes" (domain notes only), "notes+lookup" (both).
"""
from datacopilot.pipeline.domain_notes import build_evidence, notes_for
from datacopilot.pipeline.value_lookup import Match, ValueIndex, hint_text

MODES = ("none", "notes", "notes+lookup")


def question_evidence(dataset: str, question: str, index: ValueIndex | None = None,
                      mode: str = "notes+lookup") -> tuple[str | None, list[Match]]:
    """(evidence text or None, name matches) for one question."""
    if mode not in MODES:
        raise ValueError(f"evidence mode must be one of {MODES}")
    if mode == "none":
        return None, []
    matches = index.lookup(question) if (mode == "notes+lookup" and index is not None) else []
    return build_evidence(notes_for(dataset), hint_text(matches)), matches
