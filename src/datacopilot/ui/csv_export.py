"""CSV export of a result table for the UI's download button.

- UTF-8 with a byte-order mark, so Excel shows Hinglish and accented names ("Sergio Pérez") correctly.
- NULL values are written as empty cells.
- CSV injection: a text cell starting with =, +, -, @, tab or carriage return could run as a formula in a
  spreadsheet program, so it is prefixed with a single quote (OWASP recommendation). Numbers are not
  changed (a negative number stays a number).
"""
import csv
import io
from datetime import datetime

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


def to_csv_bytes(columns: list[str], rows: list[list]) -> bytes:
    """The result as CSV bytes (header row first)."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([safe_cell(c) for c in columns])
    writer.writerows([safe_cell(v) for v in row] for row in rows)
    return buffer.getvalue().encode("utf-8-sig")


def file_name(dataset: str, now: datetime | None = None) -> str:
    """e.g. datacopilot_crop_20261206_1530.csv"""
    stamp = (now or datetime.now()).strftime("%Y%m%d_%H%M")
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in dataset) or "result"
    return f"datacopilot_{safe}_{stamp}.csv"
