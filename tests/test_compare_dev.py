"""Tests for scripts/compare_dev.py on hand-made dev runs."""
import importlib.util
import sys
from pathlib import Path

import pandas as pd
import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("compare_dev", SCRIPTS / "compare_dev.py")
cd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cd)

META = [("dev-001", "champion"), ("dev-002", "player_name"), ("dev-003", "player_name"), ("dev-004", "control")]


def run(results, hints=None):
    """results: list of (strict, relaxed, status) in META order."""
    rows = [{"id": i, "purpose": p, "language": "en", "dataset": "ipl", "question": f"q {i}?", "strict": s,
             "relaxed": r, "status": st, "pred_sql": "SELECT 1"} for (i, p), (s, r, st) in zip(META, results)]
    df = pd.DataFrame(rows)
    if hints is not None:
        df["name_hints"] = hints
    return df


BASE = run([(False, False, "wrong_result"), (False, False, "wrong_result"), (True, True, "correct"),
            (True, True, "correct")])
NOTES = run([(True, True, "correct"), (False, False, "validation_failed"), (True, True, "correct"),
             (True, True, "correct")])
LOOKUP = run([(True, True, "correct"), (True, True, "correct"), (True, True, "correct"), (False, True, "wrong_result")],
             hints=["", "kohli=V Kohli", "", None])
RUNS = {"baseline": BASE, "notes": NOTES, "notes+lookup": LOOKUP}


def test_combine_and_by_purpose():
    t = cd.combine(RUNS)
    assert t.columns[:5].tolist() == ["id", "purpose", "language", "dataset", "question"]
    p = cd.by_purpose(t, list(RUNS)).set_index("purpose")
    assert p.loc["player_name", "strict_baseline"] == 1 and p.loc["player_name", "strict_notes+lookup"] == 2
    assert p.loc["all", "n"] == 4 and p.loc["all", "relaxed_notes+lookup"] == 4


def test_combine_rejects_different_questions():
    with pytest.raises(ValueError):
        cd.combine({"baseline": BASE, "notes": NOTES.iloc[:3]})


def test_report_tables_marks_and_caveat():
    text = cd.report(cd.combine(RUNS), list(RUNS), {k: f"{k}.csv" for k in RUNS})
    assert "after seeing failures in the dev baseline" in text
    assert "| **all** | 4 | 2 (2) | 3 (3) | 3 (4) |" in text
    assert "| baseline -> notes | 1 | 0 |" in text
    assert "| dev-002 | player_name | q dev-002? | wrong | rejected | correct | kohli=V Kohli |" in text
    assert "| dev-004 | control | q dev-004? | correct | correct | relaxed only | - |" in text


def test_main_picks_newest_runs(tmp_path):
    BASE.to_csv(tmp_path / "questions_validated-groq_dev_test_20261206_100000.csv", index=False)
    NOTES.to_csv(tmp_path / "questions_validated-groq-notes_dev_test_20261206_110000.csv", index=False)
    LOOKUP.to_csv(tmp_path / "questions_validated-groq-notes-lookup_dev_test_20261206_120000.csv", index=False)
    out = tmp_path / "r.md"
    assert cd.main(["--results-dir", str(tmp_path), "--out", str(out)]) == 0
    assert "notes-lookup_dev_test_20261206_120000.csv" in out.read_text()


def test_report_prints_question_notes_only_for_present_ids(monkeypatch):
    monkeypatch.setattr(cd, "QUESTION_NOTES", {"dev-002": "ambiguous wording", "dev-099": "not in table"})
    text = cd.report(cd.combine(RUNS), list(RUNS), {k: f"{k}.csv" for k in RUNS})
    assert "## Notes on individual questions" in text and "- **dev-002**: ambiguous wording" in text
    assert "dev-099" not in text
