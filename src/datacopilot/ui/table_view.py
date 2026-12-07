"""Result table for display: numbers with thousands separators, like the summary (258,092,849).

Uses a pandas Styler, so only the displayed text changes; the values stay numeric (sorting works).
One decimals rule per column, as in the summary (datacopilot.numfmt).
Columns that hold years, seasons, dates or ids are shown as stored ("2016", not "2,016").
"""
import re

import pandas as pd
from pandas.io.formats.style import Styler

from datacopilot.numfmt import column_formatter

_RAW_NAMES = re.compile(r"(year|season|date|month|(^|_)id$|^id$|_no$|^no$)", re.IGNORECASE)


def number_columns(df: pd.DataFrame) -> list[str]:
    """Numeric columns to format with separators (not booleans, years, dates or ids)."""
    return [c for c in df.columns
            if pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c])
            and not _RAW_NAMES.search(str(c))]


def display_table(columns: list[str], rows: list[list]) -> Styler:
    """Styler for st.dataframe with formatted number columns and empty cells for NULL."""
    df = pd.DataFrame(rows, columns=columns)
    return df.style.format({c: column_formatter(df[c]) for c in number_columns(df)}, na_rep="")
