"""Tests for refusal reasons and dataset suggestions (pipeline/refusal.py, Module 8 I-10)."""
from datacopilot.pipeline import features as ft
from datacopilot.pipeline.refusal import (
    SUGGESTION_MIN_P, Reason, refusal_message, refusal_reasons, suggest_dataset,
)

SCHEMA = {
    "crop_production": [
        {"name": "state_name", "type": "VARCHAR", "samples": ["Punjab", "Kerala"]},
        {"name": "crop_year", "type": "BIGINT", "samples": [2010]},
        {"name": "crop", "type": "VARCHAR", "samples": ["Rice", "Wheat"]},
        {"name": "production", "type": "DOUBLE", "samples": [20.0]},
    ]
}
CONTEXT = ft.DatasetContext(1997, 2015, frozenset({"punjab", "kerala", "rice", "wheat"}))


def reasons(question):
    return refusal_reasons(ft.analyse_question(question, SCHEMA, CONTEXT), "crop", question)


def codes(question):
    return [r.code for r in reasons(question)]


def test_write_request_first_and_no_match_noise_dropped():
    out = reasons("Delete all rows for Kerala")
    assert [r.code for r in out] == ["write_request"]
    assert out[0].words == ("delete",) and "only reads data" in out[0].text


def test_hinglish_write_phrase_counts_as_write_request():
    assert codes("Bihar ke saare records hata do")[0] == "write_request"
    assert codes("Punjab ki rows mitao")[0] == "write_request"
    # without the question text only the gate's English verbs are used
    analysis = ft.analyse_question("Bihar ke saare records hata do", SCHEMA, CONTEXT)
    assert "write_request" not in [r.code for r in refusal_reasons(analysis, "crop")]


def test_out_of_range_names_the_data_range():
    out = reasons("What was the rice production in 2022?")
    assert out[0].code == "out_of_range" and out[0].words == ("2022",)
    assert "1997-2015" in out[0].text and "2022" in out[0].text


def test_outside_knowledge_and_opinion():
    assert codes("What is the market price of wheat today?")[0] == "outside_knowledge"
    out = reasons("Which state is the best for rice?")
    assert out[0].code == "opinion" and out[0].words == ("best",)


def test_no_match_names_at_most_three_words_and_skips_fillers():
    out = reasons("kon se state me sabse zyada haldi jeera saunf ajwain hoti hai")
    assert out[0].code == "no_match"
    assert out[0].words == ("haldi", "jeera", "saunf") and "'haldi'" in out[0].text
    assert "kon" not in out[0].words and "hoti" not in out[0].words


def test_unclear_when_nothing_else_applies():
    analysis = ft.analyse_question("Which state grew the most rice?", SCHEMA, CONTEXT)
    assert [r.code for r in refusal_reasons(analysis, "crop")] == ["unclear"]


def test_suggest_dataset_needs_min_p_and_beats_current():
    scores = {"crop": 0.1, "ipl": 0.93, "f1": 0.4, "olist": 0.2}
    assert suggest_dataset(scores, "crop") == ("ipl", 0.93)
    assert suggest_dataset({"crop": 0.1, "ipl": SUGGESTION_MIN_P - 0.01}, "crop") is None
    assert suggest_dataset({"crop": 0.45, "ipl": 0.44}, "crop", min_p=0.3) is None   # not higher than current
    assert suggest_dataset({"crop": 0.1}, "crop") is None


def test_no_suggestion_for_a_write_request():
    write = [Reason("write_request", "x", ("delete",))]
    assert suggest_dataset({"crop": 0.0, "ipl": 0.99}, "crop", reasons=write) is None


def test_refusal_message_suggestion_first_and_two_reasons_at_most():
    rs = [Reason("out_of_range", "A."), Reason("outside_knowledge", "B."), Reason("no_match", "C.")]
    assert refusal_message("olist", rs, ("ipl", 0.9)) == "This looks like a question for the ipl dataset. A. B."
    assert refusal_message("olist", rs[:1], None) == "A."
    assert Reason("no_match", "t", ("a",)).as_dict() == {"code": "no_match", "text": "t", "words": ["a"],
                                                            "did_you_mean": []}


# --- "Did you mean" from the name lookup ---

def _match(words, value, rows):
    from datacopilot.pipeline.value_lookup import Match
    return Match(tuple(words), value, ("t.c",), rows)


def test_did_you_mean_from_name_lookup_matches():
    from datacopilot.pipeline.refusal import did_you_mean
    matches = [_match(["perez"], "Sergio Pérez", 400), _match(["kohli"], "T Kohli", 5), _match(["kohli"], "V Kohli", 900),
               _match(["kohli"], "X Kohli", 1)]
    assert did_you_mean(["perez"], matches) == ("Sergio Pérez",)
    assert did_you_mean(["Kohli"], matches) == ("V Kohli", "T Kohli")   # at most 2, most rows first
    assert did_you_mean(["haldi"], matches) == ()


def test_no_match_reason_adds_did_you_mean():
    analysis = ft.analyse_question("How much haldi in Perezland?", SCHEMA, CONTEXT)
    out = refusal_reasons(analysis, "crop", matches=[_match(["haldi"], "Haldi Valley", 10)])
    nm = [r for r in out if r.code == "no_match"][0]
    assert nm.did_you_mean == ("Haldi Valley",) and "Did you mean 'Haldi Valley'?" in nm.text
    assert nm.as_dict()["did_you_mean"] == ["Haldi Valley"]
    plain = [r for r in refusal_reasons(analysis, "crop") if r.code == "no_match"][0]
    assert plain.did_you_mean == () and "Try the words" in plain.text
