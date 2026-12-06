"""Tests for the UI chart builder (datacopilot.ui.charts): spec from the API -> Plotly figure."""
import pytest

from datacopilot.ui import charts

COLS = ["state", "total"]
ROWS = [["Kerala", 330.0], ["Punjab", 900.0], ["Goa", 10.0]]


def test_vertical_bar_sorted_largest_first_one_colour_no_legend():
    fig = charts.make_figure({"type": "bar", "x": "state", "y": "total", "orientation": "v"}, COLS, ROWS)
    bar = fig.data[0]
    assert bar.type == "bar" and list(bar.x) == ["Punjab", "Kerala", "Goa"] and list(bar.y) == [900, 330, 10]
    assert bar.marker.color == charts.SERIES and fig.layout.showlegend is False
    assert fig.layout.xaxis.title.text == "state" and fig.layout.yaxis.title.text == "total"


def test_horizontal_bar_puts_largest_on_top():
    fig = charts.make_figure({"type": "bar", "x": "state", "y": "total", "orientation": "h"}, COLS, ROWS)
    bar = fig.data[0]
    assert bar.orientation == "h" and list(bar.y) == ["Goa", "Kerala", "Punjab"]  # plotly draws bottom-up


def test_line_sorted_by_time_and_years_without_separators():
    fig = charts.make_figure({"type": "line", "x": "season", "y": "matches"}, ["season", "matches"],
                             [[2010, 60], [2008, 58], [2009, 57]])
    assert list(fig.data[0].x) == [2008, 2009, 2010] and fig.layout.xaxis.tickformat == "d"
    months = charts.make_figure({"type": "line", "x": "month", "y": "n"}, ["month", "n"],
                                [["2017-02", 5], ["2017-01", 4]])
    assert list(months.data[0].x) == ["2017-01", "2017-02"]


def test_scatter():
    fig = charts.make_figure({"type": "scatter", "x": "a", "y": "b"}, ["a", "b"], [[1, 2], [3, 4], [5, 1]])
    assert fig.data[0].mode == "markers" and list(fig.data[0].x) == [1, 3, 5]


@pytest.mark.parametrize("chart", [None, {"type": "table"}, {"type": "metric", "y": "n"}, {"type": "none"},
                                   {"type": "bar", "x": "missing", "y": "total"}])
def test_no_figure_for_other_types_or_bad_spec(chart):
    assert charts.make_figure(chart, COLS, ROWS) is None


@pytest.mark.parametrize("value, shown", [(33, "33"), (1234567.0, "1,234,567"), (2.345, "2.35"),
                                          ("Sunrisers Hyderabad", "Sunrisers Hyderabad"), (None, "-")])
def test_metric_value_format(value, shown):
    assert charts.fmt(value) == shown



def test_hints_text_marks_used_value_and_lists_others():
    hints = [{"words": ["kohli"], "value": "V Kohli", "used": True}, {"words": ["kohli"], "value": "T Kohli", "used": False},
             {"words": ["mumbai", "indians"], "value": "Mumbai Indians", "used": True}]
    assert charts.hints_text(hints) == "kohli → V Kohli (used); also in data: T Kohli | mumbai indians → Mumbai Indians (used)"
    none_used = [{"words": ["sharma"], "value": "RG Sharma", "used": False}, {"words": ["sharma"], "value": "I Sharma"}]
    assert charts.hints_text(none_used) == "sharma → in data: RG Sharma, I Sharma (none used exactly in the SQL)"
