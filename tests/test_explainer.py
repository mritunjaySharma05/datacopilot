"""Tests for the explainer: chart type from the result shape, summaries computed from the data."""
import decimal

import pandas as pd
import pytest

from datacopilot.pipeline import explainer as ex
from datacopilot.pipeline.explainer import aggregate_kind, explain, fmt, has_limit


def df(**cols):
    return pd.DataFrame(cols)


# ---------- formatting ----------

@pytest.mark.parametrize("value, expected", [(1234567, "1,234,567"), (2.0, "2"), (1234.5678, "1,234.57"),
                                             (decimal.Decimal("3.5"), "3.50"), ("abc", "abc"), (None, "None")])
def test_fmt(value, expected):
    assert fmt(value) == expected


def test_fmt_key_dates_and_whole_floats():
    assert ex.fmt_key(pd.Timestamp("2017-03-01")) == "2017-03-01"
    assert ex.fmt_key(2008.0) == "2008" and ex.fmt_key("Kharif") == "Kharif"


# ---------- shapes ----------

def test_empty_result():
    out = explain(df(a=[]))
    assert out["chart"]["type"] == "none" and out["summary"] == "No rows matched the question."


def test_single_number_is_a_metric():
    out = explain(df(distinct_states=[33]))
    assert out["chart"] == {"type": "metric", "x": None, "y": "distinct_states", "orientation": None}
    assert out["summary"] == "distinct states: 33."


def test_single_null_and_single_text_value():
    assert explain(df(total=[None]))["summary"] == "total: no value (NULL)."
    assert explain(df(champion=["Sunrisers Hyderabad"]))["summary"] == "champion: Sunrisers Hyderabad."


def test_one_row_several_columns_lists_values():
    out = explain(df(bowler=["RA Jadeja"], deliveries=[163]))
    assert out["chart"]["type"] == "table" and out["summary"] == "Result: bowler RA Jadeja; deliveries 163."


def test_category_and_number_is_a_bar_with_extremes_and_share():
    data = df(state=["West Bengal", "Punjab", "Kerala"], total=[300.0, 100.0, 100.0])
    sql = "SELECT state, SUM(production) AS total FROM crop GROUP BY state"
    out = explain(data, sql)
    assert out["chart"] == {"type": "bar", "x": "state", "y": "total", "orientation": "v"}
    total = 300 + 100 + 100
    assert out["summary"] == (f"West Bengal has the highest total (300); Punjab and Kerala share the lowest (100), "
                              f"across 3 rows. West Bengal is {100 * 300 / total:.1f}% of the total ({total}).")


def test_bar_orientation_horizontal_for_long_labels():
    out = explain(df(category=["bed_bath_table", "health_beauty"], revenue=[5.0, 4.0]))
    assert out["chart"]["orientation"] == "h"


@pytest.mark.parametrize("sql", [
    "SELECT state, AVG(production) AS total FROM crop GROUP BY state",              # average: no share
    "SELECT state, SUM(production) AS total FROM crop GROUP BY state LIMIT 3",       # top-N: no share
    "SELECT state, COUNT(DISTINCT id) AS total FROM crop GROUP BY state",            # overlapping counts
    None,                                                                            # unknown aggregate
])
def test_no_share_for_averages_top_n_or_unknown(sql):
    out = explain(df(state=["A", "B", "C"], total=[3.0, 2.0, 1.0]), sql)
    assert "% of the total" not in out["summary"]


def test_no_share_with_negative_values_or_tied_top():
    sql = "SELECT team, SUM(margin) AS total FROM m GROUP BY team"
    assert "% of" not in explain(df(team=["A", "B"], total=[5.0, -2.0]), sql)["summary"]
    tied = explain(df(team=["A", "B", "C"], total=[5.0, 5.0, 1.0]), sql)["summary"]
    assert tied.startswith("A and B share the highest total (5)") and "% of" not in tied


def test_too_many_categories_is_a_table():
    out = explain(df(k=[f"c{i}" for i in range(31)], v=list(range(31))))
    assert out["chart"]["type"] == "table" and out["summary"] == "31 rows, 2 columns."


def test_year_column_is_a_line_in_time_order():
    out = explain(df(season=[2010, 2008, 2009], matches=[60.0, 58.0, 57.0]))
    assert out["chart"] == {"type": "line", "x": "season", "y": "matches", "orientation": None}
    change = 100 * (60 - 58) / 58
    assert out["summary"] == (f"Matches went from 58 in 2008 to 60 in 2010 ({change:+.1f}%); "
                              "highest 60 in 2010, lowest 57 in 2009.")


def test_date_strings_are_time_and_numeric_non_year_is_not():
    out = explain(df(month=["2017-02", "2017-01", "2017-03"], orders=[5, 4, 9]))
    assert out["chart"]["type"] == "line" and "from 4 in 2017-01 to 9 in 2017-03" in out["summary"]
    # a numeric column whose name is not time-like is not treated as a year
    assert explain(df(runs=[2008, 2010, 2012], wickets=[1, 2, 3]))["chart"]["type"] == "scatter"


def test_two_numbers_is_a_scatter_with_ranges():
    out = explain(df(area=[1.0, 2.0, 4.0], production=[10, 30, 20]))
    assert out["chart"]["type"] == "scatter"
    assert out["summary"] == "3 points; area from 1 to 4, production from 10 to 30."


def test_decimal_columns_are_numbers():
    out = explain(df(state=["A", "B"], share=[decimal.Decimal("0.75"), decimal.Decimal("0.25")]))
    assert out["chart"]["type"] == "bar" and "0.75" in out["summary"]


def test_nulls_are_ignored_in_computations():
    out = explain(df(state=["A", "B", "C"], total=[3.0, None, 1.0]),
                  "SELECT state, SUM(x) AS total FROM t GROUP BY state")
    assert out["summary"].startswith("A has the highest total (3); C has the lowest (1), across 2 rows.")


# ---------- SQL helpers ----------

@pytest.mark.parametrize("sql, column, kind", [
    ("SELECT s, SUM(x) AS total FROM t GROUP BY s", "total", "sum"),
    ("SELECT s, COUNT(*) AS n FROM t GROUP BY s", "n", "count"),
    ("SELECT s, COUNT(DISTINCT order_id) AS n FROM t GROUP BY s", "n", "count_distinct"),
    ("SELECT s, ROUND(AVG(x), 2) AS a FROM t GROUP BY s", "a", "avg"),
    ("SELECT s, MAX(x) AS m FROM t GROUP BY s", "m", "max"),
    ("WITH c AS (SELECT s, SUM(x) AS total FROM t GROUP BY s) SELECT s, total FROM c", "total", "sum"),
    ("SELECT s, x FROM t", "x", None),
    ("not sql at all (", "x", None),
])
def test_aggregate_kind(sql, column, kind):
    assert aggregate_kind(sql, column) == kind


def test_has_limit():
    assert has_limit("SELECT a FROM t ORDER BY a LIMIT 5") and not has_limit("SELECT a FROM t")
    assert not has_limit(None)


def test_explainer_never_calls_an_llm(monkeypatch):
    import datacopilot.pipeline.llm as llm

    def forbidden(*a, **k):
        raise AssertionError("the explainer must not call the LLM")
    monkeypatch.setattr(llm, "get_provider", forbidden)
    explain(df(state=["A", "B"], total=[2.0, 1.0]), "SELECT state, SUM(x) AS total FROM t GROUP BY state")



def test_truncated_result_summary_says_so_first():
    out = explain(df(month=["2017-01", "2017-02", "2017-03"], orders=[4, 5, 9]), truncated=True)
    assert out["summary"].startswith("First 3 rows shown; the query returned more. Orders went from 4")
    assert not explain(df(month=["2017-01", "2017-02"], orders=[4, 5]))["summary"].startswith("First")
    assert explain(df(a=[]), truncated=True)["summary"] == "No rows matched the question."


def test_line_summary_uses_one_rule_for_large_fractional_column():
    df = pd.DataFrame({"crop_year": range(2005, 2015),
                       "total_production": [67305067.69999999, 77294678.3, 77599127.9, 80000000.0, 85000000.0,
                                            93043112.0, 90000000.0, 70000000.0, 60000000.0, 42048966.1]})
    s = explain(df)["summary"]
    assert "67,305,068 in 2005" in s and "42,048,966 in 2014" in s and "93,043,112 in 2010" in s
    assert ".70" not in s and ".10" not in s


def test_bar_summary_shows_two_decimals_for_every_value_when_one_is_fractional():
    df = pd.DataFrame({"state": ["A", "B", "C"], "avg_yield": [3.0, 2.5, 1.0]})
    s = explain(df, "SELECT state, AVG(y) AS avg_yield FROM t GROUP BY state")["summary"]
    assert "(3.00)" in s and "(1.00)" in s
