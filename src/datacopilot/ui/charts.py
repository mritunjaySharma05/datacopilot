"""Turn the API's chart spec into a Plotly figure (the UI never decides the chart type itself).

The API (pipeline/explainer.py) chooses the chart from the result shape and computes the summary;
this module only draws it. One validated series colour, thin recessive grid, hover tooltips.
"""
import pandas as pd
import plotly.graph_objects as go

from datacopilot.numfmt import column_formatter

# One series, one colour: a deeper shade of the theme orange (#F4A259) so bars keep >= 3:1 contrast on the
# dark theme's background (4.9:1) and card (4.1:1), and on white (3.3:1) if a viewer switches to light mode.
SERIES = "#D9741F"
GRID = "rgba(128, 128, 128, 0.18)"
HEIGHT = 380


def label(column: str | None) -> str:
    return str(column or "").replace("_", " ").strip()


def fmt(value) -> str:
    """Display value for a metric tile, by the same rule as the summary (datacopilot.numfmt)."""
    if value is None:
        return "-"
    return column_formatter([value])(value)


def frame(columns: list[str], rows: list[list]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=columns)


def make_figure(chart: dict | None, columns: list[str], rows: list[list]) -> go.Figure | None:
    """Plotly figure for a bar / line / scatter spec; None for metric, table, none or bad specs."""
    if not chart or chart.get("type") not in ("bar", "line", "scatter"):
        return None
    data = frame(columns, rows)
    x, y = chart.get("x"), chart.get("y")
    if x not in data or y not in data:
        return None
    data = data[[x, y]].dropna()
    kind = chart["type"]
    if kind == "bar":
        horizontal = chart.get("orientation") == "h"
        data = data.sort_values(y, ascending=horizontal)  # largest first (on top when horizontal)
        trace = go.Bar(x=data[y] if horizontal else data[x], y=data[x] if horizontal else data[y],
                       orientation="h" if horizontal else "v", marker_color=SERIES,
                       hovertemplate=(f"{label(x)}: %{{y}}<br>{label(y)}: %{{x:,}}<extra></extra>" if horizontal
                                      else f"{label(x)}: %{{x}}<br>{label(y)}: %{{y:,}}<extra></extra>"))
        xt, yt = (label(y), label(x)) if horizontal else (label(x), label(y))
    elif kind == "line":
        order = pd.to_datetime(data[x].astype(str), errors="coerce", format="mixed")
        data = data.assign(_o=order if order.notna().all() else data[x]).sort_values("_o")
        trace = go.Scatter(x=data[x].astype(str) if not pd.api.types.is_numeric_dtype(data[x]) else data[x],
                           y=data[y], mode="lines+markers", line={"color": SERIES, "width": 2},
                           marker={"size": 8, "color": SERIES},
                           hovertemplate=f"{label(x)}: %{{x}}<br>{label(y)}: %{{y:,}}<extra></extra>")
        xt, yt = label(x), label(y)
    else:
        trace = go.Scatter(x=data[x], y=data[y], mode="markers", marker={"size": 8, "color": SERIES},
                           hovertemplate=f"{label(x)}: %{{x:,}}<br>{label(y)}: %{{y:,}}<extra></extra>")
        xt, yt = label(x), label(y)
    fig = go.Figure(trace)
    fig.update_layout(height=HEIGHT, margin={"l": 8, "r": 8, "t": 8, "b": 8}, showlegend=False,
                      xaxis_title=xt, yaxis_title=yt, bargap=0.25)
    fig.update_xaxes(showgrid=kind != "bar" or chart.get("orientation") == "h", gridcolor=GRID, zeroline=False)
    fig.update_yaxes(showgrid=kind != "bar" or chart.get("orientation") != "h", gridcolor=GRID, zeroline=False)
    if kind == "line" and pd.api.types.is_numeric_dtype(data[x]):
        fig.update_xaxes(tickformat="d")  # years without thousands separators
    return fig


def hints_text(hints: list[dict]) -> str:
    """'kohli → V Kohli (used); also in data: T Kohli' per question word, from the API's hints."""
    groups: dict[str, list[dict]] = {}
    for h in hints:
        groups.setdefault(" ".join(h["words"]), []).append(h)
    parts = []
    for word, hs in groups.items():
        used = [h["value"] for h in hs if h.get("used")]
        other = [h["value"] for h in hs if not h.get("used")]
        if used:
            text = f"{word} → {', '.join(used)} (used)"
            if other:
                text += f"; also in data: {', '.join(other)}"
        else:
            text = f"{word} → in data: {', '.join(other)} (none used exactly in the SQL)"
        parts.append(text)
    return " | ".join(parts)
