"""Tests for scripts/eval_refusals.py (pure parts; no datasets needed)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import eval_refusals as er  # noqa: E402


def test_load_dev_refuses_test_and_heldout_rows(tmp_path):
    ok = tmp_path / "dev.jsonl"
    ok.write_text(json.dumps({"id": "d1", "split": "dev", "question": "q"}) + "\n\n", encoding="utf-8")
    assert [r["id"] for r in er.load_dev([ok])] == ["d1"]
    for split in ("test", "heldout"):
        bad = tmp_path / f"{split}.jsonl"
        bad.write_text(json.dumps({"id": "t1", "split": split}) + "\n", encoding="utf-8")
        with pytest.raises(ValueError, match=split):
            er.load_dev([ok, bad])


def test_suggestion_outcome():
    scores = {"olist": 0.1, "ipl": 0.95, "f1": 0.2, "crop": 0.3}
    assert er.suggestion_outcome("ipl", "olist", scores, 0.5, []) == "right"
    assert er.suggestion_outcome("f1", "olist", scores, 0.5, []) == "wrong"
    assert er.suggestion_outcome("ipl", "ipl", scores, 0.5, []) == "not refused"
    assert er.suggestion_outcome("ipl", "olist", {**scores, "ipl": 0.6}, 0.5, []) == "none"


def test_label_codes_cover_every_unanswerable_type():
    assert set(er.LABEL_TO_CODE) == {"write_request", "out_of_range", "external_knowledge", "subjective",
                                     "missing_column"}
