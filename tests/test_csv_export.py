"""Tests for the UI's CSV export (datacopilot.ui.csv_export)."""
import csv
import io
from datetime import datetime

import pytest

from datacopilot.ui.csv_export import file_name, safe_cell, to_csv_bytes


def read(data: bytes) -> list[list[str]]:
    assert data.startswith(b"\xef\xbb\xbf")  # UTF-8 BOM for Excel
    return list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))


def test_header_rows_order_and_nulls():
    rows = read(to_csv_bytes(["driver", "wins", "share"], [["Sergio Pérez", 6, None], ["Max Verstappen", 73, 0.5]]))
    assert rows == [["driver", "wins", "share"], ["Sergio Pérez", "6", ""], ["Max Verstappen", "73", "0.5"]]


def test_hinglish_commas_quotes_and_newlines_round_trip():
    value = 'Kis state mein "sabse" zyada, orders\nhain?'
    assert read(to_csv_bytes(["q"], [[value]]))[1] == [value]


@pytest.mark.parametrize("value, expected", [
    ("=HYPERLINK(\"http://x\")", "'=HYPERLINK(\"http://x\")"), ("+1+2", "'+1+2"), ("-2+3", "'-2+3"),
    ("@SUM(A1)", "'@SUM(A1)"), ("\tx", "'\tx"), ("Kerala", "Kerala"), (-5, -5), (3.5, 3.5),
    (None, ""), (float("nan"), ""),
])
def test_safe_cell_blocks_formulas_but_keeps_numbers(value, expected):
    assert safe_cell(value) == expected


def test_formula_text_is_quoted_in_the_file():
    rows = read(to_csv_bytes(["name"], [["=cmd|' /C calc'!A0"], [-12]]))
    assert rows[1] == ["'=cmd|' /C calc'!A0"] and rows[2] == ["-12"]


def test_file_name():
    assert file_name("crop", datetime(2026, 12, 6, 15, 30)) == "datacopilot_crop_20261206_1530.csv"
    assert file_name("../x y", datetime(2026, 1, 2, 3, 4)) == "datacopilot____x_y_20260102_0304.csv"
