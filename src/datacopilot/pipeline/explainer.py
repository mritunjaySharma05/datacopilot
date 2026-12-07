"""Explainer (pipeline step 6): pick a chart from the shape of the result and write a short summary.

Every number in the summary is computed here from the result table; the LLM never writes it
(CLAUDE.md rule). The chart is a small spec the UI draws with Plotly:

    {"type": "metric" | "bar" | "line" | "scatter" | "table" | "none", "x": col | None, "y": col | None,
     "orientation": "v" | "h" | None}

Shape rules (first match wins):
  no rows                               -> none
  1 row x 1 column                      -> metric (big number or single value)
  1 row, several columns                -> table (summary lists the values)
  time column + 1 numeric, >= 2 rows    -> line (time = year / season / date)
  1 text column + 1 numeric, 2-30 rows  -> bar (horizontal when labels are long)
  2 numeric columns, >= 3 rows          -> scatter
  anything else                         -> table

A "share of the total" is only stated for SUM / COUNT(*) columns (from the SQL), never for COUNT(DISTINCT)
(an item can be counted in several groups), averages,
maxima or minima, only when every value is non-negative, and only when the query has no LIMIT
(so the rows are the whole set, not a top-N).

Numbers in a summary follow one rule per column (datacopilot.numfmt): 2 decimals for every value when
some value has a fractional part that matters, whole numbers otherwise and for large columns (>= 100,000).
"""
import decimal
import math
import re

import pandas as pd
import sqlglot
from sqlglot import exp

from datacopilot.numfmt import column_formatter

MAX_BAR_ROWS = 30
LONG_LABEL = 12
_TIME_NAME = re.compile(r"(year|season|date|month|day|time)", re.IGNORECASE)


# ---------------------------------------------------------------- formatting

def fmt(value) -> str:
    """Readable number: thousands separators, at most 2 decimals; other values as text."""
    if isinstance(value, bool) or value is None:
        return str(value)
    if isinstance(value, (int,)) or (isinstance(value, float) and value.is_integer() and abs(value) < 1e15):
        return f"{int(value):,}"
    if isinstance(value, float):
        return f"{value:,.2f}"
    try:
        f = float(value)
    except (TypeError, ValueError):
        return str(value)
    return fmt(f)


def fmt_key(value) -> str:
    """A category or time value as text: dates without a midnight time part, whole floats as ints."""
    if isinstance(value, pd.Timestamp):
        return value.date().isoformat() if value == value.normalize() else value.isoformat(sep=" ")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def label(column: str) -> str:
    """Column name for people: 'total_production' -> 'total production'."""
    return str(column).replace("_", " ").strip()


# ---------------------------------------------------------------- column types

def _coerce_numeric(df: pd.DataFrame) -> pd.DataFrame:
    """Object columns holding only numbers (e.g. DuckDB DECIMAL -> decimal.Decimal) become floats."""
    out = df.copy()
    for c in out.columns:
        values = out[c].dropna()
        if out[c].dtype == object and len(values) and all(
                isinstance(v, (int, float, decimal.Decimal)) and not isinstance(v, bool) for v in values):
            out[c] = pd.to_numeric(out[c], errors="coerce").astype(float)
    return out


def _is_numeric(s: pd.Series) -> bool:
    return pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)


def _is_time(s: pd.Series, name: str) -> bool:
    if pd.api.types.is_datetime64_any_dtype(s):
        return True
    values = s.dropna()
    if values.empty:
        return False
    if _is_numeric(s):
        return bool(_TIME_NAME.search(str(name))) and bool(((values >= 1900) & (values <= 2100)
                                                            & (values == values.round())).all())
    if pd.api.types.is_object_dtype(s) or pd.api.types.is_string_dtype(s):
        text = values.astype(str)
        if not text.str.match(r"^\d{4}(-\d{2}){0,2}([ T].*)?$").all():
            return False
        return bool(pd.to_datetime(text, errors="coerce", format="mixed").notna().all())
    return False


def _is_text(s: pd.Series) -> bool:
    return not _is_numeric(s) and not pd.api.types.is_datetime64_any_dtype(s)


# ---------------------------------------------------------------- aggregate type from the SQL

_AGGS = ((exp.Sum, "sum"), (exp.Count, "count"), (exp.Avg, "avg"), (exp.Max, "max"), (exp.Min, "min"))


def _agg_of(expression: exp.Expression) -> str | None:
    for node in expression.walk():
        for cls, name in _AGGS:
            if isinstance(node, cls):
                if name == "count" and isinstance(node.this, exp.Distinct):
                    return "count_distinct"  # not additive across groups: an item can be in several
                return name
    return None


def has_limit(sql: str | None, dialect: str = "duckdb") -> bool:
    """True if the outer query has a LIMIT (the rows are a top-N, not the whole set)."""
    if not sql:
        return False
    try:
        tree = sqlglot.parse_one(sql, read=dialect)
    except sqlglot.errors.ParseError:
        return True  # unknown: be conservative, no share of a total
    return tree.args.get("limit") is not None


def aggregate_kind(sql: str | None, column: str, dialect: str = "duckdb") -> str | None:
    """'sum' / 'count' / 'count_distinct' / 'avg' / 'max' / 'min' for an output column (one CTE level); None if unknown."""
    if not sql:
        return None
    try:
        tree = sqlglot.parse_one(sql, read=dialect)
    except sqlglot.errors.ParseError:
        return None
    select = tree if isinstance(tree, exp.Select) else tree.find(exp.Select)
    if select is None:
        return None
    ctes = {c.alias_or_name: c.this for c in tree.find_all(exp.CTE)}
    for projection in select.expressions:
        if projection.alias_or_name != column:
            continue
        kind = _agg_of(projection)
        if kind:
            return kind
        inner = projection.unalias()
        if isinstance(inner, exp.Column):  # e.g. SELECT total FROM cte -> look inside the CTE
            for cte_select in ctes.values():
                for p in getattr(cte_select, "expressions", []):
                    if p.alias_or_name == inner.name:
                        return _agg_of(p)
    return None


# ---------------------------------------------------------------- summaries

def _extremes(df: pd.DataFrame, key: str, value: str) -> tuple[list, list]:
    top = [fmt_key(k) for k in df[df[value] == df[value].max()][key].tolist()]
    bottom = [fmt_key(k) for k in df[df[value] == df[value].min()][key].tolist()]
    return top, bottom


def _names(items: list) -> str:
    items = [str(i) for i in items]
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _bar_summary(df: pd.DataFrame, key: str, value: str, kind: str | None, complete: bool = True) -> str:
    data = df[[key, value]].dropna()
    top, bottom = _extremes(data, key, value)
    hi, lo = data[value].max(), data[value].min()
    num = column_formatter(data[value])
    verb = "share the highest" if len(top) > 1 else "has the highest"
    text = f"{_names(top)} {verb} {label(value)} ({num(hi)})"
    if len(data) > 1 and lo != hi:
        text += f"; {_names(bottom)} {'share' if len(bottom) > 1 else 'has'} the lowest ({num(lo)})"
    text += f", across {len(data)} rows."
    total = data[value].sum()
    if complete and kind in ("sum", "count") and (data[value] >= 0).all() and total > 0 and len(top) == 1:
        text += f" {top[0]} is {100 * hi / total:.1f}% of the total ({num(total)})."
    return text


def _line_summary(df: pd.DataFrame, x: str, y: str) -> str:
    data = df[[x, y]].dropna().copy()
    data["_order"] = pd.to_datetime(data[x], errors="coerce", format="mixed") if not _is_numeric(data[x]) else data[x]
    data = data.sort_values("_order")
    x0, x1 = data[x].iloc[0], data[x].iloc[-1]   # read columns separately so ints stay ints
    y0, y1 = data[y].iloc[0], data[y].iloc[-1]
    num = column_formatter(data[y])
    text = f"{label(y)} went from {num(y0)} in {fmt_key(x0)} to {num(y1)} in {fmt_key(x1)}"
    if y0 != 0:
        text += f" ({100 * (y1 - y0) / abs(y0):+.1f}%)"
    top, bottom = _extremes(data, x, y)
    text += f"; highest {num(data[y].max())} in {_names(top)}, lowest {num(data[y].min())} in {_names(bottom)}."
    return text[0].upper() + text[1:]


def _scatter_summary(df: pd.DataFrame, x: str, y: str) -> str:
    data = df[[x, y]].dropna()
    nx, ny = column_formatter(data[x]), column_formatter(data[y])
    return (f"{len(data)} points; {label(x)} from {nx(data[x].min())} to {nx(data[x].max())}, "
            f"{label(y)} from {ny(data[y].min())} to {ny(data[y].max())}.")


def explain(df: pd.DataFrame, sql: str | None = None, dialect: str = "duckdb", truncated: bool = False) -> dict:
    """Chart spec and a computed one-paragraph summary for a query result.

    `truncated` = the query returned more rows than `df` holds; the summary then starts by saying so,
    because every number after it describes only the rows shown.
    """
    out = _explain(df, sql, dialect)
    if truncated and len(df):
        out["summary"] = f"First {len(df):,} rows shown; the query returned more. " + out["summary"]
    return out


def _explain(df: pd.DataFrame, sql: str | None, dialect: str) -> dict:
    chart = {"type": "table", "x": None, "y": None, "orientation": None}
    df = _coerce_numeric(df)
    df.columns = [str(c) for c in df.columns]
    n_rows, cols = len(df), list(df.columns)
    if n_rows == 0:
        return {"chart": {**chart, "type": "none"}, "summary": "No rows matched the question."}
    if n_rows == 1 and len(cols) == 1:
        v = df.iloc[0, 0]
        shown = "no value (NULL)" if v is None or (isinstance(v, float) and math.isnan(v)) else column_formatter([v])(v)
        return {"chart": {**chart, "type": "metric", "y": cols[0]}, "summary": f"{label(cols[0])}: {shown}."}
    if n_rows == 1:
        parts = [f"{label(c)} {column_formatter(df[c])(df.iloc[0][c])}" for c in cols[:4]]
        return {"chart": chart, "summary": "Result: " + "; ".join(parts) + "."}

    numeric = [c for c in cols if _is_numeric(df[c]) and df[c].notna().any()]
    times = [c for c in cols if _is_time(df[c], c)]
    texts = [c for c in cols if _is_text(df[c]) and c not in times]
    if len(cols) == 2 and times and len([c for c in numeric if c not in times]) == 1:
        x, y = times[0], next(c for c in numeric if c not in times)
        return {"chart": {**chart, "type": "line", "x": x, "y": y}, "summary": _line_summary(df, x, y)}
    if len(cols) == 2 and len(texts) == 1 and len(numeric) == 1 and n_rows <= MAX_BAR_ROWS:
        key, value = texts[0], numeric[0]
        longest = df[key].astype(str).str.len().max()
        chart = {"type": "bar", "x": key, "y": value, "orientation": "h" if longest > LONG_LABEL else "v"}
        summary = _bar_summary(df, key, value, aggregate_kind(sql, value, dialect), not has_limit(sql, dialect))
        return {"chart": chart, "summary": summary}
    if len(cols) == 2 and len(numeric) == 2 and n_rows >= 3:
        return {"chart": {**chart, "type": "scatter", "x": numeric[0], "y": numeric[1]},
                "summary": _scatter_summary(df, numeric[0], numeric[1])}
    return {"chart": chart, "summary": f"{n_rows} rows, {len(cols)} columns."}
