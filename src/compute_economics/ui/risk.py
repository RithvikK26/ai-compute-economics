"""Scenario analysis, with the full two-dimensional grid available on request."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from compute_economics.ui.charts import capacity_chart, finish, frontier_chart, policy_label
from compute_economics.ui.common import compact_dollars, policy_picker, show_chart
from compute_economics.ui.presentation import display_table, label


def stress_table(paths):
    st.dataframe(
        [
            {
                "Test": name.replace("_", " ").capitalize(),
                "Full workload served": "Yes" if row["feasible"] else "No",
                "Cost in today's dollars": compact_dollars(row["fixed_pv_usd"]),
                "Best in hindsight": policy_label(row["scenario_optimum"]),
                "Extra cost in today's dollars": compact_dollars(row["regret_usd"]),
            }
            for name, row in paths.items()
        ],
        hide_index=True,
    )


def grid_chart(surface):
    frame = pd.DataFrame(surface)
    if frame.empty:
        return None
    frame["fleet"] = frame.winner.map(
        lambda value: int(value.split(":")[1]) if isinstance(value, str) else None
    )
    sizes = frame.pivot(index="acquisition_multiplier", columns="demand_multiplier", values="fleet")
    policy = frame.pivot(
        index="acquisition_multiplier", columns="demand_multiplier", values="winner"
    )
    chart = go.Figure(
        go.Heatmap(
            x=sizes.columns.to_list(),
            y=sizes.index.to_list(),
            z=sizes.to_numpy(),
            text=policy.map(policy_label).to_numpy(),
            colorscale="Teal",
            colorbar={"title": "GPU servers"},
            hovertemplate="Demand ×%{x:.2f}<br>Acquisition ×%{y:.2f}<br>Strategy %{text}<extra></extra>",
        )
    )
    chart.add_scatter(
        x=[1],
        y=[1],
        mode="markers",
        name="Active inputs",
        marker={"symbol": "diamond-open", "size": 12, "color": "#19374E"},
    )
    return finish(
        chart,
        "Number of servers in the lowest-cost strategy",
        "Demand × active assumption",
        "Acquisition cost × active assumption",
    )


def render(bundle):
    st.header("What could change the decision?")
    with st.spinner("Testing demand and pricing changes…"):
        a = bundle.risk
    stress = a["fixed_policy_demand_stress"]
    if stress:
        st.write(
            f"**{policy_label(stress['fixed_policy_id'])}** is held fixed across paths. "
            "The hindsight strategy shows what would have cost least after seeing the outcome."
        )
        stress_table(stress["paths"])
        demand = a["frontier"]["demand"]
        if demand["winner_switch_intervals"]:
            switch = min(
                demand["winner_switch_intervals"], key=lambda row: abs(sum(row["bracket"]) / 2 - 1)
            )
            low, high = switch["bracket"]
            st.write(
                f"**Nearby change.** Between {low:.2f}× and {high:.2f}× active demand, the modeled winner changes from "
                f"{policy_label(switch['from'])} to {policy_label(switch['to'])}."
            )
        st.caption(
            "Thresholds are intervals between tested points. These scenarios carry no assigned probability."
        )
    else:
        st.warning("Risk comparisons need a feasible starting strategy.")
    selected = policy_picker(bundle, "capacity_policy")
    p = bundle.ledger(selected)
    if p.block_ledger:
        total = p.delivered_tokens + p.unmet_tokens
        st.metric(
            "Workload demand not served", f"{p.unmet_tokens / total:.1%}" if total else "No demand"
        )
        if p.unmet_tokens:
            st.caption(
                f"{p.unmet_tokens / 1e12:.3g} trillion output tokens unserved over the project horizon."
            )
        show_chart(capacity_chart(pd.DataFrame(p.block_ledger)), "capacity_service")
    else:
        st.info("Workload served over time is unavailable for this strategy.")
    st.subheader("Which assumptions move cost most?")
    tests = a["sensitivities"]["one_at_a_time"]
    ranks = []
    for name, test in tests.items():
        points = [p["fixed_pv_usd"] for p in test["points"] if p["fixed_pv_usd"] is not None]
        if len(points) > 1:
            ranks.append((max(points) - min(points), label(name)))
    if ranks:
        ordered = sorted(ranks)
        chart = go.Figure(
            go.Bar(
                x=[v for v, _ in ordered],
                y=[name for _, name in ordered],
                orientation="h",
                marker_color="#087F72",
            )
        )
        show_chart(
            finish(
                chart, "Cost range across tested inputs", "Present-value cost range ($)", "", 340
            ),
            "risk_ranges",
        )
        st.caption(
            "Ranges retain the selected fleet and reflect the tested input ranges, which differ by assumption."
        )
    if st.toggle("Show downside cases and decision thresholds"):
        axis = st.selectbox("Decision threshold", list(a["frontier"]), format_func=label)
        show_chart(frontier_chart(a, axis), "decision_threshold")
        display_table(pd.DataFrame(a["frontier"][axis]["winner_switch_intervals"]), axis=axis)
        for name, test in a["named_stresses"].items():
            st.write(f"**{label(name)}**")
            stress_table(test["paths"])
    if st.toggle("Calculate full demand and hardware-cost grid"):
        with st.spinner("Evaluating 400 demand and acquisition combinations…"):
            show_chart(grid_chart(bundle.detailed_analysis["surface"]), "fleet_grid")
        st.caption(
            "Color shows how many GPU servers to own or reserve. Hover for the strategy. Blank cells have no feasible option."
        )
