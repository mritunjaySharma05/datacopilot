"""Offline check of refusal reasons and dataset suggestions (Module 8, I-10). No LLM calls.

Dev questions only (Module 6 dev and the Module 7 gate dev set); test and held-out are never read.

1. Reasons: for each unanswerable gate dev question (labelled write_request, out_of_range,
   external_knowledge, subjective, missing_column), does the first reason match the label?
2. Suggestions: each answerable dev question is asked on the three wrong datasets. When the gate refuses
   it there, is the right dataset suggested, a wrong one, or none? Unanswerable questions and answerable
   ones refused on their own dataset should get no suggestion.

    python scripts/eval_refusals.py --out docs/results/module8_refusals.md
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from datacopilot.pipeline.features import analyse_question  # noqa: E402
from datacopilot.pipeline.refusal import SUGGESTION_MIN_P, refusal_reasons, suggest_dataset  # noqa: E402

DEV_FILES = (ROOT / "data" / "questions" / "module6_dev.jsonl", ROOT / "data" / "questions" / "module7_gate_dev.jsonl")
DATASETS = ("olist", "ipl", "f1", "crop")
LABEL_TO_CODE = {"write_request": "write_request", "out_of_range": "out_of_range",
                 "external_knowledge": "outside_knowledge", "subjective": "opinion", "missing_column": "no_match"}


def load_dev(files=DEV_FILES) -> list[dict]:
    """Dev questions; refuses any row whose split is test or heldout."""
    rows = []
    for f in files:
        for line in Path(f).read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                if row.get("split") in ("test", "heldout"):
                    raise ValueError(f"{f}: {row['id']} is in split {row['split']}")
                rows.append(row)
    return rows


def score_all(question: str, store, bundle, predict) -> dict[str, float]:
    """P(answerable) of `question` on every dataset."""
    out = {}
    for name in DATASETS:
        ds = store.get(name)
        out[name] = predict(question, ds.schema, ds.context, bundle)[1]
    return out


def suggestion_outcome(true_ds: str, asked_on: str, scores: dict[str, float], threshold: float,
                       reasons, min_p: float = SUGGESTION_MIN_P) -> str:
    """'not refused', 'right', 'wrong' or 'none' for one question asked on one dataset."""
    if scores[asked_on] >= threshold:
        return "not refused"
    s = suggest_dataset(scores, asked_on, min_p, reasons)
    if s is None:
        return "none"
    return "right" if s[0] == true_ds else "wrong"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="Markdown report")
    args = parser.parse_args(argv)

    from datacopilot import service
    from datacopilot.pipeline.answerability import MODEL_PATH, THRESHOLD, load_model, predict_answerable
    store = service.DatasetStore()
    bundle = load_model(Path(MODEL_PATH))
    threshold = bundle.get("threshold", THRESHOLD)
    rows = load_dev()
    lines = ["# Module 8: refusal reasons and dataset suggestions (dev questions, offline)", ""]

    # 1. reasons on the labelled unanswerable questions (all, and only those the gate refuses)
    unans = [r for r in rows if not r["answerable"]]
    first_ok, any_ok, false_write, table = 0, 0, 0, []
    refused_n, refused_ok = 0, 0
    for r in unans:
        ds = store.get(r["dataset"])
        reasons = refusal_reasons(analyse_question(r["question"], ds.schema, ds.context), r["dataset"], r["question"])
        codes = [x.code for x in reasons]
        want = LABEL_TO_CODE[r["unanswerable_type"]]
        first_ok += codes[0] == want
        any_ok += want in codes
        false_write += "write_request" in codes and want != "write_request"
        p = predict_answerable(r["question"], ds.schema, ds.context, bundle)[1]
        if p < threshold:
            refused_n += 1
            refused_ok += codes[0] == want
        table.append(f"| {r['id']} | {r['dataset']} | {r['question']} | {r['unanswerable_type']} | "
                     f"{', '.join(codes)} | {p:.2f} |")
    n = len(unans)
    by_label = Counter()
    for r, row in zip(unans, table):
        by_label[(r["unanswerable_type"], row.split(" | ")[4].split(", ")[0] == LABEL_TO_CODE[r["unanswerable_type"]])] += 1
    lines += ["## 1. Reasons on the unanswerable gate dev questions", "",
              f"- First reason matches the label: **{first_ok} / {n} ({first_ok / n:.0%})**; on the "
              f"{refused_n} the gate refuses (the only ones where a reason is shown): "
              f"**{refused_ok} / {refused_n} ({refused_ok / refused_n:.0%})**",
              f"- Label among the reasons: {any_ok} / {n} ({any_ok / n:.0%})",
              f"- A write-request reason on a question that is not one: {false_write}", "",
              "| Label | first reason right | wrong |", "|---|---|---|"]
    for label in LABEL_TO_CODE:
        lines.append(f"| {label} | {by_label[(label, True)]} | {by_label[(label, False)]} |")
    lines += ["", "| id | dataset | question | label | reasons (in order) | P |", "|---|---|---|---|---|---|", *table, ""]

    # 2. suggestions
    outcomes = Counter()
    wrong_rows = []
    for r in rows:
        scores = score_all(r["question"], store, bundle, predict_answerable)
        for asked_on in DATASETS:
            if r["answerable"] and asked_on == r["dataset"]:
                kind = "own dataset (answerable)"
            elif not r["answerable"] and asked_on == r["dataset"]:
                kind = "own dataset (unanswerable)"
            elif r["answerable"]:
                kind = "wrong dataset (answerable elsewhere)"
            else:
                continue
            ds = store.get(asked_on)
            reasons = refusal_reasons(analyse_question(r["question"], ds.schema, ds.context), asked_on, r["question"])
            true_ds = r["dataset"] if r["answerable"] and asked_on != r["dataset"] else None
            out = suggestion_outcome(true_ds or "", asked_on, scores, threshold, reasons)
            if out == "right" and true_ds is None:
                out = "wrong"
            outcomes[(kind, out)] += 1
            if out == "wrong":
                s = suggest_dataset(scores, asked_on, SUGGESTION_MIN_P, reasons)
                wrong_rows.append(f"| {kind} | {r['id']} | {asked_on} | {r['question']} | {s[0]} ({s[1]:.2f}) |")
    kinds = ["wrong dataset (answerable elsewhere)", "own dataset (answerable)", "own dataset (unanswerable)"]
    lines += ["## 2. Dataset suggestions", "",
              f"Rule: suggest when another dataset's P >= {SUGGESTION_MIN_P} and is higher than the "
              "current dataset's P; never for a write request. The bar was raised from the planned 0.5 "
              "on this same dev check (D4), so these numbers are optimistic.", "",
              "| Asked on | not refused | refused: right suggestion | refused: wrong suggestion | refused: none |",
              "|---|---|---|---|---|"]
    for k in kinds:
        lines.append(f"| {k} | {outcomes[(k, 'not refused')]} | {outcomes[(k, 'right')]} | "
                     f"{outcomes[(k, 'wrong')]} | {outcomes[(k, 'none')]} |")
    refused = sum(v for (k, o), v in outcomes.items() if o != "not refused")
    wrong = sum(v for (k, o), v in outcomes.items() if o == "wrong")
    lines += ["", f"**Wrong suggestions: {wrong} of {refused} refusals ({wrong / refused:.1%})** "
              "(target at most 5%).", ""]
    if wrong_rows:
        lines += ["| Case | id | asked on | question | suggested (P) |", "|---|---|---|---|---|", *wrong_rows, ""]
    # 3. "Did you mean" names (only shown when no dataset is suggested)
    dym_rows = []
    for r in rows:
        scores = score_all(r["question"], store, bundle, predict_answerable)
        for asked_on in DATASETS:
            if scores[asked_on] >= threshold:
                continue
            ds = store.get(asked_on)
            analysis = analyse_question(r["question"], ds.schema, ds.context)
            base = refusal_reasons(analysis, asked_on, r["question"])
            if suggest_dataset(scores, asked_on, SUGGESTION_MIN_P, base):
                continue
            for x in refusal_reasons(analysis, asked_on, r["question"], ds.index.lookup(r["question"])):
                if x.did_you_mean:
                    own = asked_on == r["dataset"]
                    in_gold = all(v in (r.get("gold_sql") or "") for v in x.did_you_mean[:1])
                    dym_rows.append(f"| {r['id']} | {asked_on}{' (own)' if own else ''} | {r['question']} | "
                                    f"{', '.join(x.words)} | {', '.join(x.did_you_mean)} | "
                                    f"{'yes' if own and r['answerable'] and in_gold else 'no' if own and r['answerable'] else '-'} |")
    lines += ["## 3. \"Did you mean\" names on refusals", "",
              "Stored values the name lookup finds for an unmatched word (case and accents ignored); left out "
              "when another dataset is suggested.", "",
              f"Cases: **{len(dym_rows)}**", ""]
    if dym_rows:
        lines += ["| id | asked on | question | words | did you mean | value in gold SQL |", "|---|---|---|---|---|---|",
                  *dym_rows, ""]
    text = "\n".join(lines)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
