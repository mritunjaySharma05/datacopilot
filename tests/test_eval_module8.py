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


# --- resumable after-first runs (Groq daily token cap) ---

def test_seed_from_log_reads_progress_lines(tmp_path):
    log = tmp_path / "run.log"
    log.write_text("1/91 dev-001: before True, after True\n2/91 dev-002: before False, after True\n"
                   "noise\n3/91 unknown: before True, after False\n", encoding="utf-8")
    recs = em.seed_from_log(log, {"dev-001": ("dev", "ipl", "q1"), "dev-002": ("dev", "ipl", "q2")})
    assert [(r["id"], r["arm"], r["strict"]) for r in recs] == [
        ("dev-001", "before", True), ("dev-001", "after", True), ("dev-002", "before", False), ("dev-002", "after", True)]
    assert all(r["sql"] == "" and r["source"] == "log:run.log" for r in recs)


def test_plan_runs_modes():
    items = [("dev", "a", "crop", "q", None), ("dev", "b", "crop", "q", None), ("probe", "p", "ipl", "q", None)]
    both = em.plan_runs(items, {("a", "before")}, "both", {})
    assert [(i[1], arm) for i, arm in both] == [("a", "after"), ("b", "before"), ("b", "after"), ("p", "before"), ("p", "after")]
    first = em.plan_runs(items, {("a", "after")}, "after-first", {"a": False})
    assert [(i[1], arm) for i, arm in first] == [("b", "after"), ("p", "after"), ("a", "before")]
    assert em.plan_runs(items, {("a", "after"), ("b", "after"), ("p", "after")}, "after-first",
                        {"a": True, "b": True, "p": True}) == []
    with pytest.raises(ValueError):
        em.plan_runs(items, set(), "sideways", {})


def test_batch_provider_waits_short_stops_on_daily_cap_and_passes_usage():
    import requests
    from datacopilot.pipeline.llm import LLMRateLimitError, TokenUsage

    class Fake:
        name, model, timeout_s = "groq", "m", 180

        def __init__(self, errors):
            self.errors, self.calls = list(errors), 0

        def complete_with_usage(self, prompt):
            self.calls += 1
            if self.errors:
                raise self.errors.pop(0)
            return "SELECT 1", TokenUsage(prompt=100, completion=20)

    waits = []
    fake = Fake([LLMRateLimitError("429", 7), requests.Timeout(), LLMRateLimitError("429", None)])
    bp = em.BatchProvider(fake, sleep=waits.append)
    text, usage = bp.complete_with_usage("p")
    assert text == "SELECT 1" and usage.total == 120 and fake.calls == 4
    assert waits == [7, 10.0, 5.0] and fake.timeout_s == em.REQUEST_TIMEOUT_S == 60
    with pytest.raises(em.DailyCapReached, match="959"):                    # daily cap: stop, don't wait
        em.BatchProvider(Fake([LLMRateLimitError("429", 959)]), sleep=waits.append).complete("p")
    capped = []
    em.BatchProvider(Fake([LLMRateLimitError("429", em.DAILY_CAP_WAIT_S)]), sleep=capped.append).complete("p")
    assert capped == [em.MAX_WAIT_S]                                         # every wait at most 2 min
    with pytest.raises(LLMRateLimitError):
        em.BatchProvider(Fake([LLMRateLimitError("429", 1)] * 6), sleep=waits.append).complete("p")


def test_batch_provider_usage_reaches_the_meter():
    from datacopilot.pipeline.llm import TokenUsage, UsageMeter

    class Fake:
        name, model = "groq", "m"

        def complete_with_usage(self, prompt):
            return "x", TokenUsage(prompt=1500, completion=60)
    meter = UsageMeter(em.BatchProvider(Fake(), sleep=lambda s: None))
    meter.complete("p")
    assert meter.usage.total == 1560 and meter.usage.calls == 1


def test_compare_after_first_missing_before_is_not_a_pass():
    recs = pd.DataFrame([
        {"kind": "dev", "id": "d1", "arm": "after", "strict": True, "relaxed": True},     # after right: fine
        {"kind": "dev", "id": "d2", "arm": "after", "strict": False, "relaxed": False},   # needs a before run
        {"kind": "probe", "id": "tie: x", "arm": "after", "strict": True, "relaxed": True},
    ])
    s = em.compare(recs)
    assert s["regressions"] == [] and s["unresolved"] == ["d2"] and not s["ship"]
    recs.loc[len(recs)] = {"kind": "dev", "id": "d2", "arm": "before", "strict": False, "relaxed": False}
    s = em.compare(recs)
    assert s["unresolved"] == [] and s["regressions"] == [] and s["ship"]
    recs.loc[len(recs) - 1, "strict"] = True                                             # right before: a regression
    assert em.compare(recs)["regressions"] == ["d2"]
    text = em.report(recs, em.compare(recs), "after-first")
    assert "after-first" in text and "| tie: x | - | ok |" in text


def test_load_records_round_trip(tmp_path):
    path = tmp_path / "r.csv"
    pd.DataFrame([{f: "" for f in em.FIELDS} | {"id": "a", "arm": "after", "strict": True, "relaxed": False}]) \
        .to_csv(path, index=False)
    [r] = em.load_records(path)
    assert r["strict"] is True and r["relaxed"] is False and em.load_records(tmp_path / "missing.csv") == []


def test_repeat_plan_and_report():
    items = [("dev", "a", "crop", "q", None), ("dev", "b", "ipl", "q", None)]
    plan = em.repeat_plan(items, ["b"], 2)
    assert [(i[1], arm, k) for i, arm, k in plan] == [("b", "before", 1), ("b", "after", 1), ("b", "before", 2), ("b", "after", 2)]
    with pytest.raises(ValueError, match="zz"):
        em.repeat_plan(items, ["zz"], 1)
    recs = pd.DataFrame([
        {"id": "b", "arm": "after", "strict": True, "relaxed": True, "sql": "SELECT 1"},
        {"id": "b", "arm": "after", "strict": False, "relaxed": True, "sql": "SELECT  1"},
        {"id": "b", "arm": "before", "strict": True, "relaxed": True, "sql": "SELECT 2"}])
    text = em.repeat_report(recs)
    assert "| b | after | 2 | 1 | 2 | 1 |" in text and "| b | before | 1 | 1 | 1 | 1 |" in text
