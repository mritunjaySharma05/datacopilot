"""One number-format rule per column, shared by the explainer (summaries) and the UI (tile and table).

Rule: a column is shown with 2 decimals only if some value has a fractional part that matters
(not a whole number after rounding to 2 decimals) and the column's largest absolute value is below
LARGE. Otherwise every value is a whole number. So yields and averages keep "2.50", while totals such
as crop production ("67,305,067.70" next to "93,043,112") are all whole numbers. Thousands separators
always. No pandas, because the UI image ships only the UI package and this file.
"""
import decimal
import math
import re
from collections.abc import Iterable

LARGE = 100_000
# Columns shown as stored, never rounded or given separators: years, seasons, dates, months and ids.
RAW_NAMES = re.compile(r"(year|season|date|month|(^|_)id$|^id$|_no$|^no$)", re.IGNORECASE)


def is_raw_column(name: object) -> bool:
    """True for a column whose numbers are labels (year, season, date, id), not quantities."""
    return bool(RAW_NAMES.search(str(name)))


def _number(value) -> float | None:
    """The value as a finite float, or None for text, booleans, NULL, NaN and infinity."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float, decimal.Decimal)) or type(value).__module__ == "numpy":
        try:
            f = float(value)
        except (TypeError, ValueError):
            return None
        return f if math.isfinite(f) else None
    return None


def is_number(value) -> bool:
    """True for a finite number (not text, a boolean, NULL, NaN or infinity)."""
    return _number(value) is not None


def column_decimals(values: Iterable) -> int:
    """0 or 2: the decimals to show for every value of one column (see the module docstring)."""
    nums = [f for f in (_number(v) for v in values) if f is not None]
    if not nums or max(abs(f) for f in nums) >= LARGE:
        return 0
    return 2 if any(round(f, 2) != round(f) for f in nums) else 0


def fmt_number(value, decimals: int) -> str:
    """A value with thousands separators and `decimals` decimals; non-numbers as text."""
    f = _number(value)
    if f is None:
        return str(value)
    if decimals == 0:
        exact_int = isinstance(value, int) or getattr(getattr(value, "dtype", None), "kind", "") in ("i", "u")
        return f"{int(value):,}" if exact_int else f"{round(f):,}"   # ints keep every digit
    return f"{f:,.{decimals}f}"


def round_value(value, decimals: int):
    """The number rounded to `decimals` (0 or 2), still a number; non-numbers unchanged.

    Integers keep every digit; a whole-number result is an int, so a CSV shows 67305068, not 67305068.0.
    """
    f = _number(value)
    if f is None:
        return value
    if decimals == 0:
        exact_int = isinstance(value, int) or getattr(getattr(value, "dtype", None), "kind", "") in ("i", "u")
        return int(value) if exact_int else int(round(f))
    return round(f, decimals)


def column_formatter(values: Iterable):
    """A function that formats every value of this column by the column's rule."""
    decimals = column_decimals(values)
    return lambda v: fmt_number(v, decimals)
