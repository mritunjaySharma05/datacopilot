"""Tests for the shared per-column number rule (datacopilot.numfmt)."""
import decimal

import numpy as np
import pandas as pd

from datacopilot.numfmt import LARGE, column_decimals, column_formatter, fmt_number


def test_whole_numbers_and_float_noise_get_no_decimals():
    assert column_decimals([1, 2, 3]) == 0
    assert column_decimals([2.0, 5.0]) == 0
    assert column_decimals([3.0000000001, 4.0]) == 0      # rounds to a whole number at 2 decimals


def test_any_fractional_value_gives_two_decimals_for_the_whole_column():
    assert column_decimals([2.0, 2.5, 3.0]) == 2
    f = column_formatter([2.0, 2.5, 3.0])
    assert [f(v) for v in (2.0, 2.5, 3.0)] == ["2.00", "2.50", "3.00"]


def test_large_columns_are_rounded_to_whole_numbers():
    values = pd.Series([67305067.69999999, 93043112.0, 42048966.1])   # wheat production, 2005-2014
    assert column_decimals(values) == 0
    f = column_formatter(values)
    assert [f(v) for v in values] == ["67,305,068", "93,043,112", "42,048,966"]
    assert column_decimals([LARGE - 0.5, 1.25]) == 2 and column_decimals([LARGE, 1.25]) == 0


def test_ignores_text_null_nan_and_booleans():
    assert column_decimals(["a", None, float("nan"), True, 1.5]) == 2
    assert column_decimals(["a", None]) == 0
    assert fmt_number("Kerala", 2) == "Kerala" and fmt_number(None, 0) == "None"


def test_numpy_and_decimal_values():
    assert column_decimals(np.array([1.25, 3.0])) == 2
    assert fmt_number(np.int64(1426268), 0) == "1,426,268"
    assert fmt_number(decimal.Decimal("1234.567"), 2) == "1,234.57"
    assert fmt_number(2 ** 60, 0) == f"{2 ** 60:,}"        # big ints keep every digit
    assert fmt_number(-0.4, 0) == "0"


def test_round_value_and_raw_columns():
    from datacopilot.numfmt import is_number, is_raw_column, round_value
    assert round_value(67305067.7, 0) == 67305068 and isinstance(round_value(67305067.7, 0), int)
    assert round_value(2.456, 2) == 2.46 and round_value(12345678901234567, 0) == 12345678901234567
    assert round_value("Kerala", 0) == "Kerala" and round_value(None, 2) is None and round_value(True, 0) is True
    assert is_raw_column("crop_year") and is_raw_column("seller_id") and is_raw_column("season")
    assert not is_raw_column("total_production")
    assert is_number(2.5) and not is_number("2.5") and not is_number(float("nan")) and not is_number(True)
