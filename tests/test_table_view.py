"""Tests for the result table display (thousands separators like the summary; years and ids as stored)."""
from datacopilot.ui.table_view import display_table, number_columns
import pandas as pd


def test_number_columns_skip_years_seasons_dates_ids_and_text():
    df = pd.DataFrame({"state": ["A"], "total": [1.0], "crop_year": [2010], "season": [2016], "match_id": [1426268],
                       "id": [7], "flag": [True], "runs": [9346]})
    assert number_columns(df) == ["total", "runs"]


def test_display_formats_numbers_like_the_summary():
    html = display_table(["state_name", "total_production", "crop_year", "match_id", "avg"],
                         [["West Bengal", 258092849.0, 2016, 1426268, 1234.5678],
                          ["Kerala", None, 2015, 1426269, 2.0]]).to_html()
    assert "258,092,849" in html and "1,234.57" in html and ">2<" in html
    assert "2016" in html and "2,016" not in html and "1426268" in html and "1,426,268" not in html
    assert "nan" not in html.lower()


def test_display_keeps_values_numeric_for_sorting():
    styler = display_table(["n"], [[3], [1000]])
    assert styler.data["n"].tolist() == [3, 1000]
