"""Tests for the per-dataset domain notes (pipeline/domain_notes.py)."""
from datacopilot.pipeline.domain_notes import NOTES, build_evidence, notes_for


def test_olist_note_uses_the_english_category_names():
    [note] = notes_for("olist")
    assert "product_category_name_translation" in note and "COALESCE(product_category_name_english" in note


def test_every_dataset_with_notes_is_known_and_notes_reach_the_evidence():
    assert set(NOTES) <= {"olist", "ipl", "f1", "crop"}
    assert "translation" in build_evidence(notes_for("olist"), None)
    assert notes_for("crop") == []
