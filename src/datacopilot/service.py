"""Answer one question end to end for the API: gate -> LLM writes SQL -> validator -> executor.

Kept free of HTTP so it can be tested directly; `datacopilot.api.main` is a thin layer on top.
Datasets are opened lazily and cached; each has a lock because one DuckDB / SQLite
connection is shared by the API's worker threads.
"""
import json
import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import pandas as pd

from datacopilot.pipeline.answerability import MODEL_PATH, THRESHOLD, bundle_options, load_model, predict_answerable
from datacopilot.pipeline.evidence import question_evidence
from datacopilot.pipeline.executor import MAX_ROWS
from datacopilot.pipeline.explainer import explain
from datacopilot.pipeline.features import DatasetContext, analyse_question, build_context
from datacopilot.pipeline.llm import LLMProvider, UsageMeter, describe, get_provider
from datacopilot.pipeline.profiler import get_schema, get_sqlite_schema
from datacopilot.pipeline.refusal import refusal_message, refusal_reasons, suggest_dataset
from datacopilot.pipeline.runner import SQLAttemptError, answer
from datacopilot.pipeline.sql_generator import generate_sql
from datacopilot.pipeline.value_lookup import ValueIndex, build_index
from datacopilot.questions import CSV_GLOB, DATASETS, DIALECT, PROCESSED_DIR, connect

MAX_RESULT_ROWS = MAX_ROWS  # rows returned to the client (and in the CSV); "truncated" means the query had more
MAX_QUESTION_CHARS = 500


class UnknownDatasetError(KeyError):
    """The dataset name is not one this server knows."""


class QuestionError(ValueError):
    """The question is empty or too long."""


class DatasetUnavailableError(RuntimeError):
    """The dataset is known but its files are not on this server."""


@dataclass
class Dataset:
    """An open dataset: connection, schema and gate context, plus a lock for the connection."""

    name: str
    dialect: str
    conn: object
    schema: dict
    context: DatasetContext
    index: ValueIndex = field(default_factory=ValueIndex, repr=False)
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)


class DatasetStore:
    """Opens the project datasets from `processed_dir` on first use and keeps them open."""

    def __init__(self, processed_dir: Path | None = None) -> None:
        self.processed_dir = Path(processed_dir or os.getenv("DATA_DIR") or PROCESSED_DIR)
        self._open: dict[str, Dataset] = {}
        self._lock = threading.Lock()

    def available(self, name: str) -> bool:
        """True if the dataset's processed files are present."""
        if name == "olist":
            return (self.processed_dir / "olist.sqlite").is_file()
        return any(self.processed_dir.glob(CSV_GLOB[name]))

    def open_all(self) -> list[str]:
        """Open every available dataset now (API start-up), so no question waits for a cold open."""
        opened = []
        for name in DATASETS:
            if self.available(name):
                self.get(name)
                opened.append(name)
        return opened

    def list(self) -> list[dict]:
        return [{"name": n, "dialect": DIALECT[n], "available": self.available(n)} for n in DATASETS]

    def get(self, name: str) -> Dataset:
        if name not in DATASETS:
            raise UnknownDatasetError(name)
        with self._lock:
            if name not in self._open:
                if not self.available(name):
                    raise DatasetUnavailableError(f"Dataset {name!r} has no data files in {self.processed_dir}")
                conn = connect(name, self.processed_dir, check_same_thread=False)
                schema = get_sqlite_schema(conn) if DIALECT[name] == "sqlite" else get_schema(conn)
                self._open[name] = Dataset(name, DIALECT[name], conn, schema, build_context(conn, schema),
                                           build_index(conn, name, schema))
            return self._open[name]


def _rows(df: pd.DataFrame, limit: int) -> list[list]:
    """JSON-safe rows (NaN -> null, numpy and dates -> plain values)."""
    return json.loads(df.head(limit).to_json(orient="values", date_format="iso"))


def mark_used_hints(hints: list[dict], sql: str | None) -> list[dict]:
    """Set hint["used"]: does the SQL contain the value as an exact string literal ('V Kohli')?

    A LIKE pattern such as '%Kohli%' is not an exact use, so no value is marked used then.
    """
    for h in hints:
        literal = "'" + str(h["value"]).replace("'", "''") + "'"
        h["used"] = bool(sql) and literal in sql
    return hints


def refusal_info(store: DatasetStore, dataset: str, question: str, p: float, bundle: dict) -> dict:
    """Reasons for a refusal and, if another available dataset fits much better, a suggestion."""
    ds = store.get(dataset)
    analysis = analyse_question(question, ds.schema, ds.context, bundle_options(bundle))
    reasons = refusal_reasons(analysis, dataset, question)
    scores = {dataset: p}
    for name in DATASETS:
        if name != dataset and store.available(name):
            other = store.get(name)
            scores[name] = predict_answerable(question, other.schema, other.context, bundle)[1]
    suggestion = suggest_dataset(scores, dataset, reasons=reasons)
    if suggestion is None:   # "Did you mean" names only help when the question belongs to this dataset
        reasons = refusal_reasons(analysis, dataset, question, ds.index.lookup(question))
    return {"message": refusal_message(dataset, reasons, suggestion),
            "reasons": [r.as_dict() for r in reasons],
            "suggestion": {"dataset": suggestion[0], "p_answerable": round(suggestion[1], 4)} if suggestion else None}


def ask(
    store: DatasetStore,
    dataset: str,
    question: str,
    bundle: dict | None = None,
    provider: LLMProvider | None = None,
    clock: Callable[[], float] = time.perf_counter,
) -> dict:
    """Answer `question` about `dataset`; returns a JSON-ready dict with status answered/refused/failed.

    LLM errors (llm.LLMError, requests exceptions) propagate so the API can map them to HTTP errors.
    """
    question = question.strip()
    if not question or len(question) > MAX_QUESTION_CHARS:
        raise QuestionError(f"question must be 1 to {MAX_QUESTION_CHARS} characters")
    t0 = clock()
    ds = store.get(dataset)
    bundle = bundle or load_model(Path(os.getenv("MODEL_PATH") or MODEL_PATH))
    meter = UsageMeter(provider or get_provider())   # adds up tokens over the call and its retry
    provider = meter
    t_open = clock()
    answerable, p = predict_answerable(question, ds.schema, ds.context, bundle)
    refusal = None if answerable else refusal_info(store, dataset, question, p, bundle)
    t_gate = clock()
    result = {"request_id": uuid.uuid4().hex[:12], "dataset": dataset, "question": question,
              "gate": {"answerable": answerable, "p_answerable": round(p, 4),
                       "threshold": bundle.get("threshold", THRESHOLD)},
              "llm": describe(provider), "sql": None, "columns": [], "rows": [], "row_count": 0,
              "truncated": False, "error": None, "hints": [], "chart": None, "summary": None,
              "refusal": None}
    llm_ms = [0.0]

    def timed_generate(*args, **kwargs) -> str:
        start = clock()
        try:
            return generate_sql(*args, provider=provider, **kwargs)
        finally:
            llm_ms[0] += 1000 * (clock() - start)

    if not answerable:
        result.update(status="refused", message=refusal.pop("message"), refusal=refusal)
    else:
        evidence, matches = question_evidence(dataset, question, ds.index)
        result["hints"] = [{"words": list(m.words), "value": m.value, "rows": m.rows} for m in matches]
        try:
            with ds.lock:
                # one extra row tells whether the result was cut at MAX_RESULT_ROWS
                sql, df = answer(ds.conn, question, ds.schema, timed_generate, evidence=evidence,
                                 dialect=ds.dialect, limit=MAX_RESULT_ROWS + 1)
            truncated = len(df) > MAX_RESULT_ROWS
            df = df.head(MAX_RESULT_ROWS)
            result.update(status="answered", sql=sql, columns=[str(c) for c in df.columns],
                          **explain(df, sql, ds.dialect, truncated),
                          rows=_rows(df, MAX_RESULT_ROWS), row_count=len(df), truncated=truncated)
        except SQLAttemptError as err:
            result.update(status="failed", sql=err.sql or None, error=str(err))
        mark_used_hints(result["hints"], result["sql"])
    t_end = clock()
    result["llm_tokens"] = meter.usage.as_dict() if meter.usage.calls else None
    result["timings_ms"] = {"open": round(1000 * (t_open - t0), 1), "gate": round(1000 * (t_gate - t_open), 1),
                            "llm": round(llm_ms[0], 1),
                            "sql": round(max(1000 * (t_end - t_gate) - llm_ms[0], 0.0), 1),
                            "total": round(1000 * (t_end - t0), 1)}
    return result
