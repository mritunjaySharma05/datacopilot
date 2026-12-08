"""Tests for scripts/optimize_gate.py (selection rules, metrics, ship decision; no real data)."""
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("optimize_gate", SCRIPTS / "optimize_gate.py")
og = importlib.util.module_from_spec(spec)
spec.loader.exec_module(og)

from datacopilot.pipeline.features import DatasetContext, FeatureOptions  # noqa: E402

SCHEMA = {"crop_production": [{"name": "state_name", "type": "VARCHAR", "samples": []},
                              {"name": "crop", "type": "VARCHAR", "samples": []},
                              {"name": "production", "type": "DOUBLE", "samples": []},
                              {"name": "area", "type": "DOUBLE", "samples": []}]}
INPUTS = {"crop": (SCHEMA, DatasetContext(1997, 2015, frozenset({"rice", "punjab"})))}


def test_gate_metrics_counts_false_refusals_and_accepts():
    m = og.gate_metrics([1, 1, 0, 0], [0.9, 0.4, 0.6, 0.1], 0.5, groups=["a", "a", "u", "u"])
    assert (m["correct"], m["false_refusals"], m["false_accepts"]) == (2, 1, 1)
    assert m["accuracy"] == 0.5 and m["by_group"] == {"a": "1/2", "u": "1/2"}
    assert og.gate_metrics([1, 0], [0.55, 0.55], 0.55)["false_accepts"] == 1   # P >= threshold answers


def test_pick_variant_respects_false_accept_limit_and_order():
    scores = {"base": {"correct": 60, "false_accepts": 7}, "a": {"correct": 70, "false_accepts": 9},
              "b": {"correct": 66, "false_accepts": 5}, "c": {"correct": 66, "false_accepts": 4}}
    assert og.pick_variant(scores, max_false_accepts=7) == "b"          # a lets too much through; b before c
    with pytest.raises(ValueError):
        og.pick_variant(scores, max_false_accepts=1)


def test_pick_threshold_most_correct_within_limit_closest_to_half():
    y = [1, 1, 1, 0, 0]
    p = [0.9, 0.52, 0.45, 0.48, 0.2]
    assert og.pick_threshold(y, p, max_false_accepts=0, thresholds=(0.3, 0.4, 0.5, 0.6)) == 0.5
    assert og.pick_threshold(y, p, max_false_accepts=1, thresholds=(0.4, 0.5)) == 0.5   # tie (4 right): nearer 0.5
    assert og.pick_threshold([1, 1, 1, 0], [0.9, 0.45, 0.45, 0.48], max_false_accepts=1, thresholds=(0.4, 0.5)) == 0.4
    with pytest.raises(ValueError):
        og.pick_threshold([0], [0.9], max_false_accepts=0, thresholds=(0.5,))


def test_feature_frame_uses_options():
    qs = [{"id": "q1", "dataset": "crop", "question": "rice yield in Punjab", "answerable": True,
           "unanswerable_type": None},
          {"id": "q2", "dataset": "crop", "question": "Delete Punjab", "answerable": False,
           "unanswerable_type": "write_request"}]
    off = og.feature_frame(qs, INPUTS, FeatureOptions())
    on = og.feature_frame(qs, INPUTS, FeatureOptions(metric_words=True))
    assert list(off.purpose) == ["answerable", "write_request"] and list(off.answerable) == [1, 0]
    assert on.loc[0, "unmatched_content_words"] < off.loc[0, "unmatched_content_words"]


def test_train_variant_runs_the_module4_search():
    rng = np.random.default_rng(0)
    train = pd.DataFrame({"id": [f"q{i}" for i in range(40)], "answerable": [i % 2 for i in range(40)],
                          "x": rng.random(40)})
    train["x"] += train.answerable          # separable
    model, best = og.train_variant(train, ["x"], grids={"logreg": {"clf__C": [1.0]}}, n_folds=2)
    assert best.model == "logreg" and model.predict(train[["x"]]).mean() == pytest.approx(0.5, abs=0.2)


def test_ship_decision():
    sel = {"candidate_dev": {"correct": 71}, "deployed": {"correct": 60}}
    same = {"test": {"candidate": {"correct": 163}, "deployed": {"correct": 157}},
            "heldout": {"candidate": {"correct": 26}, "deployed": {"correct": 26}}}
    assert og.ship_decision(sel, same) == (True, "better on the gate dev set and not worse on test or held-out")
    worse = {**same, "heldout": {"candidate": {"correct": 25}, "deployed": {"correct": 26}}}
    assert og.ship_decision(sel, worse) == (False, "worse on heldout")
    flat = {"candidate_dev": {"correct": 60}, "deployed": {"correct": 60}}
    assert og.ship_decision(flat, same)[0] is False


def test_final_runs_once_only(tmp_path, monkeypatch):
    done = tmp_path / "final.json"
    done.write_text("{}")
    monkeypatch.setattr(og, "FINAL_PATH", done)
    monkeypatch.setattr(og, "dataset_inputs", lambda ds: INPUTS["crop"])
    monkeypatch.setattr(og, "with_lookup", lambda inputs: inputs)
    assert og.main(["final"]) == 1
