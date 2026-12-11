"""Streamlit UI: pick a dataset, ask a question, see the answer table and the SQL that produced it.

Run locally (API on http://localhost:8000, or set API_URL):
    streamlit run src/datacopilot/ui/app.py

Module 8 additions: a one-line description per dataset (D), example questions as buttons that fill the
question box (A), and a refusal card with the reasons and a "Switch to <dataset>" button when the API
suggests another dataset (C). The last result is kept in session state so those buttons can rerun the page.
"""
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # allow `streamlit run` from a checkout

from datacopilot.ui import charts, client, csv_export, table_view  # noqa: E402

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


def _set_question(text: str) -> None:
    st.session_state["question"] = text


def _switch_dataset(name: str) -> None:
    """Refusal card button: move to the suggested dataset and ask the same question again."""
    st.session_state["dataset"] = name
    st.session_state["pending_ask"] = True


def _clear_result() -> None:
    st.session_state.pop("result", None)


def _ask(dataset: str, question: str) -> None:
    with st.spinner("Writing and checking SQL..."):
        try:
            st.session_state["result"] = client.ask(dataset, question)
        except client.APIError as err:
            st.session_state["result"] = {"api_error": str(err)}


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
        else:
            st.info(result["message"])
        if suggestion:
            st.button(f"Switch to {suggestion['dataset']} and ask again", key="switch_dataset",
                      on_click=_switch_dataset, args=(suggestion["dataset"],), type="primary")
        elif refusal.get("reasons"):
            st.caption("Tip: rephrase with the words the dataset uses (see the description above), "
                       "or pick another dataset.")


st.set_page_config(page_title="DataCopilot", layout="wide")
st.title("DataCopilot")
st.caption("Ask a question in English or Hinglish. The LLM only writes SQL; the database computes the answer.")

try:
    info = client.health()
    names = client.datasets()
except client.APIError as err:
    st.error(str(err))
    st.stop()

with st.sidebar:
    st.subheader("Server")
    llm = info.get("llm", {})
    st.write(f"LLM: `{llm.get('provider', '?')}` / `{llm.get('model', '?')}`" if "error" not in llm
             else f"LLM not configured: {llm['error']}")
    st.write(f"API: `{client.api_url()}`")

if not names:
    st.warning("No datasets are available on the server.")
    st.stop()

if st.session_state.get("dataset") not in names:
    st.session_state["dataset"] = names[0]
dataset = st.selectbox("Dataset", names, key="dataset", on_change=_clear_result)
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
elif result:
    status = result["status"]
    if status == "refused":
        _refusal_card(result)
    elif status == "failed":
        st.warning(f"No answer: {result['error']}")
    else:
        chart = result.get("chart") or {}
        is_metric = chart.get("type") == "metric" and bool(result["rows"])
        if is_metric:  # one value: the tile is the answer; no repeated summary line
            st.metric(charts.label(chart.get("y")), charts.fmt(result["rows"][0][0]))
        elif result.get("summary"):
            st.markdown(f"**{result['summary']}**")
        figure = charts.make_figure(chart, result["columns"], result["rows"])
        if figure is not None:
            st.plotly_chart(figure, theme="streamlit", config={"displaylogo": False})
        with (st.expander("Show table") if is_metric else st.container()):
            st.caption(f"{result['row_count']:,} row(s)"
                       + (f" (the query stopped at {result['row_count']:,} rows; there are more)"
                          if result["truncated"] else ""))
            st.dataframe(table_view.display_table(result["columns"], result["rows"]), hide_index=True)
            if result["rows"]:
                csv_cols = st.columns([1, 1, 4])
                csv_cols[0].download_button(
                    "Download CSV", data=csv_export.to_csv_bytes(result["columns"], result["rows"], rounded=True),
                    file_name=csv_export.file_name(result["dataset"]), mime="text/csv",
                    help="Numbers rounded as shown on screen")
                csv_cols[1].download_button(
                    "Exact values", data=csv_export.to_csv_bytes(result["columns"], result["rows"]),
                    file_name=csv_export.file_name(result["dataset"], exact=True), mime="text/csv",
                    help="Every value exactly as the database returned it", type="tertiary")
        if result.get("hints"):
            st.caption("Names matched in the data: " + charts.hints_text(result["hints"]))
    if result.get("sql"):
        st.code(result["sql"], language="sql")
    gate = result["gate"]
    t = result.get("timings_ms", {})
    st.caption(f"Gate: P(answerable) = {gate['p_answerable']:.2f} (threshold {gate['threshold']}) · "
               f"LLM {t.get('llm', 0) / 1000:.1f} s · total {t.get('total', 0) / 1000:.1f} s · "
               f"request {result['request_id']}")
