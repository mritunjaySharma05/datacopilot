"""Streamlit UI: pick a dataset, ask a question, see the answer, its chart, table and SQL.

Run locally from the repo root (API on http://localhost:8000, or set API_URL), so .streamlit/config.toml
(the dark navy theme) is picked up:
    streamlit run src/datacopilot/ui/app.py

Layout (Module 8): a centred ~700 px column; header with logo; four dataset cards (2 x 2 on phones);
a question bar (form: Enter submits) with example chips; an answer card (where it came from, summary,
Chart / Table / SQL tabs, footer with time and CSV) or a refusal card with "Switch to <dataset>".
The About sidebar starts collapsed. The last result is kept in session state so buttons can rerun.
"""
import base64
import html
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # allow `streamlit run` from a checkout

from datacopilot.ui import charts, client, csv_export, table_view  # noqa: E402

LOGO = Path(__file__).resolve().parent / "assets" / "logo.png"
TAGLINE = "Ask your data in English or Hinglish. Get answers you can check."
ACCENT = "#F4A259"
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
# Dataset cards: icon, title and subtitle; and a one-line description (years from the data, 2026-12-11).
CARDS = {
    "olist": (":material/shopping_cart:", "E-commerce", "Olist, Brazil"),
    "ipl": (":material/sports_cricket:", "IPL cricket", "Matches, balls"),
    "f1": (":material/sports_motorsports:", "Formula 1", "Races, drivers"),
    "crop": (":material/agriculture:", "Indian crops", "1997–2015"),
}
TRUST = [":material/check: SQL shown", ":material/lock: Read-only", ":material/download: CSV export"]
DESCRIPTIONS = {
    "olist": "Brazilian online shop, 2016-2018: orders, payments, products and categories, sellers, customers, reviews.",
    "ipl": "Indian Premier League cricket, 2008-2026: every match (teams, venue, winner) and every ball bowled.",
    "f1": "Formula 1, 2014-2026: races, results by session, laps, pit stops, driver and team standings.",
    "crop": "Indian crop production, 1997-2015: area and production by state, district, crop, season and year.",
}
CSS = """
<style>
.dc-header {text-align:center; margin:0.2rem 0 1.2rem}
.dc-header img {width:64px; height:64px; border-radius:14px}
.dc-header .dc-title {font-size:2.1rem; font-weight:700; line-height:1.15; margin-top:0.35rem}
.dc-header .dc-tag {opacity:0.8; font-size:0.95rem}
.st-key-trust {margin:0 auto}
.st-key-trust [role="radiogroup"] {justify-content:center}
.st-key-trust button {opacity:1 !important; background:transparent !important; border:1px solid #2C4170 !important;
  color:#F7F6F2 !important; cursor:default !important; font-size:0.78rem}
.st-key-trust button p, .st-key-trust button span {color:#F7F6F2 !important}
.dc-step {display:flex; align-items:center; gap:0.55rem; font-weight:600; font-size:0.95rem; margin:0.9rem 0 0.35rem}
.dc-step span {display:inline-flex; align-items:center; justify-content:center; width:1.5rem; height:1.5rem;
  border-radius:50%; background:#F7E3CC; color:#14213D; font-size:0.8rem; font-weight:700}
.st-key-ds_cards button {width:100%; min-height:5.2rem; border-radius:14px; border:1px solid #2C4170;
  background:#1E2F55; line-height:1.25; padding:0.7rem 0.85rem; justify-content:flex-start}
.st-key-ds_cards button > div {width:100%; justify-content:flex-start}
.st-key-ds_cards button span[data-has-shortcut] {display:flex; flex-direction:column; align-items:flex-start;
  gap:0.3rem; width:100%}
.st-key-ds_cards button [data-testid="stMarkdownContainer"] {text-align:left; width:100%}
.st-key-ds_cards button [data-testid="stIconMaterial"] {color:#F4A259; font-size:1.35rem}
.st-key-ds_cards button p {font-size:0.82rem; text-align:left}
.st-key-schema_box {margin:0.6rem 0 1rem}
.st-key-schema_box [data-testid="stExpander"] details {border:1px dashed #3A5288 !important; border-radius:12px;
  background:transparent}
.st-key-schema_box [data-testid="stExpander"] summary {font-size:0.9rem}
.st-key-schema_box [data-testid="stExpander"] summary [data-testid="stIconMaterial"] {color:#F4A259}
.dc-schema {font-size:0.8rem}
.dc-schema code {background:transparent; color:#F7F6F2; font-size:0.78rem; padding:0}
.dc-schema div.dc-t {margin:0.15rem 0; line-height:1.45}
.dc-question {opacity:0.7; font-size:0.85rem; margin-bottom:0.15rem}
.dc-answer {font-size:28px; font-weight:700; line-height:1.25; margin:0.1rem 0 0.4rem}
@media (max-width: 640px) {.dc-answer {font-size:21px}}
@media (max-width: 640px) {
  .st-key-ds_cards [data-testid="stHorizontalBlock"] {flex-wrap:wrap; gap:0.5rem}
  .st-key-ds_cards [data-testid="stColumn"] {flex:1 1 calc(50% - 0.5rem) !important;
    min-width:calc(50% - 0.5rem) !important; width:calc(50% - 0.5rem) !important}
}
[data-testid="stForm"] {background:#1E2F55; border:1px solid #2C4170; border-radius:16px; padding:0.6rem 0.8rem}
[data-testid="stForm"] [data-testid="stHorizontalBlock"] {align-items:center; flex-wrap:nowrap}
[data-testid="stForm"] [data-testid="stColumn"]:first-child {flex:1 1 auto !important; width:auto !important;
  min-width:0 !important}
[data-testid="stForm"] [data-testid="stColumn"]:last-child {flex:0 0 auto !important; width:auto !important;
  min-width:0 !important}
.st-key-answer_card, .st-key-refusal_card {border-radius:16px}
.st-key-answer_footer [data-testid="stHorizontalBlock"] {flex-wrap:nowrap; align-items:center}
.st-key-answer_footer [data-testid="stColumn"]:first-child {flex:1 1 auto !important; min-width:0 !important}
.st-key-answer_footer [data-testid="stColumn"]:last-child {flex:0 0 auto !important; width:auto !important;
  min-width:0 !important}
.dc-source {opacity:0.75; font-size:0.85rem; margin-bottom:0.2rem}
</style>
"""


# ---------- callbacks (run before the page is drawn again) ----------

def _pick_dataset(name: str) -> None:
    if st.session_state.get("dataset") != name:
        st.session_state["dataset"] = name
        st.session_state.pop("result", None)


def _switch_dataset(name: str) -> None:
    """Refusal card button: move to the suggested dataset and ask the same question again."""
    st.session_state["dataset"] = name
    st.session_state["pending_ask"] = True


def _example_picked(key: str) -> None:
    """An example chip fills the question bar and asks it; the chip is then cleared."""
    text = st.session_state.get(key)
    if text:
        st.session_state["question"] = text
        st.session_state["pending_ask"] = True
    st.session_state[key] = None


def _ask(dataset: str, question: str) -> None:
    with st.spinner("Writing and checking SQL..."):
        st.session_state["asked"] = question
        try:
            st.session_state["result"] = client.ask(dataset, question)
        except client.APIError as err:
            st.session_state["result"] = {"api_error": str(err)}


# ---------- pieces of the page ----------

def _header() -> None:
    logo = (f'<img src="data:image/png;base64,{base64.b64encode(LOGO.read_bytes()).decode()}" alt="">'
            if LOGO.exists() else "")
    st.markdown(f'<div class="dc-header">{logo}<div class="dc-title">DataCopilot</div>'
                f'<div class="dc-tag">{TAGLINE}</div></div>', unsafe_allow_html=True)


def _trust_chips() -> None:
    """Three small outlined chips under the header (display only: disabled pills)."""
    st.pills("Trust", TRUST, key="trust", disabled=True, label_visibility="collapsed")


def _step(n: int, text: str) -> None:
    st.markdown(f'<div class="dc-step"><span>{n}</span>{html.escape(text)}</div>', unsafe_allow_html=True)


def _schema_tables(dataset: str) -> list[dict] | None:
    """Tables and columns from the API (cached per session); None if the API has no schema endpoint."""
    cache = st.session_state.setdefault("schemas", {})
    if dataset not in cache:
        try:
            cache[dataset] = client.schema(dataset)
        except client.APIError:
            cache[dataset] = None
    return cache[dataset]


def _schema_box(dataset: str) -> None:
    tables = _schema_tables(dataset)
    if not tables:
        return
    rows = "".join(f'<div class="dc-t"><b><code>{html.escape(t["name"])}</code></b> '
                   f'<code>{html.escape(", ".join(t["columns"]))}</code></div>' for t in tables)
    with st.container(key="schema_box"):
        with st.expander("What's in this data", icon=":material/table_chart:", expanded=False):
            st.markdown(f'<div class="dc-schema">{rows}</div>', unsafe_allow_html=True)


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


def _dataset_cards(names: list[str], selected: str) -> None:
    # The selected card gets the accent border (CSS keyed on the button's container class).
    st.markdown(f"<style>.st-key-ds_{selected} button {{border:2px solid {ACCENT} !important}}</style>",
                unsafe_allow_html=True)
    with st.container(key="ds_cards"):
        for col, name in zip(st.columns(len(names)), names):
            icon, title, subtitle = CARDS.get(name, (None, name, ""))
            col.button(f"**{title}**  \n{subtitle}", key=f"ds_{name}", icon=icon, on_click=_pick_dataset,
                       args=(name,), use_container_width=True)
    if DESCRIPTIONS.get(selected):
        st.caption(DESCRIPTIONS[selected])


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
    with st.container(border=True, key="refusal_card"):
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
    with st.container(border=True, key="answer_card"):
        st.markdown(f'<div class="dc-source">Answered from {result["dataset"]} data</div>'
                    f'<div class="dc-question">{html.escape(result.get("question") or st.session_state.get("asked", ""))}</div>',
                    unsafe_allow_html=True)
        if is_metric:  # one value: the tile is the answer; no repeated summary line
            st.metric(charts.label(chart.get("y")), charts.fmt(result["rows"][0][0]))
        elif result.get("summary"):
            st.markdown(f'<div class="dc-answer">{html.escape(result["summary"])}</div>', unsafe_allow_html=True)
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
                st.download_button(
                    "Exact values (CSV)", data=csv_export.to_csv_bytes(result["columns"], result["rows"]),
                    file_name=csv_export.file_name(result["dataset"], exact=True), mime="text/csv",
                    help="Every value exactly as the database returned it", type="tertiary",
                    icon=":material/download:")
        with tabs["SQL"]:
            st.code(result["sql"], language="sql")
        if result.get("hints"):
            st.caption("Names matched in the data: " + charts.hints_text(result["hints"]))
        total = result.get("timings_ms", {}).get("total", 0) / 1000
        with st.container(key="answer_footer"):
            left, right = st.columns([3, 2], vertical_alignment="center")
        left.caption(f"Read-only SQL · {total:.1f} s")
        if result["rows"]:
            right.download_button(
                "Download CSV", data=csv_export.to_csv_bytes(result["columns"], result["rows"], rounded=True),
                file_name=csv_export.file_name(result["dataset"]), mime="text/csv",
                help="Numbers rounded as shown on screen", icon=":material/download:")
        _details(result)


# ---------- page ----------

st.set_page_config(page_title="DataCopilot", page_icon=str(LOGO) if LOGO.exists() else None,
                   layout="centered", initial_sidebar_state="collapsed")
st.markdown(CSS, unsafe_allow_html=True)
_header()
_trust_chips()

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
    st.session_state["dataset"] = names[0]
dataset = st.session_state["dataset"]
_step(1, "Pick a dataset")
_dataset_cards(names, dataset)

examples = EXAMPLES.get(dataset, [])
_step(2, "Ask a question")
with st.form("ask_form", border=False):
    q_col, b_col = st.columns([5, 1])
    q_col.text_input("Question", key="question", placeholder=examples[0] if examples else "Ask a question",
                     max_chars=500, label_visibility="collapsed")
    submitted = b_col.form_submit_button("Ask", type="primary", key="ask")
if examples:
    st.pills("Examples", examples, key=f"examples_{dataset}", label_visibility="collapsed",
             on_change=_example_picked, args=(f"examples_{dataset}",))
_schema_box(dataset)

question = st.session_state.get("question", "")
if submitted or st.session_state.pop("pending_ask", False):
    if question.strip():
        _ask(dataset, question)
    elif submitted:
        st.caption("Type a question, or pick one of the examples.")

result = st.session_state.get("result")
if result and "api_error" in result:
    st.error(result["api_error"])
elif result and result["status"] == "refused":
    _refusal_card(result)
elif result and result["status"] == "failed":
    with st.container(border=True, key="failed_card"):
        st.warning(f"No answer: {result['error']}")
        if result.get("sql"):
            st.code(result["sql"], language="sql")
        _details(result)
elif result:
    _answer_card(result)
