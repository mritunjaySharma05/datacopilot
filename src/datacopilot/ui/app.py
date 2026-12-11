"""Streamlit UI: pick a dataset, ask a question, see the answer, its chart, table and SQL.

Run locally from the repo root (API on http://localhost:8000, or set API_URL), so .streamlit/config.toml
(the dark navy theme) is picked up:
    streamlit run src/datacopilot/ui/app.py

Module 8: header with logo, an About sidebar, a dataset picker with a one-line description (D), example
questions (A), a refusal card with "Switch to <dataset>" (C) and an answer card with Chart / Table / SQL
tabs and a collapsed Details section (B). The last result is kept in session state so buttons can rerun.
"""
import base64
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # allow `streamlit run` from a checkout

from datacopilot.ui import charts, client, csv_export, table_view  # noqa: E402

LOGO = Path(__file__).resolve().parent / "assets" / "logo.png"
TAGLINE = "Ask your data in English or Hinglish. Get answers you can check."
# Example questions per dataset: each passed the deployed gate (P 0.57-0.98, checked offline 2026-12-11)
# and its answer was checked against the data (README "Try these questions", demo checklist).
EXAMPLES = {
    "crop": ["Kerala mein kitne districts hain?",
             "Which 5 states had the highest total rice production?",
             "What was the total wheat production in each year from 2005 to 2014?"],
    "ipl": ["Who won IPL 2016?",
            "Virat Kohli ne kitne runs banaye?",
            "Which team won the IPL in 2008?"],
    "f1": ["How many Grand Prix races did each team win in 2023?",
           "Which team did sainz drive for in 2024?",
           "How many circuits were raced in 2024?"],
    "olist": ["Har payment type se kitne orders aaye?",
              "How many orders were placed in each month of 2017?",
              "Which product category has the most products?"],
}
# What each dataset holds and which years it covers (years from the data, 2026-12-11).
DESCRIPTIONS = {
    "olist": "Brazilian online shop, 2016-2018: orders, payments, products and categories, sellers, customers, reviews.",
    "ipl": "Indian Premier League cricket, 2008-2026: every match (teams, venue, winner) and every ball bowled.",
    "f1": "Formula 1, 2014-2026: races, results by session, laps, pit stops, driver and team standings.",
    "crop": "Indian crop production, 1997-2015: area and production by state, district, crop, season and year.",
}


# ---------- callbacks (run before the page is drawn again) ----------

def _set_question(text: str) -> None:
    st.session_state["question"] = text


def _switch_dataset(name: str) -> None:
    """Refusal card button: move to the suggested dataset and ask the same question again."""
    st.session_state["dataset"] = name
    st.session_state["last_dataset"] = name
    st.session_state["pending_ask"] = True


def _dataset_changed() -> None:
    """Keep one dataset selected (clicking the selected one again would clear it) and drop the old answer."""
    if st.session_state.get("dataset") is None:
        st.session_state["dataset"] = st.session_state.get("last_dataset")
        return
    st.session_state["last_dataset"] = st.session_state["dataset"]
    st.session_state.pop("result", None)


def _ask(dataset: str, question: str) -> None:
    with st.spinner("Writing and checking SQL..."):
        try:
            st.session_state["result"] = client.ask(dataset, question)
        except client.APIError as err:
            st.session_state["result"] = {"api_error": str(err)}


# ---------- pieces of the page ----------

def _header() -> None:
    logo = (f'<img src="data:image/png;base64,{base64.b64encode(LOGO.read_bytes()).decode()}" '
            f'width="56" height="56" style="border-radius:12px" alt="">') if LOGO.exists() else ""
    st.markdown(
        f'<div style="display:flex;align-items:center;gap:14px;margin-bottom:0.2rem">{logo}'
        f'<div><div style="font-size:2rem;font-weight:700;line-height:1.1">DataCopilot</div>'
        f'<div style="opacity:0.8;font-size:0.95rem">{TAGLINE}</div></div></div>',
        unsafe_allow_html=True)


def _sidebar(info: dict, names: list[str]) -> None:
    with st.sidebar:
        st.subheader("About")
        st.markdown(
            "DataCopilot answers questions about data in **English or Hinglish**.\n\n"
            "- The **LLM writes SQL**; the **database computes** every number.\n"
            "- A check refuses questions the data can't answer, and never runs a change to the data.\n"
            "- Every answer shows its SQL and can be downloaded as CSV.\n\n"
            f"**Datasets:** {', '.join(names)}.")
        with st.expander("Technical details", expanded=False):
            llm = info.get("llm", {})
            st.caption(f"LLM: {llm.get('provider', '?')} / {llm.get('model', '?')}" if "error" not in llm
                       else f"LLM not configured: {llm['error']}")
            st.caption(f"API: {client.api_url()}")


def _details(result: dict) -> None:
    gate = result["gate"]
    t = result.get("timings_ms", {})
    with st.expander("Details", expanded=False):
        st.caption(f"Gate: P(answerable) = {gate['p_answerable']:.2f} (threshold {gate['threshold']}) · "
                   f"LLM {t.get('llm', 0) / 1000:.1f} s · total {t.get('total', 0) / 1000:.1f} s · "
                   f"request {result['request_id']}")


def _refusal_card(result: dict) -> None:
    refusal = result.get("refusal") or {}
    suggestion = refusal.get("suggestion")
    with st.container(border=True):
        st.markdown("**Not answered from this dataset**")
        if suggestion:   # the suggestion is what matters; the reasons are secondary on a small screen
            st.info(f"This looks like a question for the {suggestion['dataset']} dataset.")
            why = " ".join(r["text"] for r in refusal.get("reasons", [])[:2])
            if why:
                st.caption(f"Why not {result['dataset']}: {why}")
            st.button(f"Switch to {suggestion['dataset']} and ask again", key="switch_dataset",
                      on_click=_switch_dataset, args=(suggestion["dataset"],), type="primary")
        else:
            st.info(result["message"])
            if refusal.get("reasons"):
                st.caption("Tip: rephrase with the words the dataset uses (see the description above), "
                           "or pick another dataset.")
        _details(result)


def _answer_card(result: dict) -> None:
    chart = result.get("chart") or {}
    is_metric = chart.get("type") == "metric" and bool(result["rows"])
    figure = charts.make_figure(chart, result["columns"], result["rows"])
    with st.container(border=True):
        if is_metric:  # one value: the tile is the answer; no repeated summary line
            st.metric(charts.label(chart.get("y")), charts.fmt(result["rows"][0][0]))
        elif result.get("summary"):
            st.markdown(f"**{result['summary']}**")
        labels = (["Chart"] if figure is not None else []) + ["Table", "SQL"]
        tabs = dict(zip(labels, st.tabs(labels)))
        if figure is not None:
            with tabs["Chart"]:
                st.plotly_chart(figure, theme="streamlit", config={"displaylogo": False, "displayModeBar": False})
        with tabs["Table"]:
            st.caption(f"{result['row_count']:,} row(s)"
                       + (f" (the query stopped at {result['row_count']:,} rows; there are more)"
                          if result["truncated"] else ""))
            st.dataframe(table_view.display_table(result["columns"], result["rows"]), hide_index=True)
            if result["rows"]:
                csv_cols = st.columns([1, 1, 3])
                csv_cols[0].download_button(
                    "Download CSV", data=csv_export.to_csv_bytes(result["columns"], result["rows"], rounded=True),
                    file_name=csv_export.file_name(result["dataset"]), mime="text/csv",
                    help="Numbers rounded as shown on screen", icon=":material/download:")
                csv_cols[1].download_button(
                    "Exact values", data=csv_export.to_csv_bytes(result["columns"], result["rows"]),
                    file_name=csv_export.file_name(result["dataset"], exact=True), mime="text/csv",
                    help="Every value exactly as the database returned it", type="tertiary",
                    icon=":material/download:")
        with tabs["SQL"]:
            st.code(result["sql"], language="sql")
        if result.get("hints"):
            st.caption("Names matched in the data: " + charts.hints_text(result["hints"]))
        _details(result)


# ---------- page ----------

st.set_page_config(page_title="DataCopilot", page_icon=str(LOGO) if LOGO.exists() else None, layout="wide")
_header()

try:
    info = client.health()
    names = client.datasets()
except client.APIError as err:
    st.error(str(err))
    st.stop()

_sidebar(info, names)

if not names:
    st.warning("No datasets are available on the server.")
    st.stop()

if st.session_state.get("dataset") not in names:
    st.session_state["dataset"] = st.session_state.get("last_dataset") if \
        st.session_state.get("last_dataset") in names else names[0]
st.session_state["last_dataset"] = st.session_state["dataset"]
dataset = st.segmented_control("Dataset", names, key="dataset", on_change=_dataset_changed)
if DESCRIPTIONS.get(dataset):
    st.caption(DESCRIPTIONS[dataset])
examples = EXAMPLES.get(dataset, [])
question = st.text_area("Question", key="question", placeholder=examples[0] if examples else "", max_chars=500)

if st.button("Ask", type="primary", disabled=not question.strip()):
    _ask(dataset, question)
if examples:
    # Open only while no answer is shown, so on a phone the answer comes right under the Ask button.
    with st.expander("Try an example", expanded="result" not in st.session_state):
        cols = st.columns(len(examples))
        for i, (col, text) in enumerate(zip(cols, examples)):
            col.button(text, key=f"example_{dataset}_{i}", on_click=_set_question, args=(text,))
if st.session_state.pop("pending_ask", False) and question.strip():
    _ask(dataset, question)

result = st.session_state.get("result")
if result and "api_error" in result:
    st.error(result["api_error"])
elif result and result["status"] == "refused":
    _refusal_card(result)
elif result and result["status"] == "failed":
    with st.container(border=True):
        st.warning(f"No answer: {result['error']}")
        if result.get("sql"):
            st.code(result["sql"], language="sql")
        _details(result)
elif result:
    _answer_card(result)
