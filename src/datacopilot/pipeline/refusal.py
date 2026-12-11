"""Why a question was refused, in plain words, and which dataset fits it better (Module 8, I-10).

Uses only what the answerability gate already computes (features.analyse_question): write verbs,
years outside the data, outside-knowledge cues, opinion words and words that match no column or value.
No new model: the reasons explain the gate's inputs; they never change its decision.
"""
import re
from collections.abc import Sequence
from dataclasses import dataclass

from datacopilot.pipeline.features import WRITE_VERBS, QuestionAnalysis
from datacopilot.pipeline.value_lookup import Match, normalize

MAX_WORDS_SHOWN = 3
# Suggest another dataset only when the gate is fairly sure about it. Chosen on the dev check
# (scripts/eval_refusals.py, 2026-12-11): at P >= 0.5 13 of 253 refused dev questions got a wrong
# suggestion (5.1%); at 0.8, 2 (0.8%), while right suggestions fell from 139 to 112.
SUGGESTION_MIN_P = 0.8
# Words never named as "don't match": Hinglish fillers the gate's marker list misses, and words that
# belong to a write request (already explained by its own reason).
NOT_NAMED = frozenset("""
kon koi hoti hota hote hui baar wala wali wale kitni kitna kitne raha rahe rahi tha thi the
row rows table tables record records column columns data
""".split()) | WRITE_VERBS
# Hinglish write requests the gate's English verb list doesn't cover ("Bihar ke records hata do").
# Used for the reason only; the gate's features are unchanged.
HINGLISH_WRITE_RE = re.compile(
    r"\b(hata|mita|badal|nikal)\s*(do|dijiye|dena|de)\b|\b(hatao|mitao|badlo|nikalo)\b", re.IGNORECASE)
MAX_REASONS_SHOWN = 2
MAX_DID_YOU_MEAN = 2   # stored values offered per unmatched word
# Codes in priority order (the first one found is the main reason).
CODES = ("write_request", "out_of_range", "outside_knowledge", "opinion", "no_match", "unclear")


@dataclass(frozen=True)
class Reason:
    """One reason for a refusal: a stable code, a sentence for the user, and the words it rests on."""

    code: str
    text: str
    words: tuple[str, ...] = ()
    did_you_mean: tuple[str, ...] = ()   # stored values close to the words (no_match only)

    def as_dict(self) -> dict:
        return {"code": self.code, "text": self.text, "words": list(self.words),
                "did_you_mean": list(self.did_you_mean)}


def _quoted(words) -> str:
    return ", ".join(f"'{w}'" for w in words)


def did_you_mean(words: Sequence[str], matches: Sequence[Match]) -> tuple[str, ...]:
    """Stored values the name lookup found for `words` (case and accents ignored), most rows first."""
    found: list[str] = []
    for w in words:
        key = normalize(w)
        hits = sorted((m for m in matches if key in m.words), key=lambda m: -m.rows)
        found += [m.value for m in hits[:MAX_DID_YOU_MEAN]]
    return tuple(dict.fromkeys(found))


def refusal_reasons(analysis: QuestionAnalysis, dataset: str, question: str = "",
                    matches: Sequence[Match] = ()) -> list[Reason]:
    """All reasons that apply, most important first; `unclear` only when nothing else does.

    `question` (optional) lets Hinglish write phrases count as a write request. `matches` (the name
    lookup's result for the question) adds "Did you mean ...?" to the no-match reason when an
    unmatched word is a stored value written differently ("perez" -> 'Sergio Pérez').
    """
    reasons: list[Reason] = []
    write = tuple(dict.fromkeys(analysis.write_verbs))
    if not write and question:
        write = tuple(dict.fromkeys(m.group(0).lower() for m in HINGLISH_WRITE_RE.finditer(question)))
    if write:
        reasons.append(Reason("write_request",
                              "DataCopilot only reads data; it can't delete, change or add rows.", write))
    if analysis.year_min is not None and analysis.year_max is not None:
        outside = tuple(dict.fromkeys(y for y in analysis.years
                                      if y < analysis.year_min or y > analysis.year_max))
        if outside:
            years = ", ".join(str(y) for y in outside)
            reasons.append(Reason("out_of_range",
                                  f"The {dataset} data covers {analysis.year_min}-{analysis.year_max}; "
                                  f"{years} is outside that range.", tuple(str(y) for y in outside)))
    if analysis.external_cues:
        cues = tuple(dict.fromkeys(analysis.external_cues))[:MAX_WORDS_SHOWN]
        reasons.append(Reason("outside_knowledge",
                              f"This needs facts that aren't in the data ({_quoted(cues)}).", cues))
    if analysis.opinion_words:
        words = tuple(dict.fromkeys(analysis.opinion_words))[:MAX_WORDS_SHOWN]
        reasons.append(Reason("opinion",
                              f"Words like {_quoted(words)} ask for an opinion; the data can answer "
                              "measurable questions (for example: most wins, highest total).", words))
    named = tuple(dict.fromkeys(w for w in analysis.unmatched_words if w not in NOT_NAMED))
    if named and not write:
        words = named[:MAX_WORDS_SHOWN]
        close = did_you_mean(words, matches)
        hint = (f" Did you mean {' or '.join(f"'{v}'" for v in close)}?" if close
                else " Try the words the data uses (see the dataset description).")
        reasons.append(Reason("no_match",
                              f"These words don't match any column or value in the {dataset} data: "
                              f"{_quoted(words)}.{hint}", words, close))
    if not reasons:
        reasons.append(Reason("unclear", f"The question doesn't look answerable from the {dataset} data."))
    return reasons


def suggest_dataset(scores: dict[str, float], current: str, min_p: float = SUGGESTION_MIN_P,
                    reasons: list[Reason] | None = None) -> tuple[str, float] | None:
    """(dataset, P) to suggest instead of `current`, or None.

    A dataset is suggested only if its P is at least `min_p` and higher than the current dataset's,
    and never for a write request (no dataset accepts those).
    """
    if reasons and any(r.code == "write_request" for r in reasons):
        return None
    others = [(p, name) for name, p in scores.items() if name != current]
    if not others:
        return None
    p, name = max(others)
    if p >= min_p and p > scores.get(current, 0.0):
        return name, p
    return None


def refusal_message(dataset: str, reasons: list[Reason], suggestion: tuple[str, float] | None) -> str:
    """The text shown for a refusal: the suggestion first (most useful), then at most MAX_REASONS_SHOWN reasons."""
    parts = [f"This looks like a question for the {suggestion[0]} dataset."] if suggestion else []
    parts += [r.text for r in reasons[:MAX_REASONS_SHOWN]]
    return " ".join(parts)
