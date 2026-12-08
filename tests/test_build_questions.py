"""Tests for scripts/build_questions.py on a tiny fake processed directory."""
import importlib.util
import sqlite3
from pathlib import Path

import pandas as pd
import pytest

from datacopilot.questions import SET_FILES, UNANSWERABLE_TYPES, read_jsonl, write_jsonl

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build_questions.py"
spec = importlib.util.spec_from_file_location("build_questions", SCRIPT)
bq = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bq)

N_CSV, N_HI, N_HI_UN = 10, 5, 5  # per dataset in the fake sets
GOOD_SQL = {
    "olist": "SELECT COUNT(*) FROM orders WHERE amount > {k}",
    "ipl": "SELECT COUNT(*) FROM ipl_matches WHERE runs > {k}",
    "f1": "SELECT COUNT(*) FROM f1_races WHERE season >= {k}",
    "crop": "SELECT COUNT(*) FROM crop_production WHERE crop_year >= {k}",
}


@pytest.fixture
def processed(tmp_path):
    d = tmp_path / "processed"
    d.mkdir()
    with sqlite3.connect(d / "olist.sqlite") as con:
        con.execute("CREATE TABLE orders (order_id TEXT, amount REAL)")
        con.executemany("INSERT INTO orders VALUES (?, ?)", [(f"o{i}", i) for i in range(20)])
    pd.DataFrame({"match_id": range(20), "runs": range(100, 120)}).to_csv(d / "ipl_matches.csv", index=False)
    pd.DataFrame({"season": range(2000, 2020)}).to_csv(d / "f1_races.csv", index=False)
    pd.DataFrame({"crop_year": range(1990, 2010)}).to_csv(d / "crop_production.csv", index=False)
    return d


def write_sets(qdir: Path) -> None:
    """Small sets with the same shape as the real ones (authored fields only)."""
    base = {"olist": 0, "ipl": 100, "f1": 2000, "crop": 1990}
    csv, un, hi, hi_un = [], [], [], []
    for ds, sql in GOOD_SQL.items():
        for i in range(N_CSV):
            csv.append({"id": f"{ds}-{i:03d}", "dataset": ds, "question": f"{ds} count above {i}?",
                        "gold_sql": sql.format(k=base[ds] + i), "answerable": True, "unanswerable_type": None,
                        "difficulty": "easy"})
        for j, t in enumerate(UNANSWERABLE_TYPES * 2):
            un.append({"id": f"{ds}-u{j:03d}", "dataset": ds, "question": f"{ds} {t} question {j}?",
                       "gold_sql": None, "answerable": False, "unanswerable_type": t, "difficulty": "medium"})
        for i in range(N_HI):
            hi.append({"id": f"{ds}-{i:03d}-hi", "dataset": ds, "question": f"{ds} mein {i} se zyada kitne?",
                       "source_id": f"{ds}-{i:03d}"})
        for j in range(N_HI_UN):  # one of each unanswerable type per dataset
            hi_un.append({"id": f"{ds}-u{j:03d}-hi", "dataset": ds, "question": f"{ds} ka sawaal {j}?",
                          "source_id": f"{ds}-u{j:03d}"})
    write_jsonl(qdir / SET_FILES["csv"], csv)
    write_jsonl(qdir / SET_FILES["unanswerable"], un)
    write_jsonl(qdir / SET_FILES["hinglish"], hi)
    write_jsonl(qdir / SET_FILES["hinglish_unanswerable"], hi_un)


@pytest.fixture
def built(tmp_path, processed, monkeypatch):
    monkeypatch.setattr(bq, "EXPECTED_PER_DATASET", {"csv": N_CSV, "hinglish": N_HI, "unanswerable": 10,
                                                     "hinglish_unanswerable": (N_HI_UN, N_HI_UN)})
    monkeypatch.setattr(bq, "EXPECTED_TOTAL", {"hinglish_unanswerable": 4 * N_HI_UN})
    monkeypatch.setattr(bq, "SPLIT_TOLERANCE", 1.0)  # tiny groups can't hit 70/30 exactly
    qdir = tmp_path / "questions"
    qdir.mkdir()
    write_sets(qdir)
    assert bq.build(qdir, processed) == []
    return qdir


def test_build_fills_answers_splits_and_hinglish(built, processed):
    csv = read_jsonl(built / SET_FILES["csv"])
    assert csv[0]["gold_answer"] == [[19]]  # olist amount > 0
    assert {r["split"] for r in csv} == {"train", "test"}
    un = read_jsonl(built / SET_FILES["unanswerable"])
    assert all(r["gold_sql"] is None and r["gold_answer"] is None for r in un)
    english = {r["id"]: r for r in csv}
    for row in read_jsonl(built / SET_FILES["hinglish"]):
        src = english[row["source_id"]]
        assert (row["gold_sql"], row["gold_answer"], row["split"], row["difficulty"]) == (
            src["gold_sql"], src["gold_answer"], src["split"], src["difficulty"])
    un_src = {r["id"]: r for r in un}
    for row in read_jsonl(built / SET_FILES["hinglish_unanswerable"]):
        src = un_src[row["source_id"]]
        assert row["answerable"] is False and row["gold_sql"] is None
        assert (row["unanswerable_type"], row["split"], row["difficulty"]) == (
            src["unanswerable_type"], src["split"], src["difficulty"])
    assert bq.check(built, processed) == []


def test_build_drops_failing_and_empty_sql(tmp_path, processed):
    rows = [{"id": "ipl-1", "dataset": "ipl", "question": "a?", "gold_sql": "SELECT nope FROM ipl_matches",
             "answerable": True, "unanswerable_type": None, "difficulty": "easy"},
            {"id": "ipl-2", "dataset": "ipl", "question": "b?", "gold_sql": "SELECT runs FROM ipl_matches WHERE runs < 0",
             "answerable": True, "unanswerable_type": None, "difficulty": "easy"},
            {"id": "ipl-3", "dataset": "ipl", "question": "c?", "gold_sql": "SELECT MAX(runs) FROM ipl_matches",
             "answerable": True, "unanswerable_type": None, "difficulty": "easy"}]
    kept, dropped = bq.build_answerable(rows, bq.Connections(processed))
    assert [r["id"] for r in kept] == ["ipl-3"] and kept[0]["gold_answer"] == [[119]]
    assert any("ipl-1: gold_sql failed" in d for d in dropped)
    assert any("ipl-2: gold_sql returned no data" in d for d in dropped)


def _edit(qdir, name, fn):
    rows = read_jsonl(qdir / SET_FILES[name])
    fn(rows)
    write_jsonl(qdir / SET_FILES[name], rows)


@pytest.mark.parametrize("name, mutate, expected", [
    ("csv", lambda rows: rows[0].update(gold_answer=[[999]]), "stored gold_answer differs"),
    ("csv", lambda rows: rows[1].update(id=rows[0]["id"]), "duplicate id"),
    ("csv", lambda rows: rows[1].update(question=rows[0]["question"].upper()), "duplicate question"),
    ("csv", lambda rows: rows[0].update(split="test" if rows[0]["split"] == "train" else "train"),
     "splits differ from the seeded assignment"),
    ("csv", lambda rows: rows[0].update(difficulty="extreme"), "bad difficulty"),
    ("csv", lambda rows: rows[0].update(gold_sql="DELETE FROM orders"), "gold_sql failed"),
    ("hinglish", lambda rows: rows[0].update(split="test" if rows[0]["split"] == "train" else "train"),
     "differ from"),
    ("hinglish", lambda rows: rows[0].update(source_id="nope"), "not found"),
    ("unanswerable", lambda rows: rows[0].update(unanswerable_type="subjective"), "not balanced"),
    ("unanswerable", lambda rows: rows[0].update(gold_sql="SELECT 1"), "must have null gold_sql"),
    ("unanswerable", lambda rows: rows.pop(), "has 9 rows"),
    ("hinglish_unanswerable", lambda rows: rows[0].update(unanswerable_type="subjective"), "differ from"),
    ("hinglish_unanswerable", lambda rows: rows[0].update(source_id="nope"), "not found"),
    ("hinglish_unanswerable", lambda rows: rows.pop(), "types not balanced"),
    ("hinglish_unanswerable", lambda rows: rows[0].update(answerable=True), "answerable != False"),
])
def test_check_catches_problems(built, processed, name, mutate, expected):
    _edit(built, name, mutate)
    problems = bq.check(built, processed)
    assert any(expected in p for p in problems), problems


def test_check_flags_unbalanced_test_share(built, processed, monkeypatch):
    monkeypatch.setattr(bq, "SPLIT_TOLERANCE", 0.05)
    _edit(built, "hinglish", lambda rows: None)
    rows = read_jsonl(built / SET_FILES["csv"])
    share = sum(r["split"] == "test" for r in rows if r["dataset"] == "ipl") / N_CSV
    assert share == 0.3  # 3 of 10 -> within tolerance for csv
    problems = bq.check(built, processed)
    assert all("csv:" not in p or "test share" not in p for p in problems)


def test_main_check_mode_does_not_rewrite(built, processed, capsys):
    before = (built / SET_FILES["csv"]).read_bytes()
    code = bq.main(["--check", "--questions-dir", str(built), "--processed-dir", str(processed)])
    assert code == 0 and (built / SET_FILES["csv"]).read_bytes() == before
    assert "All question sets valid." in capsys.readouterr().out


def test_main_reports_problems(built, processed, capsys):
    _edit(built, "csv", lambda rows: rows[0].update(gold_answer=[[0]]))
    assert bq.main(["--check", "--questions-dir", str(built), "--processed-dir", str(processed)]) == 1
    assert "problem(s)" in capsys.readouterr().out


# ---------------------------------------------------------------- human held-out set

def heldout_rows() -> list[dict]:
    base = {"split": "heldout", "gold_answer": None, "difficulty": "easy"}
    return [
        {**base, "id": "human-001", "dataset": "ipl", "question": "runs above 110 kitne?", "language": "hinglish",
         "gold_sql": "SELECT COUNT(*) FROM ipl_matches WHERE runs > 110", "answerable": True,
         "unanswerable_type": None},
        {**base, "id": "human-002", "dataset": "f1", "question": "who is the best driver", "language": "en",
         "gold_sql": None, "answerable": False, "unanswerable_type": "subjective"},
    ]


@pytest.fixture
def with_heldout(built, processed):
    write_jsonl(built / bq.HELDOUT_FILE, heldout_rows())
    assert bq.build(built, processed) == []
    return built


def test_build_fills_heldout_answers_and_keeps_split(with_heldout, processed):
    rows = read_jsonl(with_heldout / bq.HELDOUT_FILE)
    assert [r["split"] for r in rows] == ["heldout", "heldout"]
    assert rows[0]["gold_answer"] == [[9]] and rows[1]["gold_answer"] is None
    assert bq.check(with_heldout, processed) == []
    assert "human_heldout.jsonl" in bq.summary(with_heldout)


def test_build_heldout_reports_failures_without_dropping(processed):
    rows = heldout_rows()
    rows[0]["gold_sql"] = "SELECT nope FROM ipl_matches"
    out, failed = bq.build_heldout(rows, bq.Connections(processed))
    assert len(out) == 2 and out[0]["gold_answer"] is None
    assert failed and "human-001" in failed[0]


@pytest.mark.parametrize("mutate, expected", [
    (lambda rows: rows[0].update(gold_answer=[[999]]), "stored gold_answer differs"),
    (lambda rows: rows[0].update(split="train"), "bad split"),
    (lambda rows: rows[1].update(language="fr"), "language must be one of"),
    (lambda rows: rows[1].update(id="human-001"), "duplicate id"),
    (lambda rows: rows[1].update(id="ipl-000"), "duplicate id"),
    (lambda rows: rows[1].update(question="RUNS above 110 kitne?"), "duplicate question"),
    (lambda rows: rows[0].update(question="ipl count above 3?"), "same question as ipl-003"),
    (lambda rows: rows[1].update(unanswerable_type="opinion"), "bad unanswerable_type"),
])
def test_check_catches_heldout_problems(with_heldout, processed, mutate, expected):
    rows = read_jsonl(with_heldout / bq.HELDOUT_FILE)
    mutate(rows)
    write_jsonl(with_heldout / bq.HELDOUT_FILE, rows)
    problems = bq.check(with_heldout, processed)
    assert any(expected in p for p in problems), problems


# ---------------------------------------------------------------- Module 6 dev set

def dev_rows() -> list[dict]:
    base = {"split": "dev", "gold_answer": None, "difficulty": "medium", "answerable": True,
            "unanswerable_type": None}
    return [
        {**base, "id": "dev-001", "dataset": "ipl", "question": "matches with more than 110 runs?",
         "language": "en", "purpose": "champion", "gold_sql": "SELECT COUNT(*) FROM ipl_matches WHERE runs > 110"},
        {**base, "id": "dev-002", "dataset": "ipl", "question": "110 se zyada runs wale matches kitne?",
         "language": "hinglish", "purpose": "control", "gold_sql": "SELECT COUNT(*) FROM ipl_matches WHERE runs > 110"},
    ]


@pytest.fixture
def with_dev(built, processed):
    write_jsonl(built / bq.DEV_FILE, dev_rows())
    assert bq.build(built, processed) == []
    return built


def test_build_fills_dev_answers_and_check_passes(with_dev, processed):
    rows = read_jsonl(with_dev / bq.DEV_FILE)
    assert [r["split"] for r in rows] == ["dev", "dev"] and rows[0]["gold_answer"] == [[9]]
    assert bq.check(with_dev, processed) == []
    assert "module6_dev.jsonl" in bq.summary(with_dev) and "champion 1" in bq.summary(with_dev)


def test_build_dev_reports_failures_with_label(processed):
    rows = dev_rows()
    rows[0]["gold_sql"] = "SELECT nope FROM ipl_matches"
    out, failed = bq.build_heldout(rows, bq.Connections(processed), label="dev")
    assert len(out) == 2 and out[0]["gold_answer"] is None and "dev gold_sql failed" in failed[0]


@pytest.mark.parametrize("mutate, expected", [
    (lambda rows: rows[0].update(gold_answer=[[999]]), "stored gold_answer differs"),
    (lambda rows: rows[0].update(split="test"), "bad split"),
    (lambda rows: rows[1].update(language="fr"), "language must be one of"),
    (lambda rows: rows[1].update(purpose="tuning"), "purpose must be one of"),
    (lambda rows: rows[1].update(answerable=False, unanswerable_type="subjective", gold_sql=None, gold_answer=None),
     "dev questions must be answerable"),
    (lambda rows: rows[1].update(id="dev-001"), "duplicate id"),
    (lambda rows: rows[1].update(id="ipl-000"), "duplicate id"),
    (lambda rows: rows[1].update(question="MATCHES with more than 110 runs?"), "duplicate question"),
    (lambda rows: rows[0].update(question="ipl count above 3?"), "same question as ipl-003"),
])
def test_check_catches_dev_problems(with_dev, processed, mutate, expected):
    rows = read_jsonl(with_dev / bq.DEV_FILE)
    mutate(rows)
    write_jsonl(with_dev / bq.DEV_FILE, rows)
    problems = bq.check(with_dev, processed)
    assert any(expected in p for p in problems), problems


def test_check_dev_rejects_copy_of_heldout_question(with_dev, processed):
    write_jsonl(with_dev / bq.HELDOUT_FILE, [{**heldout_rows()[0], "gold_answer": [[9]]}])
    rows = read_jsonl(with_dev / bq.DEV_FILE)
    rows[1]["question"] = "runs above 110 kitne?"  # the held-out question text
    write_jsonl(with_dev / bq.DEV_FILE, rows)
    assert any("same question as human-001" in p for p in bq.check(with_dev, processed))


# ---------------------------------------------------------------- Module 7 gate dev set

def gate_rows() -> list[dict]:
    base = {"split": "gate_dev", "gold_answer": None, "difficulty": "medium"}
    return [
        {**base, "id": "gdev-001", "dataset": "ipl", "question": "runs above 115 in how many matches",
         "language": "en", "purpose": "lowercase_name", "answerable": True, "unanswerable_type": None,
         "gold_sql": "SELECT COUNT(*) FROM ipl_matches WHERE runs > 115"},
        {**base, "id": "gdev-002", "dataset": "ipl", "question": "Delete every match row.",
         "language": "en", "purpose": "unanswerable", "answerable": False, "unanswerable_type": "write_request",
         "gold_sql": None},
    ]


@pytest.fixture
def with_gate(built, processed):
    write_jsonl(built / bq.GATE_DEV_FILE, gate_rows())
    assert bq.build(built, processed) == []
    return built


def test_build_fills_gate_dev_answers_and_check_passes(with_gate, processed):
    rows = read_jsonl(with_gate / bq.GATE_DEV_FILE)
    assert [r["split"] for r in rows] == ["gate_dev", "gate_dev"]
    assert rows[0]["gold_answer"] == [[4]] and rows[1]["gold_answer"] is None
    assert bq.check(with_gate, processed) == []
    assert "module7_gate_dev.jsonl" in bq.summary(with_gate) and "unanswerable 1" in bq.summary(with_gate)


@pytest.mark.parametrize("mutate, expected", [
    (lambda rows: rows[0].update(gold_answer=[[999]]), "stored gold_answer differs"),
    (lambda rows: rows[0].update(gold_answer=[[None]]), "gold answer has no value"),
    (lambda rows: rows[0].update(split="dev"), "bad split"),
    (lambda rows: rows[1].update(language="fr"), "language must be one of"),
    (lambda rows: rows[0].update(purpose="tuning"), "purpose must be one of"),
    (lambda rows: rows[0].update(purpose="unanswerable"), "purpose 'unanswerable' must match"),
    (lambda rows: rows[1].update(purpose="plain"), "purpose 'unanswerable' must match"),
    (lambda rows: rows[1].update(unanswerable_type="rude"), "bad unanswerable_type"),
    (lambda rows: rows[1].update(id="gdev-001"), "duplicate id"),
    (lambda rows: rows[1].update(id="ipl-000"), "duplicate id"),
    (lambda rows: rows[1].update(question="RUNS above 115 in how many matches"), "duplicate question"),
    (lambda rows: rows[0].update(question="ipl count above 3?"), "same question as ipl-003"),
])
def test_check_catches_gate_dev_problems(with_gate, processed, mutate, expected):
    rows = read_jsonl(with_gate / bq.GATE_DEV_FILE)
    mutate(rows)
    write_jsonl(with_gate / bq.GATE_DEV_FILE, rows)
    problems = bq.check(with_gate, processed)
    assert any(expected in p for p in problems), problems


def test_check_gate_dev_rejects_copies_of_heldout_and_dev(with_gate, processed):
    write_jsonl(with_gate / bq.HELDOUT_FILE, [{**heldout_rows()[0], "gold_answer": [[9]]}])
    write_jsonl(with_gate / bq.DEV_FILE, [{**dev_rows()[0], "gold_answer": [[9]]}])
    rows = read_jsonl(with_gate / bq.GATE_DEV_FILE)
    rows[0]["question"] = "runs above 110 kitne?"            # held-out text
    rows[1]["question"] = "matches with more than 110 runs?"  # dev text
    write_jsonl(with_gate / bq.GATE_DEV_FILE, rows)
    problems = bq.check(with_gate, processed)
    assert any("same question as human-001" in p for p in problems)
    assert any("same question as dev-001" in p for p in problems)
