"""Build and validate the evaluation question sets in data/questions/.

The JSONL files are the source of truth for the authored fields (id, dataset, question,
gold_sql, answerable, unanswerable_type, difficulty; Hinglish rows also source_id).

    python scripts/build_questions.py          # fill gold_answer + split, drop failing rows, validate
    python scripts/build_questions.py --check  # validate only (CI): exits 1 on any problem

Build: runs every gold_sql on data/processed and stores the result as gold_answer; drops
answerable rows whose SQL fails or returns nothing; assigns the seeded stratified split;
copies gold_sql / gold_answer / difficulty / split from the English original to each
Hinglish row (so a test question never leaks into train through its translation).

Check: field schema and allowed values, unique ids and questions, balanced unanswerable
types, expected counts, splits equal to the seeded assignment (~70/30), Hinglish linked to
its English source, and every gold_sql re-run gives the stored gold_answer.

The human held-out set (human_heldout.jsonl, split "heldout") is built and checked the same
way, but never gets a train/test split and is never dropped from: a failing gold_sql is
reported as a problem instead. The Module 6 dev set (module6_dev.jsonl, split "dev", all
answerable, each row tagged with a language and a purpose) is handled the same way, and so is the
Module 7 gate dev set (module7_gate_dev.jsonl, split "gate_dev", answerable and unanswerable rows,
each tagged with a language and a purpose; "unanswerable" exactly for the unanswerable rows).
"""
import argparse
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from datacopilot.questions import (  # noqa: E402
    DATASETS, DEV_FILE, DEV_PURPOSES, DEV_SPLIT, DIFFICULTIES, GATE_DEV_FILE, GATE_DEV_PURPOSES, GATE_DEV_SPLIT, FIELDS, HELDOUT_FILE, HELDOUT_SPLIT, LANGUAGES, QUESTIONS_DIR, PROCESSED_DIR, SET_FILES, TEST_SHARE, UNANSWERABLE_TYPES,
    answers_match, assign_splits, connect, is_ordered, read_jsonl, run_gold, write_jsonl, MAX_ANSWER_ROWS,
)

# Expected rows per dataset in each file.
# An int means exactly that many; a (min, max) tuple allows a small spread across datasets.
EXPECTED_PER_DATASET = {"csv": 50, "hinglish": 25, "unanswerable": 50, "hinglish_unanswerable": 25}
EXPECTED_TOTAL = {"hinglish_unanswerable": 100}
# Each Hinglish set is a translation of this source set.
HINGLISH_SOURCE = {"hinglish": "csv", "hinglish_unanswerable": "unanswerable"}
ANSWERABLE_SETS = {"csv", "hinglish"}
SPLIT_TOLERANCE = 0.05  # allowed deviation of each dataset's test share from TEST_SHARE


def norm_question(text: str) -> str:
    return " ".join(text.lower().split())


class Connections:
    """Lazily opened read-only connection per dataset."""

    def __init__(self, processed_dir: Path):
        self.processed_dir, self._conns = processed_dir, {}

    def __call__(self, dataset: str):
        if dataset not in self._conns:
            self._conns[dataset] = connect(dataset, self.processed_dir)
        return self._conns[dataset]


# ---------------------------------------------------------------- build

def build_answerable(rows: list[dict], conns: Connections) -> tuple[list[dict], list[str]]:
    """Fill gold_answer by running gold_sql; drop rows that fail, are empty or too large."""
    kept, dropped = [], []
    for row in rows:
        try:
            answer = run_gold(conns(row["dataset"]), row["gold_sql"], row["dataset"])
        except Exception as err:  # noqa: BLE001 - any failure means the gold SQL is unusable
            dropped.append(f"{row['id']}: gold_sql failed ({type(err).__name__}: {str(err)[:120]})")
            continue
        if not answer or all(v is None for r in answer for v in r):
            dropped.append(f"{row['id']}: gold_sql returned no data")
            continue
        if len(answer) > MAX_ANSWER_ROWS:
            dropped.append(f"{row['id']}: {len(answer)} rows (max {MAX_ANSWER_ROWS})")
            continue
        kept.append({**row, "answerable": True, "unanswerable_type": None, "gold_answer": answer})
    return kept, dropped


def build_unanswerable(rows: list[dict]) -> list[dict]:
    """Unanswerable rows have no gold SQL and no answer."""
    return [{**row, "answerable": False, "gold_sql": None, "gold_answer": None} for row in rows]


def with_splits(rows: list[dict]) -> list[dict]:
    splits = assign_splits(rows)
    return [{**row, "split": splits[row["id"]]} for row in rows]


INHERITED = ("dataset", "gold_sql", "gold_answer", "answerable", "unanswerable_type", "difficulty", "split")


def build_hinglish(rows: list[dict], sources: dict[str, dict]) -> tuple[list[dict], list[str]]:
    """Copy dataset, gold fields, label, difficulty and split from each row's English source."""
    kept, dropped = [], []
    for row in rows:
        src = sources.get(row.get("source_id"))
        if src is None:
            dropped.append(f"{row['id']}: source {row.get('source_id')} not found")
            continue
        kept.append({**row, **{k: src[k] for k in INHERITED}})
    return kept, dropped


def build(questions_dir: Path, processed_dir: Path) -> list[str]:
    """Rebuild all question files in place; return messages about dropped rows."""
    conns = Connections(processed_dir)
    messages = []
    csv_rows, dropped = build_answerable(read_jsonl(questions_dir / SET_FILES["csv"]), conns)
    messages += dropped
    csv_rows = with_splits(csv_rows)
    write_jsonl(questions_dir / SET_FILES["csv"], csv_rows)

    un_rows = with_splits(build_unanswerable(read_jsonl(questions_dir / SET_FILES["unanswerable"])))
    write_jsonl(questions_dir / SET_FILES["unanswerable"], un_rows)

    sources = {"csv": {r["id"]: r for r in csv_rows}, "unanswerable": {r["id"]: r for r in un_rows}}
    for name, source in HINGLISH_SOURCE.items():
        path = questions_dir / SET_FILES[name]
        if path.exists():
            hi_rows, dropped = build_hinglish(read_jsonl(path), sources[source])
            messages += dropped
            write_jsonl(path, hi_rows)
    heldout_path = questions_dir / HELDOUT_FILE
    if heldout_path.exists():
        heldout, failed = build_heldout(read_jsonl(heldout_path), conns)
        messages += failed
        write_jsonl(heldout_path, heldout)
    dev_path = questions_dir / DEV_FILE
    if dev_path.exists():
        dev, failed = build_heldout(read_jsonl(dev_path), conns, label="dev")
        messages += failed
        write_jsonl(dev_path, dev)
    gate_path = questions_dir / GATE_DEV_FILE
    if gate_path.exists():
        gate, failed = build_heldout(read_jsonl(gate_path), conns, label="gate dev")
        messages += failed
        write_jsonl(gate_path, gate)
    return messages


def build_heldout(rows: list[dict], conns: Connections, label: str = "held-out") -> tuple[list[dict], list[str]]:
    """Fill gold_answer for answerable rows of an evaluation-only set; keep every row (failures are reported)."""
    out, failed = [], []
    for row in rows:
        row = {**row, "gold_answer": None}
        if row["answerable"]:
            try:
                row["gold_answer"] = run_gold(conns(row["dataset"]), row["gold_sql"], row["dataset"])
            except Exception as err:  # noqa: BLE001
                failed.append(f"{row['id']}: {label} gold_sql failed ({type(err).__name__}: {str(err)[:120]})")
        out.append(row)
    return out, failed


# ---------------------------------------------------------------- check

def check_schema(name: str, rows: list[dict], splits: tuple[str, ...] = ("train", "test")) -> list[str]:
    """Fields, types and allowed values for one file."""
    problems = []
    required = set(FIELDS) | ({"source_id"} if name in HINGLISH_SOURCE else set())
    for row in rows:
        rid = row.get("id", "?")
        missing = required - set(row)
        if missing:
            problems.append(f"{name}/{rid}: missing fields {sorted(missing)}")
            continue
        if row["dataset"] not in DATASETS:
            problems.append(f"{name}/{rid}: unknown dataset {row['dataset']!r}")
        if row["difficulty"] not in DIFFICULTIES:
            problems.append(f"{name}/{rid}: bad difficulty {row['difficulty']!r}")
        if row["split"] not in splits:
            problems.append(f"{name}/{rid}: bad split {row['split']!r}")
        if not isinstance(row["question"], str) or not row["question"].strip():
            problems.append(f"{name}/{rid}: empty question")
        if row["answerable"] is True:
            if row["unanswerable_type"] is not None:
                problems.append(f"{name}/{rid}: answerable but unanswerable_type set")
            if not row["gold_sql"] or not row["gold_answer"]:
                problems.append(f"{name}/{rid}: answerable but no gold_sql / gold_answer")
        elif row["answerable"] is False:
            if row["unanswerable_type"] not in UNANSWERABLE_TYPES:
                problems.append(f"{name}/{rid}: bad unanswerable_type {row['unanswerable_type']!r}")
            if row["gold_sql"] is not None or row["gold_answer"] is not None:
                problems.append(f"{name}/{rid}: unanswerable rows must have null gold_sql / gold_answer")
        else:
            problems.append(f"{name}/{rid}: answerable must be true/false")
    if name in ("heldout", "dev", "gate_dev"):  # checked by check_heldout / check_dev / check_gate_dev
        return problems
    expected_answerable = name in ANSWERABLE_SETS
    wrong = [r["id"] for r in rows if r.get("answerable") is not expected_answerable]
    if wrong:
        problems.append(f"{name}: rows with answerable != {expected_answerable}: {wrong[:5]}")
    return problems


def check_heldout(rows: list[dict], other: dict[str, list[dict]]) -> list[str]:
    """Held-out set: schema with split "heldout", a language tag, no question copied from another set."""
    problems = check_schema("heldout", rows, splits=(HELDOUT_SPLIT,))
    problems += [f"heldout/{r.get('id', '?')}: language must be one of {LANGUAGES}"
                 for r in rows if r.get("language") not in LANGUAGES]
    seen = {(r["dataset"], norm_question(r["question"])): r["id"] for rs in other.values() for r in rs}
    problems += [f"heldout/{r['id']}: same question as {seen[(r['dataset'], norm_question(r['question']))]}"
                 for r in rows if (r.get("dataset"), norm_question(r.get("question", ""))) in seen]
    other_ids = {r["id"] for rs in other.values() for r in rs}
    ids = Counter(r.get("id") for r in rows)
    problems += [f"heldout: duplicate id {i}" for i, n in ids.items() if n > 1 or i in other_ids]
    texts = Counter(norm_question(r.get("question", "")) for r in rows)
    problems += [f"heldout: duplicate question {q!r}" for q, n in texts.items() if n > 1]
    return problems


def check_dev(rows: list[dict], other: dict[str, list[dict]]) -> list[str]:
    """Dev set: schema with split "dev", all answerable, language and purpose tags, no copies of other sets."""
    problems = check_schema("dev", rows, splits=(DEV_SPLIT,))
    problems += [f"dev/{r.get('id', '?')}: dev questions must be answerable" for r in rows if r.get("answerable") is not True]
    problems += [f"dev/{r.get('id', '?')}: language must be one of {LANGUAGES}"
                 for r in rows if r.get("language") not in LANGUAGES]
    problems += [f"dev/{r.get('id', '?')}: purpose must be one of {DEV_PURPOSES}"
                 for r in rows if r.get("purpose") not in DEV_PURPOSES]
    seen = {(r["dataset"], norm_question(r["question"])): r["id"] for rs in other.values() for r in rs}
    problems += [f"dev/{r['id']}: same question as {seen[(r['dataset'], norm_question(r['question']))]}"
                 for r in rows if (r.get("dataset"), norm_question(r.get("question", ""))) in seen]
    other_ids = {r["id"] for rs in other.values() for r in rs}
    ids = Counter(r.get("id") for r in rows)
    problems += [f"dev: duplicate id {i}" for i, n in ids.items() if n > 1 or i in other_ids]
    texts = Counter(norm_question(r.get("question", "")) for r in rows)
    problems += [f"dev: duplicate question {q!r}" for q, n in texts.items() if n > 1]
    return problems


def check_gate_dev(rows: list[dict], other: dict[str, list[dict]]) -> list[str]:
    """Gate dev set: schema with split "gate_dev", language and purpose tags, no copies of other sets.

    The purpose is "unanswerable" exactly for unanswerable rows; answerable gold answers must not be empty,
    so the label "answerable" is backed by data.
    """
    problems = check_schema("gate_dev", rows, splits=(GATE_DEV_SPLIT,))
    problems += [f"gate_dev/{r.get('id', '?')}: language must be one of {LANGUAGES}"
                 for r in rows if r.get("language") not in LANGUAGES]
    problems += [f"gate_dev/{r.get('id', '?')}: purpose must be one of {GATE_DEV_PURPOSES}"
                 for r in rows if r.get("purpose") not in GATE_DEV_PURPOSES]
    problems += [f"gate_dev/{r.get('id', '?')}: purpose 'unanswerable' must match answerable = false"
                 for r in rows if r.get("purpose") in GATE_DEV_PURPOSES
                 and (r.get("purpose") == "unanswerable") != (r.get("answerable") is False)]
    problems += [f"gate_dev/{r.get('id', '?')}: gold answer has no value" for r in rows
                 if r.get("answerable") is True and r.get("gold_answer") is not None
                 and all(v is None for row in r["gold_answer"] for v in row)]
    seen = {(r["dataset"], norm_question(r["question"])): r["id"] for rs in other.values() for r in rs}
    problems += [f"gate_dev/{r['id']}: same question as {seen[(r['dataset'], norm_question(r['question']))]}"
                 for r in rows if (r.get("dataset"), norm_question(r.get("question", ""))) in seen]
    other_ids = {r["id"] for rs in other.values() for r in rs}
    ids = Counter(r.get("id") for r in rows)
    problems += [f"gate_dev: duplicate id {i}" for i, n in ids.items() if n > 1 or i in other_ids]
    texts = Counter((r.get("dataset"), norm_question(r.get("question", ""))) for r in rows)
    problems += [f"gate_dev: duplicate question {q!r}" for (_, q), n in texts.items() if n > 1]
    return problems


def check_counts(name: str, rows: list[dict]) -> list[str]:
    """Expected rows per dataset; unanswerable types balanced (per dataset, or overall for Hinglish)."""
    problems = []
    per_ds = Counter(r["dataset"] for r in rows)
    expected = EXPECTED_PER_DATASET[name]
    lo, hi = expected if isinstance(expected, tuple) else (expected, expected)
    for ds in DATASETS:
        if not lo <= per_ds[ds] <= hi:
            problems.append(f"{name}: {ds} has {per_ds[ds]} rows, expected {expected}")
    if name in EXPECTED_TOTAL and len(rows) != EXPECTED_TOTAL[name]:
        problems.append(f"{name}: {len(rows)} rows, expected {EXPECTED_TOTAL[name]}")
    if name == "hinglish_unanswerable":
        types = Counter(r["unanswerable_type"] for r in rows)
        if len(set(types.values())) > 1 or set(types) != set(UNANSWERABLE_TYPES):
            problems.append(f"hinglish_unanswerable: types not balanced: {dict(types)}")
    if name == "unanswerable":
        for ds in DATASETS:
            types = Counter(r["unanswerable_type"] for r in rows if r["dataset"] == ds)
            if len(set(types.values())) > 1 or set(types) != set(UNANSWERABLE_TYPES):
                problems.append(f"unanswerable: {ds} types not balanced: {dict(types)}")
    return problems


def check_splits(name: str, rows: list[dict], sources: dict[str, dict]) -> list[str]:
    """Splits follow the seeded assignment (Hinglish: the source row's split), ~70/30.

    `sources` maps id -> row of the set this Hinglish set was translated from.
    """
    problems = []
    if name in HINGLISH_SOURCE:
        for r in rows:
            src = sources.get(r["source_id"])
            if src is None:
                problems.append(f"{name}/{r['id']}: source_id {r['source_id']} not found")
            elif any(r[k] != src[k] for k in INHERITED):
                problems.append(f"{name}/{r['id']}: split/gold/label/difficulty differ from {src['id']}")
            elif norm_question(r["question"]) == norm_question(src["question"]):
                problems.append(f"{name}/{r['id']}: question identical to the English original")
    else:
        expected = assign_splits(rows)
        changed = [r["id"] for r in rows if r["split"] != expected[r["id"]]]
        if changed:
            problems.append(f"{name}: splits differ from the seeded assignment: {changed[:5]}")
    for ds in DATASETS:
        ds_rows = [r for r in rows if r["dataset"] == ds]
        if ds_rows:
            share = sum(r["split"] == "test" for r in ds_rows) / len(ds_rows)
            if abs(share - TEST_SHARE) > SPLIT_TOLERANCE:
                problems.append(f"{name}: {ds} test share {share:.0%} (target {TEST_SHARE:.0%})")
    return problems


def check_duplicates(all_rows: dict[str, list[dict]]) -> list[str]:
    """Ids unique across all files; question text unique within each file."""
    problems = []
    ids = Counter(r["id"] for rows in all_rows.values() for r in rows)
    problems += [f"duplicate id {i}" for i, n in ids.items() if n > 1]
    for name, rows in all_rows.items():
        texts = Counter((r["dataset"], norm_question(r["question"])) for r in rows)
        problems += [f"{name}: duplicate question in {ds}: {q!r}" for (ds, q), n in texts.items() if n > 1]
    return problems


def check_answers(rows: list[dict], conns: Connections) -> list[str]:
    """Re-run every gold_sql and compare with the stored gold_answer."""
    problems = []
    for row in rows:
        try:
            fresh = run_gold(conns(row["dataset"]), row["gold_sql"], row["dataset"])
        except Exception as err:  # noqa: BLE001
            problems.append(f"{row['id']}: gold_sql failed: {type(err).__name__}: {str(err)[:120]}")
            continue
        if not answers_match(row["gold_answer"], fresh, ordered=is_ordered(row["gold_sql"])):
            problems.append(f"{row['id']}: stored gold_answer differs from a fresh run")
    return problems


def check(questions_dir: Path, processed_dir: Path, run_sql: bool = True) -> list[str]:
    """Validate all files; return a list of problems (empty = valid)."""
    rows = {name: read_jsonl(questions_dir / f) for name, f in SET_FILES.items()}
    by_id = {name: {r["id"]: r for r in file_rows} for name, file_rows in rows.items()}
    problems, schema_ok = [], {}
    for name, file_rows in rows.items():
        schema = check_schema(name, file_rows)
        schema_ok[name] = not schema
        problems += schema
        if not schema:
            sources = by_id[HINGLISH_SOURCE[name]] if name in HINGLISH_SOURCE else {}
            problems += check_counts(name, file_rows) + check_splits(name, file_rows, sources)
    problems += check_duplicates(rows)
    # Re-run gold SQL whenever the English rows are well-formed, even if other checks failed,
    # so a wrong stored answer is always reported.
    heldout_path = questions_dir / HELDOUT_FILE
    heldout = read_jsonl(heldout_path) if heldout_path.exists() else []
    heldout_problems = check_heldout(heldout, rows) if heldout else []
    problems += heldout_problems
    dev_path = questions_dir / DEV_FILE
    dev = read_jsonl(dev_path) if dev_path.exists() else []
    dev_problems = check_dev(dev, {**rows, "heldout": heldout}) if dev else []
    problems += dev_problems
    gate_path = questions_dir / GATE_DEV_FILE
    gate = read_jsonl(gate_path) if gate_path.exists() else []
    gate_problems = check_gate_dev(gate, {**rows, "heldout": heldout, "dev": dev}) if gate else []
    problems += gate_problems
    conns = Connections(processed_dir)
    if run_sql and schema_ok["csv"]:
        problems += check_answers(rows["csv"], conns)
    if run_sql and heldout and not heldout_problems:
        problems += check_answers([r for r in heldout if r["answerable"]], conns)
    if run_sql and dev and not dev_problems:
        problems += check_answers(dev, conns)
    if run_sql and gate and not gate_problems:
        problems += check_answers([r for r in gate if r["answerable"]], conns)
    return problems


def summary(questions_dir: Path) -> str:
    """One line per file: rows, train/test, per-difficulty counts."""
    lines = []
    for name, f in SET_FILES.items():
        rows = read_jsonl(questions_dir / f)
        split = Counter(r["split"] for r in rows)
        diff = Counter(r["difficulty"] for r in rows)
        lines.append(f"  {f:30} {len(rows):4} rows | train {split['train']:3} test {split['test']:3} | "
                     + " ".join(f"{d} {diff[d]}" for d in DIFFICULTIES))
    if (questions_dir / HELDOUT_FILE).exists():
        rows = read_jsonl(questions_dir / HELDOUT_FILE)
        n_ans = sum(r["answerable"] for r in rows)
        lines.append(f"  {HELDOUT_FILE:30} {len(rows):4} rows | heldout (evaluation only) | "
                     f"answerable {n_ans} unanswerable {len(rows) - n_ans}")
    if (questions_dir / DEV_FILE).exists():
        rows = read_jsonl(questions_dir / DEV_FILE)
        purpose = Counter(r.get("purpose") for r in rows)
        lines.append(f"  {DEV_FILE:30} {len(rows):4} rows | dev (Module 6 validation) | "
                     + " ".join(f"{p} {purpose[p]}" for p in DEV_PURPOSES))
    if (questions_dir / GATE_DEV_FILE).exists():
        rows = read_jsonl(questions_dir / GATE_DEV_FILE)
        purpose = Counter(r.get("purpose") for r in rows)
        lines.append(f"  {GATE_DEV_FILE:30} {len(rows):4} rows | gate_dev (Module 7 gate tuning) | "
                     + " ".join(f"{p} {purpose[p]}" for p in GATE_DEV_PURPOSES))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Build / validate data/questions/*.jsonl")
    parser.add_argument("--check", action="store_true", help="Validate only; do not rewrite files")
    parser.add_argument("--questions-dir", type=Path, default=QUESTIONS_DIR)
    parser.add_argument("--processed-dir", type=Path, default=PROCESSED_DIR)
    args = parser.parse_args(argv)

    if not args.check:
        for message in build(args.questions_dir, args.processed_dir):
            print(f"dropped {message}")
    problems = check(args.questions_dir, args.processed_dir)
    print(summary(args.questions_dir))
    if problems:
        print(f"\n{len(problems)} problem(s):")
        for p in problems:
            print(f"  - {p}")
        return 1
    print("\nAll question sets valid.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
