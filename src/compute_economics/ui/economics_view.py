"""Cash needs and comparable pricing under the active scenario."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from compute_economics.ui.charts import finish, policy_label
from compute_economics.ui.common import (
    best_by_family,
    compact_dollars,
    markdown_dollars,
    policy_picker,
    show_chart,
)
from compute_economics.ui.controls import economics_form
from compute_economics.ui.presentation import display_table


def render(bundle):
    st.header("Compare costs and cash needs")
    rows = [
        {
            "Strategy": policy_label(p["policy_id"]),
            "Cost in today's dollars": compact_dollars(p["pv_cost_usd"]),
            "Upfront cash": compact_dollars(p["upfront_usd"]),
            "Workload served": "No demand"
            if p["service_fraction"] is None
            else f"{p['service_fraction']:.1%}",
            "Status": {
                "conditional": "Meets requirements",
                "ineligible": "Does not meet requirements",
                "unavailable": "Unavailable",
            }[p["status"]],
        }
        for _, p in best_by_family(bundle.analysis["policies"])
        if p
    ]
    st.dataframe(rows, hide_index=True)
    selected = policy_picker(bundle, "economics_policy")
    result = bundle.ledger(selected)
    cols = st.columns(3)
    cols[0].metric("Total cost before discounting", compact_dollars(result.tco_usd))
    cols[1].metric("Upfront cash", compact_dollars(result.upfront_usd))
    cols[2].metric("Total contractual commitment", compact_dollars(result.obligation_usd))
    if not result.monthly_ledger:
        st.warning("Monthly costs are unavailable for this strategy. " + " ".join(result.warnings))
    else:
        frame = pd.DataFrame(result.monthly_ledger)
        monthly = frame.iloc[1:].copy()
        recurring = monthly.cash_usd - monthly.get("residual_usd", 0) - monthly.get("exit_usd", 0)
        st.caption(
            f"Upfront cash is separate from the monthly chart. Net proceeds from equipment "
            f"at exit are {markdown_dollars(-float(monthly.get('residual_usd', pd.Series(dtype=float)).sum()) - float(monthly.get('exit_usd', pd.Series(dtype=float)).sum()))}."
        )
        chart = go.Figure(
            go.Scatter(
                x=monthly.period,
                y=recurring,
                mode="lines",
                line={"color": "#087F72"},
                name="Monthly operating cash",
            )
        )
        show_chart(finish(chart, "Recurring monthly cash outflows", "Month", "USD", 330), "monthly")
        if st.toggle("Show cumulative cash and cost components"):
            cumulative = go.Figure(
                go.Scatter(x=frame.period, y=frame.cash_usd.cumsum(), line={"color": "#41658A"})
            )
            show_chart(
                finish(cumulative, "Cumulative cash outflow", "Month", "USD", 300), "cumulative"
            )
            components = sorted(
                ((k, v) for k, v in result.category_pv_usd.items() if v),
                key=lambda kv: abs(kv[1]),
                reverse=True,
            )
            bars = go.Figure(
                go.Bar(
                    x=[v for _, v in components][::-1],
                    y=[k.replace("_", " ").title() for k, _ in components][::-1],
                    orientation="h",
                    marker_color="#087F72",
                )
            )
            show_chart(
                finish(bars, "Components of present-value cost", "USD", "", 350), "components"
            )
            st.dataframe(
                [
                    {"Cost component": k.replace("_", " ").title(), "Present value ($)": v}
                    for k, v in components
                ],
                hide_index=True,
            )
        if st.toggle("Show detailed monthly ledger"):
            display_table(frame)
    unit = result.levelized_usd_million_tokens
    if unit is not None:
        st.caption(
            f"Discounted cost per million output tokens delivered is {unit:.3g} USD for this workload."
        )
    economics_form(bundle)
