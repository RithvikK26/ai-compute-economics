"""AI Compute Economics public application."""

import streamlit as st

from compute_economics.reporting import safe_text
from compute_economics.ui import decision, economics_view, evidence, financing, risk
from compute_economics.ui.controls import publish, sidebar
from compute_economics.ui.presentation import configuration_label, label
from compute_economics.ui.service import compute_preset

st.set_page_config(page_title="AI Compute Economics", layout="wide", initial_sidebar_state="auto")
st.markdown(
    """<style>
.block-container {max-width:1150px;padding-top:3.5rem;padding-bottom:3rem;}
.block-container h1,.block-container h2,.block-container h3 {letter-spacing:-0.035em;}
.block-container h1 {font-weight:680;font-size:2.35rem;line-height:1.1;}
.block-container h2 {font-size:1.55rem;}
[data-testid="stMetric"] {background:white;border:1px solid #D6E0E4;border-radius:6px;padding:12px 14px;}
[data-testid="stMetricValue"] {font-size:clamp(1.01rem, 1.8vw, 1.55rem);}
[data-testid="stMetricLabel"] p {white-space:normal;}
[data-testid="stSidebar"] {border-right:1px solid #DFE6EA;}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {color:#465C69;opacity:1;}
@media(max-width:650px) {
    .block-container {padding-top:3.1rem;padding-left:1rem;padding-right:1rem;}
    .block-container h1 {font-size:1.85rem;}
    .block-container h2 {font-size:1.3rem;}
    [data-testid="stMetric"] {padding:8px 10px;}
    [data-testid="stMetricLabel"] p {font-size:.82rem;}
}
</style>""",
    unsafe_allow_html=True,
)
if "completed" not in st.session_state:
    with st.spinner("Loading the base case…"):
        publish(compute_preset("Stable demand"))
bundle = st.session_state["completed"]
sidebar(bundle)
view = (
    st.segmented_control(
        "Research sections",
        [
            "Overview",
            "Compare Costs",
            "Risk & Scenarios",
            "Credit & Financing",
            "Data & Methodology",
        ],
        default="Overview",
        key="view",
        label_visibility="collapsed",
    )
    or "Overview"
)
if view == "Overview":
    st.title("AI Compute Economics")
    st.write("Compare the cost of renting, reserving or owning AI computing capacity.")
    st.caption("Independent research by Rithvik Konda")
else:
    st.caption("AI Compute Economics")
st.caption(
    f"{safe_text(label(bundle.run.scenario_id))} · "
    f"{configuration_label(bundle.run.configuration_id)} · {bundle.run.horizon_months} months"
)
{
    "Overview": decision.render,
    "Compare Costs": economics_view.render,
    "Risk & Scenarios": risk.render,
    "Credit & Financing": financing.render,
    "Data & Methodology": evidence.render,
}[view](bundle)
if st.session_state.get("input_error"):
    st.error(
        "Changes were not applied. The last completed result is shown. "
        + safe_text(st.session_state["input_error"])
    )
