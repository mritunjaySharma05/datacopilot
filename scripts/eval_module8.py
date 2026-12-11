"""Module 8 before / after check of the tie rule (I-11) and the olist category note (I-12), with Groq.

Questions (never test or held-out):
- the Module 6 dev set (30) and the answerable gate dev questions (48), scored strict / relaxed against
  their gold answers (same rules as scripts/eval_questions.py);
- probes with expected values: the UAT tie question, olist category questions, the demo questions and
  the e2e answers.

Each question runs twice through the SQL step the API uses (domain notes + name lookup, validator,
one retry), without the gate (as in the Module 6 dev evaluation):
  before  Module 7 behaviour: no TIE_RULE in the prompt, no olist note
  after   Module 8: TIE_RULE and the olist note
Runs are paced under the Groq per-minute token budget; 429s are waited out (RateLimitRetry).

    python scripts/eval_module8.py --out docs/results/module8_eval.md
    python scripts/eval_module8.py --limit 3          # smoke test
"""
import argparse
import contextlib
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from datacopilot.pipeline import domain_notes, sql_generator  # noqa: E402

DEV_FILES = (ROOT / "data" / "questions" / "module6_dev.jsonl", ROOT / "data" / "questions" / "module7_gate_dev.jsonl")
OUT_DIR = ROOT / "data" / "results"
ARMS = ("before", "after")


def _flat(rows: list[list]) -> list[str]:
    out = []
    for row in rows:
        for v in row:
            if isinstance(v, float) and v.is_integer():
                v = int(v)
            out.append(str(v).strip().lower())
    return out


def contains_all(*expected) -> Callable[[list[list]], bool]:
    """Check: every expected value appears in some cell (numbers compared as whole numbers when whole)."""
    want = [str(e).lower() for e in expected]
    return lambda rows: all(w in _flat(rows) for w in want)


def contains_none(*unwanted) -> Callable[[list[list]], bool]:
    bad = [str(u).lower() for u in unwanted]
    return lambda rows: not any(b in _flat(rows) for b in bad)


def both(*checks) -> Callable[[list[list]], bool]:
    return lambda rows: all(c(rows) for c in checks)


def n_rows(n: int) -> Callable[[list[list]], bool]:
    return lambda rows: len(rows) == n


# (name, dataset, question, check). Sources: UAT (docs/testing/uat/UAT_RESULTS.md), the demo checklist /
# task sheet expected answers, and scripts/e2e_check.py. None of them is a test or held-out question.
PROBES = [
    ("tie: most titles (UAT P1)", "ipl", "Which team has the most trophies?",
     contains_all("Mumbai Indians", "Chennai Super Kings")),
    ("category: top by products (UAT P2)", "olist", "Which product category has the most products?",
     both(contains_all("bed_bath_table", 3029), contains_none("cama_mesa_banho"))),
    ("category: orders per category", "olist", "How many orders included each product category?",
     contains_none("cama_mesa_banho", "beleza_saude")),
    ("demo: rice top 5", "crop", "Which 5 states had the highest total rice production?", contains_all("West Bengal")),
    ("demo: payment types (Hinglish)", "olist", "Har payment type se kitne orders aaye?",
     contains_all("credit_card", 76505)),
    ("demo: wheat by year", "crop", "What was the total wheat production in each year from 2005 to 2014?", n_rows(10)),
    ("demo: IPL 2016", "ipl", "Who won IPL 2016?", contains_all("Sunrisers Hyderabad")),
    ("demo: Kohli runs (Hinglish)", "ipl", "Virat Kohli ne kitne runs banaye?", contains_all(9346)),
    ("demo: most used payment (Hinglish)", "olist", "Kis payment type se sabse zyada orders aaye?",
     both(contains_all("credit_card", 76505), n_rows(1))),
    ("demo: F1 team wins 2023", "f1", "How many Grand Prix races did each team win in 2023?",
     contains_all("Red Bull", 21, "Ferrari", 1)),
    ("demo: orders per month 2017", "olist", "How many orders were placed in each month of 2017?", n_rows(12)),
    ("e2e: distinct states", "crop", "How many distinct states are in the data?", contains_all(33)),
    ("e2e: Kohli runs", "ipl", "How many runs has Virat Kohli scored?", contains_all(9346)),
]


def load_dev(files=DEV_FILES) -> list[dict]:
    """Answerable dev questions with a gold answer; refuses test / held-out rows."""
    rows = []
    for f in files:
        for line in Path(f).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("split") in ("test", "heldout"):
                raise ValueError(f"{f}: {row['id']} is in split {row['split']}")
            if row.get("answerable") and row.get("gold_answer") is not None:
                rows.append(row)
    return rows


@contextlib.contextmanager
def arm(name: str):
    """Switch the prompt and notes to the Module 7 ('before') or Module 8 ('after') behaviour."""
    if name not in ARMS:
        raise ValueError(name)
    saved_rule, saved_notes = sql_generator.TIE_RULE, dict(domain_notes.NOTES)
    try:
        if name == "before":
            sql_generator.TIE_RULE = ""
            domain_notes.NOTES.pop("olist", None)
        yield
    finally:
        sql_generator.TIE_RULE = saved_rule
        domain_notes.NOTES.clear()
        domain_notes.NOTES.update(saved_notes)


def compare(records: pd.DataFrame) -> dict:
    """Per-arm totals and the ship rule: nothing right before is wrong after; the tie probe passes."""
    out = {}
    for a in ARMS:
        r = records[records.arm == a]
        dev, probes = r[r.kind == "dev"], r[r.kind == "probe"]
        out[a] = {"dev_n": len(dev), "strict": int(dev.strict.sum()), "relaxed": int(dev.relaxed.sum()),
                  "probes_n": len(probes), "probes_ok": int(probes.strict.sum())}
    wide = records.pivot_table(index=["kind", "id"], columns="arm", values="strict", aggfunc="first")
    out["regressions"] = sorted(i for (_, i), row in wide.iterrows() if row.get("before") and not row.get("after"))
    out["gains"] = sorted(i for (_, i), row in wide.iterrows() if row.get("after") and not row.get("before"))
    tie = records[(records.arm == "after") & (records.id.str.startswith("tie:"))]
    out["tie_probe"] = bool(len(tie)) and bool(tie.strict.all())
    out["ship"] = not out["regressions"] and out["tie_probe"]
    return out


def report(records: pd.DataFrame, summary: dict) -> str:
    b, a = summary["before"], summary["after"]
    lines = ["# Module 8: tie rule (I-11) and olist category note (I-12), before / after (Groq)", "",
             "SQL step only (no gate), as in the Module 6 dev evaluation; dev, demo, e2e and UAT questions only.", "",
             "| | before (Module 7) | after (Module 8) |", "|---|---|---|",
             f"| Dev questions, strict ({b['dev_n']}) | {b['strict']} | {a['strict']} |",
             f"| Dev questions, relaxed | {b['relaxed']} | {a['relaxed']} |",
             f"| Probes passed ({b['probes_n']}) | {b['probes_ok']} | {a['probes_ok']} |", "",
             f"- Right before, wrong after (strict): **{', '.join(summary['regressions']) or 'none'}**",
             f"- Wrong before, right after (strict): {', '.join(summary['gains']) or 'none'}",
             f"- Tie probe (UAT \"most trophies\" returns MI and CSK): **{'pass' if summary['tie_probe'] else 'FAIL'}**",
             f"- Ship rule (no regression and the tie probe passes): **{'met' if summary['ship'] else 'NOT met'}**", "",
             "## Probes", "", "| Probe | before | after | after SQL |", "|---|---|---|---|"]
    probes = records[records.kind == "probe"]
    for pid in dict.fromkeys(probes.id):
        r = probes[probes.id == pid].set_index("arm")
        sql = str(r.loc["after", "sql"]).replace("\n", " ").replace("|", "\\|")
        lines.append(f"| {pid} | {'ok' if r.loc['before', 'strict'] else 'no'} | "
                     f"{'ok' if r.loc['after', 'strict'] else 'no'} | `{sql}` |")
    changed = records[records.kind == "dev"].pivot_table(index="id", columns="arm", values="strict", aggfunc="first")
    changed = changed[changed["before"] != changed["after"]]
    if len(changed):
        lines += ["", "## Dev questions whose strict result changed", "", "| id | before | after |", "|---|---|---|"]
        lines += [f"| {i} | {bool(r['before'])} | {bool(r['after'])} |" for i, r in changed.iterrows()]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--limit", type=int, help="only the first N dev questions and N probes (smoke test)")
    parser.add_argument("--tokens-per-min", type=int, default=6000)
    parser.add_argument("--out", type=Path, help="Markdown report")
    args = parser.parse_args(argv)

    from datacopilot import service
    from datacopilot.pipeline.evidence import question_evidence
    from datacopilot.pipeline.llm import RateLimitRetry, UsageMeter, get_provider
    from datacopilot.pipeline.runner import SQLAttemptError, answer
    from datacopilot.questions import DIALECT
    from eval_questions import result_rows, score
    from perf_check import TokenPacer

    store = service.DatasetStore()
    store.open_all()
    provider = RateLimitRetry(get_provider())
    pacer = TokenPacer(args.tokens_per_min)
    dev = load_dev()[: args.limit] if args.limit else load_dev()
    probes = PROBES[: args.limit] if args.limit else PROBES
    items = [("dev", r["id"], r["dataset"], r["question"], r) for r in dev] + \
            [("probe", name, ds, q, check) for name, ds, q, check in probes]
    records, stamp = [], datetime.now().strftime("%Y%m%d_%H%M%S")
    for n, (kind, qid, dataset, question, extra) in enumerate(items, 1):
        ds = store.get(dataset)
        for a in ARMS:
            with arm(a):
                evidence, _ = question_evidence(dataset, question, ds.index)
                meter = UsageMeter(provider)
                pacer.acquire()
                start = time.monotonic()
                rec = {"kind": kind, "id": qid, "dataset": dataset, "question": question, "arm": a,
                       "sql": "", "strict": False, "relaxed": False, "error": ""}
                try:
                    with ds.lock:
                        sql, df = answer(ds.conn, question, ds.schema,
                                         lambda *x, **k: sql_generator.generate_sql(*x, provider=meter, **k),
                                         evidence=evidence, dialect=DIALECT[dataset])
                    rows = result_rows(df)
                    rec["sql"] = sql
                    if kind == "dev":
                        rec["strict"], rec["relaxed"] = score(extra, rows)
                    else:
                        rec["strict"] = rec["relaxed"] = bool(extra(rows))
                except SQLAttemptError as err:
                    rec.update(sql=err.sql or "", error=str(err)[:300])
                pacer.record(meter.usage.total if meter.usage.calls else None)
                rec["tokens"] = meter.usage.total
                rec["seconds"] = round(time.monotonic() - start, 2)
            records.append(rec)
        print(f"{n}/{len(items)} {qid}: before {records[-2]['strict']}, after {records[-1]['strict']}", flush=True)
    df = pd.DataFrame(records)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = OUT_DIR / f"module8_eval_{stamp}.csv"
    df.to_csv(csv_path, index=False)
    summary = compare(df)
    text = report(df, summary) + f"\nRaw results: `{csv_path.relative_to(ROOT)}` (gitignored).\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
