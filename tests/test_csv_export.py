"""Tests for the UI's CSV export (datacopilot.ui.csv_export)."""
import csv
import io
from datetime import datetime

import pytest

from datacopilot.ui import csv_export as export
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


# --- rounded CSV (Module 8, I-13) ---

def test_rounded_rows_round_like_the_screen():
    cols = ["state_name", "total_production", "avg_yield", "crop_year", "seller_id", "n"]
    rows = [["Punjab", 67305067.7, 2.456, 2010, 1234567.5, 3],
            ["Kerala", 93043112.0, 1.0, 2011, None, 4],
            ["Bihar", None, float("nan"), 2012, 7.25, 5]]
    out = export.rounded_rows(cols, rows)
    assert [r[1] for r in out] == [67305068, 93043112, None]          # large column: whole numbers
    assert out[0][2] == 2.46 and out[1][2] == 1.0                    # small fractional column: 2 decimals
    assert [r[3] for r in out] == [2010, 2011, 2012]                 # year: as stored
    assert [r[4] for r in out] == [1234567.5, None, 7.25]            # id column: as stored
    assert [r[5] for r in out] == [3, 4, 5] and isinstance(out[0][5], int)
    assert rows[0][1] == 67305067.7                                  # input not modified


def test_rounded_csv_file_and_exact_file():
    cols, rows = ["state", "total"], [["=SUM(A1)", 67305067.7], ["Kerala", 93043112.0]]
    rounded = export.to_csv_bytes(cols, rows, rounded=True).decode("utf-8-sig").splitlines()
    assert rounded == ["state,total", "'=SUM(A1),67305068", "Kerala,93043112"]  # no separators; formula guard kept
    exact = export.to_csv_bytes(cols, rows).decode("utf-8-sig").splitlines()
    assert exact == ["state,total", "'=SUM(A1),67305067.7", "Kerala,93043112.0"]


def test_mixed_text_number_column_left_alone():
    assert export.rounded_rows(["v"], [[1.234], ["n/a"]]) == [[1.234], ["n/a"]]


def test_exact_file_name():
    from datetime import datetime
    assert export.file_name("crop", datetime(2026, 12, 6, 15, 30), exact=True) == "datacopilot_crop_20261206_1530_exact.csv"
