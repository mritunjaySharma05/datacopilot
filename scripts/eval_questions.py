"""Evaluate the SQL pipeline on our own answerable question sets (Module 4, step 3).

Each question runs through runner.answer in validated mode (schema check + one retry)
and/or baseline mode (one attempt, no schema check; read-only guard kept), and the result
is compared with the stored gold_answer:

  strict   same rows and values as the gold answer (datacopilot.questions.answers_match;
           row order only matters if the gold SQL has an outer ORDER BY)
  relaxed  secondary metric (answers_match_relaxed), rules fixed on 2026-11-18 after seeing the
           first step 3 results: every gold column appears in the result (extra columns and
           unrounded averages allowed) OR exactly the non-aggregate key columns appear (the
           count is left out); row order only matters for ranking / top-N questions (gold
           has ORDER BY and LIMIT > 1)

Olist runs as SQLite on olist.sqlite; IPL, F1 and crop as DuckDB on the processed CSVs.

Usage:
    python scripts/eval_questions.py                         # test split, csv + hinglish, both modes
    python scripts/eval_questions.py --sets heldout          # human held-out answerable questions
    python scripts/eval_questions.py --modes validated --limit 5
    python scripts/eval_questions.py --rescore data/results/questions_*.csv --report R.md
                                     # re-run stored SQL, recompute metrics (no LLM)

The LLM comes from LLM_PROVIDER in .env (ollama = the Module 4 runs, or groq). HTTP 429 rate
limits are waited out (llm.RateLimitRetry). Runs with a provider other than ollama are saved as
questions_<mode>-<provider>_<label>_<stamp>.csv, so the Module 4 scripts that pick the newest
questions_<mode>_<label>_*.csv keep using the Ollama runs.
"""
import functools
import argparse
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from datacopilot.pipeline.evidence import MODES as EVIDENCE_MODES, question_evidence  # noqa: E402
from datacopilot.pipeline.executor import run_query  # noqa: E402
from datacopilot.pipeline.llm import LLMError, RateLimitRetry, get_provider  # noqa: E402
from datacopilot.pipeline.profiler import get_schema, get_sqlite_schema  # noqa: E402
from datacopilot.pipeline.runner import SQLAttemptError, answer  # noqa: E402
from datacopilot.pipeline.sql_generator import generate_sql  # noqa: E402
from datacopilot.pipeline.value_lookup import build_index  # noqa: E402
from datacopilot.questions import (  # noqa: E402
    DIALECT, PROCESSED_DIR, QUESTIONS_DIR, answers_match, answers_match_relaxed, connect, is_ordered,
    is_ranking, key_columns, load_dev, load_heldout, load_question_set, normalize_value,
)

DEFAULT_OUT_DIR = ROOT / "data" / "results"
DEFAULT_REPORT = ROOT / "docs" / "results" / "questions.md"
SETS = ("csv", "hinglish", "heldout", "dev")
MODES = ("validated", "baseline")


def load_questions(sets: list[str], split: str, questions_dir: Path = QUESTIONS_DIR) -> list[dict]:
    """Answerable questions from the chosen sets. `split` (train / test / all) does not apply to heldout or dev."""
    rows = []
    for name in sets:
        if name == "heldout":
            rows += [{**r, "question_set": "heldout"} for r in load_heldout(questions_dir) if r["answerable"]]
        elif name == "dev":  # Module 6 dev set (split "dev"); --split does not apply
            rows += [{**r, "question_set": "dev"} for r in load_dev(questions_dir)]
        else:
            chosen = None if split == "all" else split
            rows += [{**r, "question_set": name} for r in load_question_set(name, chosen, questions_dir)]
    return rows


class Datasets:
    """One open connection and schema per dataset, reused across questions."""

    def __init__(self, processed_dir: Path = PROCESSED_DIR):
        self.processed_dir, self._cache = processed_dir, {}

    def __call__(self, dataset: str) -> tuple[object, dict]:
        if dataset not in self._cache:
            conn = connect(dataset, self.processed_dir)
            schema = get_sqlite_schema(conn) if DIALECT[dataset] == "sqlite" else get_schema(conn)
            self._cache[dataset] = (conn, schema)
        return self._cache[dataset]

    def index(self, dataset: str):
        """Name-lookup index for a dataset (built on first use)."""
        key = ("index", dataset)
        if key not in self._cache:
            conn, schema = self(dataset)
            self._cache[key] = build_index(conn, dataset, schema)
        return self._cache[key]


def result_rows(df: pd.DataFrame) -> list[list]:
    """DataFrame -> rows normalized like the stored gold answers."""
    return [[normalize_value(v) for v in row] for row in df.itertuples(index=False, name=None)]


def score(row: dict, rows: list[list]) -> tuple[bool, bool]:
    """(strict, relaxed) for one question's predicted result rows."""
    gold, sql, dialect = row["gold_answer"], row["gold_sql"], DIALECT[row["dataset"]]
    return (answers_match(gold, rows, is_ordered(sql)),
            answers_match_relaxed(gold, rows, is_ranking(sql, dialect), key_columns(sql, dialect)))


def status_of(error: str) -> str:
    """Failure category from a SQLAttemptError message."""
    return "validation_failed" if error.startswith("Validation failed") else "execution_failed"


def evaluate_question(row: dict, conn, schema: dict, use_validator: bool = True,
                      generate: Callable[..., str] | None = None, evidence: str | None = None) -> dict:
    """Run one question through the pipeline and score it against its gold answer."""
    record = {"id": row["id"], "question_set": row["question_set"], "dataset": row["dataset"],
              "difficulty": row["difficulty"], "question": row["question"], "gold_sql": row["gold_sql"],
              "pred_sql": "", "status": "", "strict": False, "relaxed": False, "error": "", "seconds": 0.0}
    start = time.monotonic()
    try:
        sql, df = answer(conn, row["question"], schema, generate or generate_sql, evidence=evidence,
                         dialect=DIALECT[row["dataset"]], use_validator=use_validator)
    except SQLAttemptError as err:
        record.update(pred_sql=err.sql, error=str(err), status=status_of(str(err)))
    else:
        strict, relaxed = score(row, result_rows(df))
        record.update(pred_sql=sql, strict=strict, relaxed=relaxed)
        record["status"] = "correct" if record["strict"] else "wrong_result"
    record["seconds"] = round(time.monotonic() - start, 2)
    return record


def rescore(records: pd.DataFrame, questions: dict[str, dict], datasets: "Datasets") -> pd.DataFrame:
    """Re-run each stored pred_sql that executed and recompute strict / relaxed (no LLM call).

    Adds `strict_before` / `relaxed_before`; strict must not change (same SQL, same data).
    """
    out = records.copy()
    out["strict_before"], out["relaxed_before"] = out.strict, out.relaxed
    for i, rec in out.iterrows():
        if rec.status not in ("correct", "wrong_result"):
            continue
        row = questions[rec.id]
        conn, _ = datasets(row["dataset"])
        strict, relaxed = score(row, result_rows(run_query(conn, rec.pred_sql, dialect=DIALECT[row["dataset"]])))
        out.loc[i, ["strict", "relaxed"]] = [strict, relaxed]
    return out


def accuracy_table(records: pd.DataFrame, by: str) -> pd.DataFrame:
    """Strict / relaxed accuracy per mode and group (plus 'all')."""
    parts = []
    for (mode, group), g in records.groupby(["mode", by]):
        parts.append({"mode": mode, by: group, "n": len(g), "strict": g.strict.mean(), "relaxed": g.relaxed.mean()})
    for mode, g in records.groupby("mode"):
        parts.append({"mode": mode, by: "all", "n": len(g), "strict": g.strict.mean(), "relaxed": g.relaxed.mean()})
    return pd.DataFrame(parts)


def report(records: pd.DataFrame, title: str) -> str:
    """Markdown summary: accuracy by set, dataset, difficulty; failure categories."""
    lines = [f"# {title}", "", "Generated by `scripts/eval_questions.py`. Strict (primary) = same rows and values as",
             "the gold answer. Relaxed (secondary; rules fixed after seeing the first step 3 results) = every gold",
             "column present (numbers at the gold precision) or exactly the non-aggregate key columns; row order",
             "only for ranking / top-N questions.", ""]
    for by in ("question_set", "dataset", "difficulty"):
        t = accuracy_table(records, by)
        modes = sorted(t["mode"].unique(), reverse=True)  # validated before baseline
        groups = [g for g in t[by].unique() if g != "all"] + ["all"]
        lines += [f"## Accuracy by {by.replace('_', ' ')}", "",
                  "| " + by + " | n | " + " | ".join(f"{m} strict | {m} relaxed" for m in modes) + " |",
                  "|---|---|" + "---|---|" * len(modes)]
        for grp in groups:
            cells, n = [], ""
            for m in modes:
                hit = t[(t["mode"] == m) & (t[by] == grp)]
                if hit.empty:
                    cells += ["", ""]
                    continue
                n = n or int(hit.n.iloc[0])  # first mode's count
                cells += [f"{100 * hit.strict.iloc[0]:.1f}%", f"{100 * hit.relaxed.iloc[0]:.1f}%"]
            name = f"**{grp}**" if grp == "all" else grp
            lines.append(f"| {name} | {n} | " + " | ".join(cells) + " |")
        lines.append("")
    counts = records.groupby(["mode", "status"]).size().unstack(fill_value=0)
    lines += ["## Outcomes", "", "| mode | " + " | ".join(counts.columns) + " |",
              "|---|" + "---|" * len(counts.columns)]
    lines += [f"| {m} | " + " | ".join(str(int(v)) for v in counts.loc[m]) + " |" for m in counts.index]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Execution accuracy on our own question sets.")
    parser.add_argument("--sets", nargs="+", choices=SETS, default=["csv", "hinglish"])
    parser.add_argument("--split", choices=("train", "test", "all"), default="test")
    parser.add_argument("--modes", nargs="+", choices=MODES, default=list(MODES))
    parser.add_argument("--limit", type=int, default=None, help="Only the first N questions (smoke test)")
    parser.add_argument("--evidence", choices=EVIDENCE_MODES, default="none",
                        help="Prompt evidence: none (Module 4/5 prompt), notes, or notes+lookup (Module 6)")
    parser.add_argument("--questions-dir", type=Path, default=QUESTIONS_DIR)
    parser.add_argument("--processed-dir", type=Path, default=PROCESSED_DIR)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--report", type=Path, default=None, help=f"Markdown summary (e.g. {DEFAULT_REPORT})")
    parser.add_argument("--rescore", nargs="+", type=Path, metavar="CSV",
                        help="Recompute metrics for stored runs; writes <name>_rescored.csv next to each")
    args = parser.parse_args(argv)
    if args.rescore:
        return rescore_files(args.rescore, args.questions_dir, args.processed_dir, args.report)

    try:
        provider = RateLimitRetry(get_provider())
    except LLMError as err:
        print(f"LLM error: {err}", file=sys.stderr)
        return 1
    generate = functools.partial(generate_sql, provider=provider)
    llm = f"{provider.name}:{provider.model}"
    suffix = ("" if provider.name == "ollama" else f"-{provider.name}") + \
        ("" if args.evidence == "none" else f"-{args.evidence.replace('+', '-')}")
    questions = load_questions(args.sets, args.split, args.questions_dir)[: args.limit]
    datasets = Datasets(args.processed_dir)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    label = f"{'+'.join(args.sets)}_{args.split}"
    print(f"LLM: {llm} | evidence: {args.evidence}")
    all_records = []
    for mode in args.modes:
        print(f"Mode: {mode} | sets: {', '.join(args.sets)} | split: {args.split} | questions: {len(questions)}")
        records = []
        out = args.out_dir / f"questions_{mode}{suffix}_{label}_{stamp}.csv"
        partial = out.with_name(out.stem + "_partial.csv")
        out.parent.mkdir(parents=True, exist_ok=True)
        for i, row in enumerate(questions, 1):
            conn, schema = datasets(row["dataset"])
            try:
                evidence, matches = question_evidence(
                    row["dataset"], row["question"],
                    datasets.index(row["dataset"]) if args.evidence == "notes+lookup" else None, args.evidence)
                rec = evaluate_question(row, conn, schema, use_validator=mode == "validated", generate=generate,
                                        evidence=evidence)
            except (requests.ConnectionError, requests.Timeout):
                print(f"Could not reach the LLM ({llm}) after retries; {len(records)} results kept in {partial}",
                      file=sys.stderr)
                return 1
            records.append({**rec, "mode": mode, "llm": llm, "evidence_mode": args.evidence,
                            "name_hints": "; ".join(f"{'+'.join(m.words)}={m.value}" for m in matches),
                            **{k: row[k] for k in ("purpose", "language") if k in row}})
            mark = "OK  " if rec["strict"] else ("ok~ " if rec["relaxed"] else "FAIL")
            note = f" ({rec['error'][:70]})" if rec["error"] else ""
            print(f"[{i}/{len(questions)}] {mark} {rec['id']} {rec['seconds']:.1f}s{note}")
            pd.DataFrame(records).to_csv(partial, index=False)  # progress survives a crash
        df = pd.DataFrame(records)
        df.to_csv(out, index=False)
        partial.unlink(missing_ok=True)
        print(f"{mode}: strict {df.strict.mean():.1%}, relaxed {df.relaxed.mean():.1%} | saved {out} "
              f"| waits so far {provider.waits} ({provider.waited_s:.0f} s), "
              f"timeouts / dropped calls retried {provider.transient_retries}\n")
        all_records += records
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        title = f"Pipeline accuracy: {', '.join(args.sets)} ({args.split if args.sets != ['heldout'] else 'heldout'})"
        args.report.write_text(report(pd.DataFrame(all_records), title), encoding="utf-8")
        print(f"Report: {args.report}")
    return 0


def rescore_files(paths: list[Path], questions_dir: Path, processed_dir: Path, report_path: Path | None) -> int:
    """Rescore stored run CSVs; exit code 1 if any strict result changed."""
    questions = {r["id"]: r for r in load_questions(list(SETS), "all", questions_dir)}
    datasets, frames, changed = Datasets(processed_dir), [], 0
    for path in paths:
        df = rescore(pd.read_csv(path), questions, datasets)
        changed += int((df.strict != df.strict_before).sum())
        out = path.with_name(f"{path.stem}_rescored.csv")
        df.to_csv(out, index=False)
        print(f"{path.name}: strict {df.strict.mean():.1%} (was {df.strict_before.mean():.1%}), "
              f"relaxed {df.relaxed.mean():.1%} (was {df.relaxed_before.mean():.1%}) -> {out.name}")
        frames.append(df)
    if report_path:
        sets = sorted(pd.concat(frames).question_set.unique())
        report_path.write_text(report(pd.concat(frames), f"Pipeline accuracy: {', '.join(sets)} (rescored)"),
                               encoding="utf-8")
        print(f"Report: {report_path}")
    if changed:
        print(f"WARNING: {changed} strict result(s) changed on rescoring", file=sys.stderr)
    return 1 if changed else 0


if __name__ == "__main__":
    sys.exit(main())
