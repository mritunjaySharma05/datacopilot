"""Tests for the Module 6 prompt evidence: domain notes, name lookup, and how they combine."""
import duckdb
import pytest

from datacopilot.pipeline.domain_notes import build_evidence, notes_for
from datacopilot.pipeline.evidence import question_evidence
from datacopilot.pipeline.value_lookup import ValueIndex, build_index, hint_text, normalize, words

PLAYERS = [("V Kohli", 700), ("T Kohli", 5), ("Virat Singh", 4), ("RG Sharma", 600), ("I Sharma", 50),
           ("Sandeep Sharma", 300), ("MS Dhoni", 400), ("Abhishek Sharma", 200), ("MM Sharma", 100),
           ("KV Sharma", 10), ("AB de Villiers", 300), ("CH Gayle", 280), ("SP Narine", 120), ("R Ashwin", 90),
           ("JJ Bumrah", 150), ("YS Chahal", 130), ("B Kumar", 110), ("PP Chawla", 100), ("A Mishra", 95),
           ("SK Raina", 330)] + [(f"P{i} Filler{i}", 10) for i in range(40)]  # realistic: surnames are rare
TEAMS = [("Mumbai Indians", 150), ("Chennai Super Kings", 140), ("Punjab Kings", 120), ("Delhi Capitals", 90),
         ("Kolkata Knight Riders", 130), ("Rajasthan Royals", 110)]
CITIES = [("Mumbai", 180), ("Navi Mumbai", 9), ("Chennai", 98), ("Delhi", 80), ("Kolkata", 77), ("Jaipur", 50),
          ("Hyderabad", 70), ("Bengaluru", 75), ("Pune", 30), ("Ahmedabad", 40), ("Lucknow", 20), ("Dharamsala", 10)]
VENUES = [("Wankhede Stadium", 120), ("Eden Gardens", 90), ("Feroz Shah Kotla Stadium", 80),
          ("MA Chidambaram Stadium", 85), ("Sawai Mansingh Stadium", 50)]


@pytest.fixture
def index():
    idx = ValueIndex(schema_words=frozenset({"striker", "bowler", "team", "venue", "city", "match", "run"}))
    idx.add("ipl_deliveries", "striker", PLAYERS)
    idx.add("ipl_matches", "team1", TEAMS)
    idx.add("ipl_matches", "city", CITIES)
    idx.add("ipl_matches", "venue", VENUES)
    return idx


def values(matches):
    return [m.value for m in matches]


def test_normalize_and_words_strip_case_and_accents():
    assert normalize("Sergio Pérez") == "sergio perez"
    assert words("Pérez's 2024 wins!") == ["perez", "s", "2024", "wins"]


def test_surname_matches_whole_word_ranked_by_rows(index):
    assert values(index.lookup("How many balls has kohli faced?")) == ["V Kohli", "T Kohli"]
    assert index.lookup("How many runs did KOHL score?") == []  # whole words only


def test_accent_insensitive_match():
    idx = ValueIndex()
    idx.add("f1_session_results", "driver_name", [("Sergio Pérez", 900), ("Max Verstappen", 1100),
                                                   ("Lewis Hamilton", 1200), ("Lando Norris", 800),
                                                   ("Carlos Sainz", 1000)])
    assert values(idx.lookup("How many races has Perez won?")) == ["Sergio Pérez"]


def test_full_name_keeps_the_surname_when_first_name_is_another_player(index):
    # 'virat' alone would match 'Virat Singh'; with 'kohli' next to it, only the Kohli values remain
    assert values(index.lookup("Virat Kohli IPL mein kitni baar out hue?")) == ["V Kohli", "T Kohli"]


def test_neighbouring_words_in_one_value_select_that_value(index):
    m = index.lookup("How many matches did Mumbai Indians win?")
    assert values(m) == ["Mumbai Indians"] and m[0].words == ("mumbai", "indians")
    # one word alone: every value containing it, most rows first
    assert values(index.lookup("How many matches were played in Mumbai?")) == ["Mumbai", "Mumbai Indians",
                                                                                "Navi Mumbai"]


def test_at_most_five_values_per_word(index):
    assert values(index.lookup("rohit sharma batting")) == ["RG Sharma", "Sandeep Sharma", "Abhishek Sharma",
                                                            "MM Sharma", "I Sharma"]


def test_generic_schema_and_stop_words_are_ignored(index):
    assert index.lookup("Which stadium hosted the most matches?") == []      # 'stadium' in >20% of venues
    assert index.lookup("Which team has the best striker?") == []           # schema words
    assert index.lookup("kitne matches mein") == []                         # Hinglish markers / stop words


def test_hint_text_lists_exact_values_and_none_without_matches(index):
    hint = hint_text(index.lookup("kohli ke runs"))
    assert "'kohli' -> 'V Kohli' (700 rows), 'T Kohli' (5 rows)" in hint and "exact" in hint.lower()
    assert hint_text([]) is None


def test_build_index_from_duckdb_only_existing_entity_columns():
    conn = duckdb.connect()
    conn.execute("CREATE TABLE ipl_matches AS SELECT * FROM (VALUES ('Mumbai Indians', 'Wankhede Stadium', 'X'),"
                 " ('Chennai Super Kings', 'Eden Gardens', 'Y')) t(team1, venue, toss_decision)")
    schema = {"ipl_matches": [{"name": "team1", "type": "VARCHAR"}, {"name": "venue", "type": "VARCHAR"},
                              {"name": "toss_decision", "type": "VARCHAR"}]}
    idx = build_index(conn, "ipl", schema)
    assert values(idx.lookup("eden gardens matches")) == ["Eden Gardens"]
    assert idx.lookup("toss decision") == []


# ---------- domain notes and combined evidence ----------

def test_notes_for_datasets():
    ipl = " ".join(notes_for("ipl"))
    assert "match_number NULL" in ipl and "COALESCE(winner, eliminator)" in ipl and "NULL when" in ipl
    f1 = " ".join(notes_for("f1"))
    assert "session_type 'R'" in f1 and "standings" in f1 and "f1_pit_stops" in f1
    assert notes_for("crop") == [] and notes_for("unknown") == []


def test_build_evidence_joins_parts_and_returns_none_when_empty():
    assert build_evidence(["a", ""], None, "b") == "a\nb"
    assert build_evidence([], None, "") is None


def test_question_evidence_modes(index):
    assert question_evidence("ipl", "kohli runs?", index, "none") == (None, [])
    text, matches = question_evidence("ipl", "kohli runs?", index, "notes")
    assert "match_number NULL" in text and "V Kohli" not in text and matches == []
    text, matches = question_evidence("ipl", "kohli runs?", index, "notes+lookup")
    assert "match_number NULL" in text and "'V Kohli'" in text and values(matches) == ["V Kohli", "T Kohli"]
    text, _ = question_evidence("crop", "Kerala districts?", ValueIndex(), "notes+lookup")
    assert text is None
    with pytest.raises(ValueError):
        question_evidence("ipl", "q", index, "everything")
