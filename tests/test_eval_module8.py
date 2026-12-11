"""Tests for scripts/eval_module8.py (pure parts; no LLM, no datasets)."""
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import eval_module8 as em  # noqa: E402
from datacopilot.pipeline import domain_notes, sql_generator  # noqa: E402


def test_checks():
    rows = [["Mumbai Indians", 5.0], ["Chennai Super Kings", 5]]
    assert em.contains_all("Mumbai Indians", "chennai super kings", 5)(rows)
    assert not em.contains_all("Kolkata")(rows)
    assert em.contains_none("cama_mesa_banho")(rows) and not em.contains_none("mumbai indians")(rows)
    assert em.both(em.n_rows(2), em.contains_all(5))(rows) and not em.n_rows(1)(rows)


def test_arm_switches_rule_and_note_and_restores_them():
    rule, notes = sql_generator.TIE_RULE, dict(domain_notes.NOTES)
    with em.arm("before"):
        assert sql_generator.TIE_RULE == "" and "olist" not in domain_notes.NOTES
    assert sql_generator.TIE_RULE == rule and domain_notes.NOTES == notes
    with em.arm("after"):
        assert sql_generator.TIE_RULE == rule and "olist" in domain_notes.NOTES
    with pytest.raises(ValueError):
        with em.arm("sideways"):
            pass


def test_load_dev_keeps_answerable_with_gold_and_refuses_test(tmp_path):
    f = tmp_path / "d.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in [
        {"id": "a", "split": "dev", "answerable": True, "gold_answer": [[1]]},
        {"id": "b", "split": "dev", "answerable": False, "gold_answer": None}]), encoding="utf-8")
    assert [r["id"] for r in em.load_dev([f])] == ["a"]
    (tmp_path / "t.jsonl").write_text(json.dumps({"id": "t", "split": "test"}), encoding="utf-8")
    with pytest.raises(ValueError):
        em.load_dev([tmp_path / "t.jsonl"])


def test_compare_ship_rule():
    recs = pd.DataFrame([
        {"kind": "dev", "id": "d1", "arm": "before", "strict": True, "relaxed": True},
        {"kind": "dev", "id": "d1", "arm": "after", "strict": True, "relaxed": True},
        {"kind": "dev", "id": "d2", "arm": "before", "strict": False, "relaxed": False},
        {"kind": "dev", "id": "d2", "arm": "after", "strict": True, "relaxed": True},
        {"kind": "probe", "id": "tie: x", "arm": "before", "strict": False, "relaxed": False},
        {"kind": "probe", "id": "tie: x", "arm": "after", "strict": True, "relaxed": True},
    ])
    s = em.compare(recs)
    assert s["before"]["strict"] == 1 and s["after"]["strict"] == 2 and s["gains"] == ["d2", "tie: x"]
    assert s["regressions"] == [] and s["tie_probe"] and s["ship"]
    recs.loc[1, "strict"] = False
    assert em.compare(recs)["regressions"] == ["d1"] and not em.compare(recs)["ship"]
