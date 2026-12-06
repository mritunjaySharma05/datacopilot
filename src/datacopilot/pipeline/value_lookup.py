"""Name lookup before the LLM (Module 6): map words in the question to exact values in the data.

Questions name players, teams and places the way people say them ("kohli", "Virat Kohli",
"perez"), while the data stores them as recorded ("V Kohli", "Sergio Pérez"). For each dataset
a fixed list of entity columns is indexed once (distinct value -> row count). Each question word
that is not a stop word or a schema word is matched as a whole word, ignoring case and accents,
against those values; the matches are given to the LLM as a hint with the exact strings to use.

Limits: first names that the data does not store ("rohit" vs "RG Sharma") cannot be matched, and a
surname shared by several players returns several candidates (ranked by how often they occur).
"""
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field

from datacopilot.pipeline.features import (
    ANALYSIS_WORDS, DOMAIN_WORDS, HINGLISH_MARKERS, STOPWORDS, TIME_WORDS, UNIT_WORDS, schema_tokens, stem,
)

# Columns holding names of players, teams, places and categories, per dataset.
ENTITY_COLUMNS: dict[str, dict[str, tuple[str, ...]]] = {
    "ipl": {
        "ipl_deliveries": ("striker", "non_striker", "bowler", "player_dismissed", "fielder_1"),
        "ipl_matches": ("player_of_match", "team1", "team2", "venue", "city"),
    },
    "f1": {
        "f1_session_results": ("driver_name", "team_name"),
        "f1_races": ("race_name", "circuit_name", "locality", "country"),
    },
    "crop": {"crop_production": ("state_name", "district_name", "crop", "season")},
    "olist": {
        "customers": ("customer_city", "customer_state"),
        "sellers": ("seller_city", "seller_state"),
        "products": ("product_category_name_english",),
    },
}
MIN_WORD_LEN = 3
MAX_VALUES_PER_WORD = 5
MAX_COLUMN_SHARE = 0.2  # a word in more than 20% of a column's values ("grand", "stadium") is not a name
_WORD = re.compile(r"[a-z0-9]+")
_SKIP = STOPWORDS | ANALYSIS_WORDS | TIME_WORDS | UNIT_WORDS | DOMAIN_WORDS | HINGLISH_MARKERS


def normalize(text: str) -> str:
    """Lowercase and strip accents: 'Sergio Pérez' -> 'sergio perez'."""
    decomposed = unicodedata.normalize("NFKD", str(text))
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def words(text: str) -> list[str]:
    return _WORD.findall(normalize(text))


@dataclass(frozen=True)
class Match:
    """One value in the data that matches question words."""

    words: tuple[str, ...]          # the question words found in the value
    value: str                      # the exact stored string
    columns: tuple[str, ...]        # "table.column" where the value occurs
    rows: int                       # rows with this value, over all those columns


@dataclass
class ValueIndex:
    """Distinct values of a dataset's entity columns, searchable by normalized word."""

    # word -> {value: {"table.column": rows}}
    by_word: dict[str, dict[str, dict[str, int]]] = field(default_factory=lambda: defaultdict(dict))
    schema_words: frozenset = frozenset()
    generic_words: set = field(default_factory=set)  # too common in some column to identify a name

    def add(self, table: str, column: str, counts: list[tuple[object, int]]) -> None:
        """Index one column from (value, row count) pairs."""
        values = [(str(v), int(n)) for v, n in counts if v is not None and str(v).strip()]
        per_word: dict[str, list[tuple[str, int]]] = defaultdict(list)
        for value, n in values:
            for w in set(words(value)):
                per_word[w].append((value, n))
        limit = max(1, int(MAX_COLUMN_SHARE * len(values)))
        for w, hits in per_word.items():
            if len(values) >= 5 and len(hits) > limit:
                self.generic_words.add(w)
            for value, n in hits:
                self.by_word[w].setdefault(value, {})[f"{table}.{column}"] = n

    def _candidates(self, w: str) -> dict[str, dict[str, int]]:
        if (len(w) < MIN_WORD_LEN or w.isdigit() or w in _SKIP or w in self.generic_words
                or stem(w) in self.schema_words):
            return {}
        return self.by_word.get(w, {})

    def lookup(self, question: str) -> list[Match]:
        """Values for the question's name words: each value once, best first, at most MAX_VALUES_PER_WORD per word.

        Neighbouring words that both match are treated as one name. If some values contain both words,
        only those are kept ("Mumbai Indians" -> the team, not the city). If none do, the earlier word is
        dropped: names are written surname-last and the data often stores only the surname with initials
        ("Virat Kohli" -> 'V Kohli' via 'kohli', not 'Virat Singh' via 'virat').
        """
        seq = words(question)
        q_words = list(dict.fromkeys(seq))
        cands = {w: dict(self._candidates(w)) for w in q_words}
        allowed: dict[str, set[str] | None] = {w: None for w in q_words}  # None = no restriction
        for a, b in zip(seq, seq[1:]):
            if a == b or not cands[a] or not cands[b]:
                continue
            joint = set(cands[a]) & set(cands[b])
            if joint:
                for w in (a, b):
                    allowed[w] = joint if allowed[w] is None else allowed[w] & joint
            else:
                allowed[a] = set()
        chosen: dict[str, set[str]] = {}
        for w in q_words:
            values = set(cands[w]) if allowed[w] is None else set(cands[w]) & allowed[w]
            if values:
                ranked = sorted(values, key=lambda v: (-sum(cands[w][v].values()), v))
                chosen[w] = set(ranked[:MAX_VALUES_PER_WORD])
        out: dict[str, Match] = {}
        for w, values in chosen.items():
            for v in values:
                cols = cands[w][v]
                prev = out.get(v)
                found = tuple(sorted(set(prev.words if prev else ()) | {w}, key=q_words.index))
                out[v] = Match(found, v, tuple(sorted(cols)), sum(cols.values()))
        return sorted(out.values(), key=lambda m: (-len(m.words), q_words.index(m.words[0]), -m.rows, m.value))


def build_index(conn, dataset: str, schema: dict[str, list[dict]]) -> ValueIndex:
    """Index the dataset's entity columns from an open DuckDB / SQLite connection."""
    index = ValueIndex(schema_words=frozenset(schema_tokens(schema)))
    present = {t: {c["name"] for c in cols} for t, cols in schema.items()}
    for table, columns in ENTITY_COLUMNS.get(dataset, {}).items():
        for column in columns:
            if column not in present.get(table, set()):
                continue
            rows = conn.execute(f'SELECT "{column}", COUNT(*) FROM "{table}" GROUP BY "{column}"').fetchall()
            index.add(table, column, rows)
    return index


def hint_text(matches: list[Match]) -> str | None:
    """Prompt hint with the exact stored values per question word, most frequent first (None if no match)."""
    if not matches:
        return None
    per_word: dict[str, list[Match]] = defaultdict(list)
    for m in matches:
        per_word[" ".join(m.words)].append(m)
    parts = [f"'{w}' -> " + ", ".join(f"'{m.value}' ({m.rows} rows)" for m in sorted(ms, key=lambda m: -m.rows))
             for w, ms in per_word.items()]
    return ("Exact values in the data for names in the question (use these strings in SQL; if several are "
            "listed, pick the one the question means): " + "; ".join(parts) + ".")
