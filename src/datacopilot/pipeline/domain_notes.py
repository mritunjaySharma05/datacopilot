"""Per-dataset domain notes added to the LLM prompt (Module 6).

Short, fixed facts about how a dataset encodes things that its column names do not say
(e.g. which IPL match is the final). They are passed to the prompt through the same
`evidence` argument BIRD uses, so the prompt template, validator and retry stay unchanged.

Provenance (recorded for the Module 6 report):
- The IPL final / champion note was written from a data check on 2026-11-23, before the dev set.
- The other notes (NULL extras, F1 race results vs standings, laps and pit stops for races only)
  were written on 2026-12-06 AFTER seeing failures on the Module 6 dev set. Dev-set gains from
  them are therefore optimistic; the unbiased number is the post-freeze test-split check (D3).
- The olist category note (Module 8, I-12) was written on 2026-12-11 from a UAT observation
  (categories shown in Portuguese), not from dev failures.
"""

NOTES: dict[str, tuple[str, ...]] = {
    "olist": (
        "Product categories are stored in Portuguese in products.product_category_name. To show a "
        "category, LEFT JOIN product_category_name_translation USING (product_category_name) and select "
        "COALESCE(product_category_name_english, product_category_name) (2 categories have no translation).",
    ),
    "ipl": (
        "Playoff matches have match_number NULL; league matches are numbered. A season's final is "
        "its last match by date (the only match on that date). The season champion is "
        "COALESCE(winner, eliminator) of the final; the runner-up is the other team in the final.",
        "In ipl_deliveries the extras columns (wides, noballs, byes, legbyes, penalty) are NULL when "
        "there was no such extra, not 0. A ball faced by the striker is any delivery that is not a wide.",
    ),
    "f1": (
        "Race results are in f1_session_results; session_type 'R' is the Grand Prix race ('SR' sprint, "
        "'Q1'-'Q3' qualifying, 'FP1'-'FP3' practice). A race win is position = 1 in a session_type 'R' "
        "row. f1_driver_standings and f1_team_standings are championship standings after each round "
        "(is_latest = the final standings of a season), not race results.",
        "f1_laps and f1_pit_stops also contain sprint sessions; for Grand Prix races filter "
        "session_type = 'R'.",
    ),
}


def notes_for(dataset: str) -> list[str]:
    """Domain notes for a dataset (empty list if it has none)."""
    return list(NOTES.get(dataset, ()))


def build_evidence(*parts: list[str] | str | None) -> str | None:
    """Join non-empty note lists / strings into one evidence text for the prompt (None if empty)."""
    lines: list[str] = []
    for part in parts:
        if not part:
            continue
        lines += [part] if isinstance(part, str) else [p for p in part if p]
    return "\n".join(lines) or None
