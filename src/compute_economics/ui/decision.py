"""Executive view of comparable sourcing alternatives."""

from datetime import datetime
from html import escape

import streamlit as st

from compute_economics.market import STALE, age
from compute_economics.ui.charts import policy_label
from compute_economics.ui.common import best_by_family, compact_dollars, markdown_dollars
from compute_economics.ui.evidence import switch_price
from compute_economics.ui.service import market_snapshot


def observation_date(observation):
    date = datetime.fromisoformat(observation["observed_at_utc"])
    return f"{date:%B} {date.day}, {date.year}"


def pricing_context(bundle):
    run = bundle.run
    receipt = run.comparison_filters.get("market_price")
    observed = market_snapshot(receipt) if receipt else None
    latest = market_snapshot()
    frozen_rate = next(e.value for e in run.evidence if e.input_id == "od_price_usd")
    if run.configuration_id == "cw-b300-8":
        frozen_rate = None
    historical = not observed and run.od_price_usd == frozen_rate
    rate = (
        f"\\${run.od_price_usd:,.2f} per eight-GPU server-hour"
        if run.od_price_usd is not None
        else "rental price unavailable"
    )
    if observed:
        date = observation_date(observed[1])
        st.caption(f"**Active rental pricing · CoreWeave list price checked {date}** · {rate}")
        if age(observed[1]) > STALE:
            st.warning("The price observation is older than 14 days.")
    else:
        source = (
            "Historical research rate · September 27, 2026" if historical else "Custom assumption"
        )
        st.caption(f"**Active rental pricing · {source}** · {rate}")
    if latest and receipt != latest[0]:
        date = observation_date(latest[1])
        price = latest[1]["prices"][run.configuration_id]
        st.caption(
            f"**Latest verified list price** · \\${price:,.2f} per server-hour · checked {date}. "
            "Applying it changes only the rental rate."
        )
        if age(latest[1]) > STALE:
            st.warning("The latest archived price is older than 14 days.")
        if st.button("Use latest verified rental price", key="overview_latest"):
            switch_price(bundle, latest=True)
    if not historical:
        if st.button("Restore September research pricing", key="overview_historical"):
            switch_price(bundle, latest=False)


def cost_comparison(policies):
    families = list(best_by_family(policies))
    costs = [
        p["pv_cost_usd"]
        for _, p in families
        if p and p["status"] == "conditional" and p["pv_cost_usd"] is not None
    ]
    low, high = min([0, *costs]), max([0, *costs])
    span = high - low or 1
    zero = -low / span * 100
    rows = []
    for name, policy in families:
        if policy and policy["status"] == "conditional" and policy["pv_cost_usd"] is not None:
            cost = policy["pv_cost_usd"]
            detail = policy_label(policy["policy_id"])
            value = compact_dollars(cost)
            bar = (
                f'<div class="cost-track" aria-hidden="true" style="--zero:{zero:.4f}%">'
                f'<span style="left:{zero + min(cost, 0) / span * 100:.4f}%;'
                f'width:{abs(cost) / span * 100:.4f}%"></span></div>'
            )
        else:
            detail = (
                "Inputs unavailable"
                if not policy or policy["status"] == "unavailable"
                else "Does not meet workload or cash requirements"
            )
            value = "—"
            bar = ""
        rows.append(
            '<div class="cost-row">'
            f'<div class="cost-label"><strong>{escape(name)}</strong><b>{escape(value)}</b></div>'
            f'{bar}<div class="cost-detail">{escape(detail)}</div></div>'
        )
    st.html(
        """<style>
.cost-compare {display:grid;gap:.6rem;font-size:.9rem;}
.cost-row {display:grid;gap:.18rem;padding:.5rem .7rem;border:1px solid #D6E0E4;border-radius:6px;}
.cost-label {display:flex;justify-content:space-between;align-items:baseline;gap:.5rem;}
.cost-label b {font-variant-numeric:tabular-nums;white-space:nowrap;}
.cost-track {height:.45rem;position:relative;background:#E6EEF0;border-radius:3px;}
.cost-track::after {content:"";position:absolute;left:var(--zero);width:1px;height:100%;background:#49666D;}
.cost-track span {position:absolute;inset-block:0;border-radius:3px;background:#087F72;}
.cost-detail {font-size:.82rem;}
</style>"""
        '<section class="cost-compare" aria-label="Cost in today’s dollars by strategy">'
        + "".join(rows)
        + "</section>"
    )


def render(bundle):
    comparison = bundle.analysis["comparison"]
    policies = bundle.analysis["policies"]
    pricing_context(bundle)
    st.header("Which sourcing strategy costs least?")
    winner = next((p for p in policies if p["policy_id"] == comparison["winner"]), None)
    chosen = bundle.analysis["selected_policy_id"]
    if winner:
        st.subheader(policy_label(winner["policy_id"]))
        if bundle.run.demand_disappointment:
            st.write(
                "The lowest-cost strategy shown assumes the lower demand was known upfront. "
                f"The original plan keeps its fleet size after the demand shock ({policy_label(chosen)})."
            )
        cards = st.columns(3)
        cards[0].metric("Cost in today's dollars", compact_dollars(winner["pv_cost_usd"]))
        cards[1].metric("Upfront cash", compact_dollars(winner["upfront_usd"]))
        served = winner["service_fraction"]
        cards[2].metric("Workload served", f"{served:.0%}" if served is not None else "No demand")
        for warning in winner["warnings"]:
            st.warning(warning)
        rent = comparison["savings_vs_od_usd"][winner["policy_id"]]
        if rent is not None and rent > 0:
            st.caption(
                f"{markdown_dollars(rent)} less in today's dollars than renting all capacity."
            )
        alternatives = [
            p
            for p in policies
            if p["status"] == "conditional" and p["upfront_usd"] < winner["upfront_usd"]
        ]
        if alternatives:
            alternative = min(alternatives, key=lambda p: p["pv_cost_usd"])
            st.info(
                f"**Capital trade-off · {markdown_dollars(winner['upfront_usd'] - alternative['upfront_usd'])} "
                f"more upfront for {markdown_dollars(alternative['pv_cost_usd'] - winner['pv_cost_usd'])} "
                "in modeled savings**\n\n"
                f"Lowest-cost option with less upfront cash · {policy_label(alternative['policy_id'])}. "
                "Savings are measured in today's dollars over the modeled period."
            )
    else:
        st.warning("No strategy meets the service and cash requirements with the available inputs.")
    st.subheader("Compare the three approaches")
    st.caption(
        "Cost in today's dollars for the lowest-cost option in each group that meets workload and cash requirements."
    )
    cost_comparison(policies)
    st.caption(
        "Each modeled server contains eight GPUs. Results depend on assumed demand, hardware costs and available capacity."
    )
