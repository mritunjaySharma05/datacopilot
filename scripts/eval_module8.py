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
Runs are paced under the Groq per-minute token budget using the token counts Groq reports; short 429s are
waited out (BatchProvider: 60 s per request, at most 2 min per wait).
Groq's free plan also caps tokens per day (200,000, rolling 24 h): a 429 asking to wait more than
DAILY_CAP_WAIT_S stops the run cleanly; every record is already in the CSV, so --resume continues it.

Modes:
  both         every question in both arms
  after-first  every question with the Module 8 prompt; the Module 7 prompt only where that answer is
               wrong (to tell a regression from a question that was always wrong). Same ship rule:
               nothing right before is wrong after. About half the tokens of "both".

    python scripts/eval_module8.py --out docs/results/module8_eval.md
    python scripts/eval_module8.py --mode after-first --seed-log data/results/module8_eval_run.log \
        --resume data/results/module8_eval.csv --out docs/results/module8_eval.md
    python scripts/eval_module8.py --limit 3          # smoke test
    # run-to-run check of single questions: each one N times per arm, own CSV and report
    python scripts/eval_module8.py --only gdev-002,gdev-048 --repeats 3 \
        --resume data/results/module8_rerun.csv --out docs/results/module8_rerun.md
"""
import argparse
import contextlib
import csv
import json
import re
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
DAILY_CAP_WAIT_S = 120   # a 429 asking to wait longer than this is the daily token cap, not the minute one
MAX_WAIT_S = 120         # longest single wait before a retry
REQUEST_TIMEOUT_S = 60   # per Groq request
FIELDS = ["kind", "id", "dataset", "question", "arm", "sql", "strict", "relaxed", "error", "tokens", "seconds", "source"]
LOG_LINE = re.compile(r"^\d+/\d+ (?P<id>.+?): before (?P<before>True|False), after (?P<after>True|False)$")


class DailyCapReached(Exception):
    """Groq's tokens-per-day cap: stop the run (records so far are saved) and resume later."""


class BatchProvider:
    """Groq provider wrapper for this batch run.

    - every request times out after REQUEST_TIMEOUT_S (set on the provider);
    - a 429 asking to wait more than `daily_cap_wait_s` is Groq's tokens-per-day cap (per-minute 429s ask for
      seconds): raise DailyCapReached so the run saves and exits instead of sleeping for hours;
    - shorter 429s and dropped / timed-out requests are retried, each wait capped at `max_wait_s`;
    - complete_with_usage passes Groq's token counts through, so UsageMeter and the pacer see real numbers
      (llm.RateLimitRetry hides them: that is why the first runs logged 0 tokens).
    """

    def __init__(self, inner, max_wait_s: float = MAX_WAIT_S, daily_cap_wait_s: float = DAILY_CAP_WAIT_S,
                 max_attempts: int = 6, max_transient: int = 3, sleep=time.sleep):
        self.inner, self.max_wait_s, self.daily_cap_wait_s = inner, max_wait_s, daily_cap_wait_s
        self.max_attempts, self.max_transient, self.sleep = max_attempts, max_transient, sleep
        self.name, self.model = inner.name, inner.model
        self.waited_s = 0.0
        if hasattr(inner, "timeout_s"):
            inner.timeout_s = REQUEST_TIMEOUT_S

    def complete_with_usage(self, prompt: str):
        import requests
        from datacopilot.pipeline.llm import LLMRateLimitError
        rate, transient = 0, 0
        while True:
            try:
                if hasattr(self.inner, "complete_with_usage"):
                    return self.inner.complete_with_usage(prompt)
                return self.inner.complete(prompt), None
            except LLMRateLimitError as err:
                wait = err.retry_after_s if err.retry_after_s is not None else 5.0
                if wait > self.daily_cap_wait_s:
                    raise DailyCapReached(f"Groq asks to wait {wait:.0f} s (daily token cap)") from err
                rate += 1
                if rate >= self.max_attempts:
                    raise
                wait = min(max(wait, 1.0), self.max_wait_s)
            except (requests.Timeout, requests.ConnectionError):
                transient += 1
                if transient > self.max_transient:
                    raise
                wait = min(10.0 * transient, self.max_wait_s)
            self.waited_s += wait
            self.sleep(wait)

    def complete(self, prompt: str) -> str:
        return self.complete_with_usage(prompt)[0]


def seed_from_log(path: Path, items: dict[str, tuple]) -> list[dict]:
    """Records from a stopped run's progress lines ("n/N id: before X, after Y"); strict only, no SQL."""
    out = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        m = LOG_LINE.match(line.strip())
        if not m or m["id"] not in items:
            continue
        kind, dataset, question = items[m["id"]]
        for a in ARMS:
            ok = m[a] == "True"
            out.append({"kind": kind, "id": m["id"], "dataset": dataset, "question": question, "arm": a,
                        "sql": "", "strict": ok, "relaxed": ok if ok else False, "error": "", "tokens": 0,
                        "seconds": 0.0, "source": f"log:{Path(path).name}"})
    return out


def plan_runs(items: list[tuple], done: set[tuple[str, str]], mode: str,
              after_strict: dict[str, bool]) -> list[tuple[tuple, str]]:
    """(item, arm) pairs still to run. after-first: phase 1 'after' for all; 'before' only where after is wrong."""
    if mode == "both":
        return [(it, a) for it in items for a in ARMS if (it[1], a) not in done]
    if mode != "after-first":
        raise ValueError(mode)
    todo = [(it, "after") for it in items if (it[1], "after") not in done]
    todo += [(it, "before") for it in items
             if (it[1], "before") not in done and after_strict.get(it[1]) is False]
    return todo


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
    def val(row, arm):   # True / False, or None when that arm was not run (after-first mode)
        v = row.get(arm)
        return None if v is None or v != v else bool(v)
    out["regressions"] = sorted(i for (_, i), row in wide.iterrows()
                                if val(row, "before") is True and val(row, "after") is False)
    out["gains"] = sorted(i for (_, i), row in wide.iterrows()
                          if val(row, "after") is True and val(row, "before") is False)
    out["missing_after"] = sorted(i for (_, i), row in wide.iterrows() if val(row, "after") is None)
    tie = records[(records.arm == "after") & (records.id.str.startswith("tie:"))]
    out["tie_probe"] = bool(len(tie)) and bool(tie.strict.all())
    # A question only in "after" that is wrong there needs its "before" run to tell a regression apart.
    out["unresolved"] = sorted(i for (_, i), row in wide.iterrows()
                               if val(row, "after") is False and val(row, "before") is None)
    out["ship"] = not out["regressions"] and not out["unresolved"] and not out["missing_after"] and out["tie_probe"]
    return out


def repeat_plan(items: list[tuple], ids: list[str], repeats: int) -> list[tuple[tuple, str, int]]:
    """(item, arm, k) for every named question, each arm, k = 1..repeats; arms interleaved to spread drift."""
    chosen = [it for it in items if it[1] in ids]
    missing = sorted(set(ids) - {it[1] for it in chosen})
    if missing:
        raise ValueError(f"unknown question ids: {', '.join(missing)}")
    return [(it, a, k) for it in chosen for k in range(1, repeats + 1) for a in ARMS]


def repeat_report(records: pd.DataFrame) -> str:
    """Per question and arm: how many repeats were strict / relaxed correct, and the distinct answers' SQL."""
    lines = ["# Module 8: run-to-run check of the regressed dev questions (Groq)", "",
             "Each question ran several times with the Module 7 prompt (before) and the Module 8 prompt (after), "
             "SQL step only, as in `module8_eval.md`.", "",
             "| id | arm | runs | strict correct | relaxed correct | distinct SQL |", "|---|---|---|---|---|---|"]
    for (qid, a), g in records.groupby(["id", "arm"], sort=True):
        lines.append(f"| {qid} | {a} | {len(g)} | {int(g.strict.sum())} | {int(g.relaxed.sum())} | "
                     f"{g.sql.str.replace(r'\s+', ' ', regex=True).nunique()} |")
    return "\n".join(lines) + "\n"


def _mark(v) -> str:
    return "-" if v is None or v != v else ("ok" if bool(v) else "no")


def report(records: pd.DataFrame, summary: dict, mode: str = "both") -> str:
    b, a = summary["before"], summary["after"]
    lines = ["# Module 8: tie rule (I-11) and olist category note (I-12), before / after (Groq)", "",
             "SQL step only (no gate), as in the Module 6 dev evaluation; dev, demo, e2e and UAT questions only.", ""]
    if mode == "after-first":
        lines += ["Mode **after-first** (Groq free-plan daily token cap): every question ran with the Module 8 "
                  "prompt; the Module 7 prompt ran only where that answer was wrong, plus the questions that "
                  "had already run both arms before the cap stopped the first run. \"before\" totals therefore "
                  "cover fewer questions than \"after\".", ""]
    lines += ["| | before (Module 7) | after (Module 8) |", "|---|---|---|",
              f"| Dev questions run | {b['dev_n']} | {a['dev_n']} |",
              f"| ... strict correct | {b['strict']} | {a['strict']} |",
              f"| ... relaxed correct | {b['relaxed']} | {a['relaxed']} |",
              f"| Probes run / passed | {b['probes_n']} / {b['probes_ok']} | {a['probes_n']} / {a['probes_ok']} |", "",
              f"- Right before, wrong after (strict): **{', '.join(summary['regressions']) or 'none'}**",
              f"- Wrong before, right after (strict): {', '.join(summary['gains']) or 'none'}",
              f"- Wrong after with no before run yet (unresolved): {', '.join(summary['unresolved']) or 'none'}",
              f"- Not yet run with the new prompt: {', '.join(summary['missing_after']) or 'none'}",
              f"- Tie probe (UAT \"most trophies\" returns MI and CSK): **{'pass' if summary['tie_probe'] else 'FAIL'}**",
              f"- Ship rule (no regression, nothing unresolved, tie probe passes): "
              f"**{'met' if summary['ship'] else 'NOT met'}**", "",
              "## Probes", "", "| Probe | before | after | after SQL |", "|---|---|---|---|"]
    probes = records[records.kind == "probe"]
    for pid in dict.fromkeys(probes.id):
        r = probes[probes.id == pid].set_index("arm")
        get = lambda arm, col: r.loc[arm, col] if arm in r.index and col in r.columns else None   # noqa: E731
        sql = str(get("after", "sql") or "").replace("\n", " ").replace("|", "\\|")
        lines.append(f"| {pid} | {_mark(get('before', 'strict'))} | {_mark(get('after', 'strict'))} | `{sql}` |")
    dev = records[records.kind == "dev"].pivot_table(index="id", columns="arm", values="strict", aggfunc="first")
    if {"before", "after"} <= set(dev.columns):
        both = dev.dropna(subset=["before", "after"])
        changed = both[both["before"] != both["after"]]
        if len(changed):
            lines += ["", "## Dev questions whose strict result changed", "", "| id | before | after |", "|---|---|---|"]
            lines += [f"| {i} | {bool(r['before'])} | {bool(r['after'])} |" for i, r in changed.iterrows()]
    return "\n".join(lines) + "\n"


def load_records(path: Path | None) -> list[dict]:
    """Records saved by an earlier (stopped) run, so it can be resumed."""
    if not path or not Path(path).exists():
        return []
    df = pd.read_csv(path, keep_default_na=False)
    out = []
    for r in df.to_dict("records"):
        for col in ("strict", "relaxed"):
            r[col] = str(r[col]).strip().lower() == "true"
        out.append(r)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--limit", type=int, help="only the first N dev questions and N probes (smoke test)")
    parser.add_argument("--tokens-per-min", type=int, default=6000)
    parser.add_argument("--mode", choices=("both", "after-first"), default="both")
    parser.add_argument("--resume", type=Path, help="CSV to continue (and append to); created if missing")
    parser.add_argument("--seed-log", type=Path, help="progress log of a stopped run (results without SQL)")
    parser.add_argument("--out", type=Path, help="Markdown report")
    parser.add_argument("--only", help="comma-separated question ids (with --repeats)")
    parser.add_argument("--repeats", type=int, default=0, help="run each --only question N times per arm")
    args = parser.parse_args(argv)

    from datacopilot import service
    from datacopilot.pipeline.evidence import question_evidence
    from datacopilot.pipeline.llm import UsageMeter, get_provider
    from datacopilot.pipeline.runner import SQLAttemptError, answer
    from datacopilot.questions import DIALECT
    from eval_questions import result_rows, score
    from perf_check import TokenPacer

    dev = load_dev()[: args.limit] if args.limit else load_dev()
    probes = PROBES[: args.limit] if args.limit else PROBES
    items = [("dev", r["id"], r["dataset"], r["question"], r) for r in dev] + \
            [("probe", name, ds, q, check) for name, ds, q, check in probes]
    csv_path = args.resume or OUT_DIR / f"module8_eval_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    records = load_records(csv_path)
    if args.seed_log:
        have = {(r["id"], r["arm"]) for r in records}
        seeded = [r for r in seed_from_log(args.seed_log, {it[1]: (it[0], it[2], it[3]) for it in items})
                  if (r["id"], r["arm"]) not in have]
        records += seeded
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        with open(csv_path, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            if f.tell() == 0:
                w.writeheader()
            w.writerows(seeded)
        print(f"seeded {len(seeded)} records from {args.seed_log}", flush=True)

    store = service.DatasetStore()
    store.open_all()
    provider = BatchProvider(get_provider())
    pacer = TokenPacer(args.tokens_per_min)

    def run_one(item, a) -> dict:
        kind, qid, dataset, question, extra = item
        ds = store.get(dataset)
        with arm(a):
            evidence, _ = question_evidence(dataset, question, ds.index)
            meter = UsageMeter(provider)
            pacer.acquire()
            start = time.monotonic()
            rec = {"kind": kind, "id": qid, "dataset": dataset, "question": question, "arm": a,
                   "sql": "", "strict": False, "relaxed": False, "error": "", "source": "run"}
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
        return rec

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if args.repeats:
        ids = [i.strip() for i in (args.only or "").split(",") if i.strip()]
        done = {(r["id"], r["arm"], r.get("source")) for r in records}
        stopped = None
        with open(csv_path, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            if f.tell() == 0:
                w.writeheader()
            for item, a, k in repeat_plan(items, ids, args.repeats):
                if (item[1], a, f"repeat:{k}") in done:
                    continue
                try:
                    rec = run_one(item, a)
                except DailyCapReached as err:
                    stopped = str(err)
                    break
                rec["source"] = f"repeat:{k}"
                records.append(rec)
                w.writerow({c: rec.get(c, "") for c in FIELDS})
                f.flush()
                print(f"{item[1]} [{a}] run {k}: {rec['strict']} ({rec['tokens']} tokens)", flush=True)
        text = repeat_report(pd.DataFrame(records)) + (f"\n**Run stopped early:** {stopped}.\n" if stopped else "")
        if args.out:
            args.out.write_text(text, encoding="utf-8")
        print(text)
        return 2 if stopped else 0
    stopped = None
    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if f.tell() == 0:
            w.writeheader()
        for _phase in range(2):   # after-first: phase 2 runs "before" for answers that phase 1 got wrong
            done = {(r["id"], r["arm"]) for r in records}
            after_strict = {r["id"]: bool(r["strict"]) for r in records if r["arm"] == "after"}
            todo = plan_runs(items, done, args.mode, after_strict)
            for n, (item, a) in enumerate(todo, 1):
                try:
                    rec = run_one(item, a)
                except DailyCapReached as err:
                    stopped = str(err)
                    break
                records.append(rec)
                w.writerow({k: rec.get(k, "") for k in FIELDS})
                f.flush()
                print(f"{n}/{len(todo)} {item[1]} [{a}]: {rec['strict']} ({rec['tokens']} tokens)", flush=True)
            if stopped or args.mode == "both":
                break
    df = pd.DataFrame(records)
    summary = compare(df)
    text = report(df, summary, args.mode) + f"\nRaw results: `{Path(csv_path).resolve().relative_to(ROOT)}` (gitignored).\n"
    if stopped:
        text += f"\n**Run stopped early:** {stopped}. Resume with the same --resume CSV later.\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 2 if stopped else 0


if __name__ == "__main__":
    sys.exit(main())
