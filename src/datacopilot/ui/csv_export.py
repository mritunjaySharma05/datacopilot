"""CSV export of a result table for the UI's download button.

- UTF-8 with a byte-order mark, so Excel shows Hinglish and accented names ("Sergio Pérez") correctly.
- NULL values are written as empty cells.
- CSV injection: a text cell starting with =, +, -, @, tab or carriage return could run as a formula in a
  spreadsheet program, so it is prefixed with a single quote (OWASP recommendation). Numbers are not
  changed (a negative number stays a number).
- Rounded (Module 8, I-13; the UI's default download): each number column is rounded as the screen shows it
  (numfmt: 0 or 2 decimals per column), without thousands separators so spreadsheets can still add the values.
  Year, season, date and id columns stay as stored. The exact file (rounded=False) is the second button.
"""
import csv
import io
from datetime import datetime

from datacopilot.numfmt import column_decimals, is_number, is_raw_column, round_value

FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value) -> object:
    """Cell value for the CSV: empty for NULL, quote-prefixed text when it could be read as a formula."""
    if value is None:
        return ""
    if isinstance(value, float) and value != value:  # NaN
        return ""
    if isinstance(value, str) and value.startswith(FORMULA_START):
        return "'" + value
    return value


def rounded_rows(columns: list[str], rows: list[list]) -> list[list]:
    """Rows with every number column rounded like the screen; text, NULL, years and ids unchanged."""
    out = [list(r) for r in rows]
    for i, name in enumerate(columns):
        values = [r[i] for r in rows if r[i] is not None and r[i] == r[i]]   # skip NULL and NaN
        if is_raw_column(name) or not values or not all(is_number(v) for v in values):
            continue
        decimals = column_decimals(values)
        for r in out:
            r[i] = round_value(r[i], decimals) if r[i] is not None else None
    return out


def to_csv_bytes(columns: list[str], rows: list[list], rounded: bool = False) -> bytes:
    """The result as CSV bytes (header row first); `rounded` rounds number columns as the screen shows them."""
    if rounded:
        rows = rounded_rows(columns, rows)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([safe_cell(c) for c in columns])
    writer.writerows([safe_cell(v) for v in row] for row in rows)
    return buffer.getvalue().encode("utf-8-sig")


def file_name(dataset: str, now: datetime | None = None, exact: bool = False) -> str:
    """e.g. datacopilot_crop_20261206_1530.csv (exact values: ..._exact.csv)"""
    stamp = (now or datetime.now()).strftime("%Y%m%d_%H%M")
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in dataset) or "result"
    return f"datacopilot_{safe}_{stamp}{'_exact' if exact else ''}.csv"
