"""Focused borrower cash-flow and collateral analysis."""

import plotly.graph_objects as go
import streamlit as st

from compute_economics.credit import Financing, loan_case
from compute_economics.schemas import Policy
from compute_economics.ui.charts import finish, policy_label
from compute_economics.ui.common import compact_dollars, markdown_dollars, show_chart


def multiple(value):
    return "—" if value is None else f"{value:.2f}×"


@st.fragment
def render(bundle):
    st.header("How much debt could this fleet support?")
    st.caption(
        "Illustrative financing for an owned fleet. Coverage divides monthly cash available "
        "for debt service by scheduled interest and principal."
    )
    owned = sorted(
        (
            p
            for p in bundle.analysis["policies"]
            if p["family"] == "own" and p["pv_cost_usd"] is not None
        ),
        key=lambda p: (p["status"] != "conditional", p["pv_cost_usd"]),
    )
    if not owned:
        st.info("Add usable acquisition, rental and performance assumptions to evaluate debt.")
        return
    summary = st.container()
    max_term = min(bundle.run.horizon_months, 120)
    key = "financing:" + str(st.session_state.get("revision", 0))
    saved = st.session_state.get(key)
    defaults = (
        saved[0] if saved else Financing(maturity=min(36, max_term), shock_month=min(7, max_term))
    )
    with st.form(f"{key}:inputs"):
        ids = [p["policy_id"] for p in owned]
        fields = st.columns(3)
        policy_id = fields[0].selectbox(
            "Owned fleet", ids, index=ids.index(saved[2]) if saved else 0, format_func=policy_label
        )
        debt = fields[1].number_input(
            "Loan amount ($)", min_value=0.0, value=defaults.loan, step=50_000.0, format="%.0f"
        )
        price = fields[2].number_input(
            "Customer price ($ per equivalent server-hour)",
            min_value=0.0,
            value=defaults.selling_price,
            step=1.0,
        )
        with st.expander("Loan terms, operating assumptions and downside"):
            terms = st.columns(3)
            coupon = terms[0].number_input(
                "Annual interest (%)", 0.0, 100.0, defaults.annual_coupon * 100
            )
            maturity = terms[1].number_input("Maturity (months)", 1, max_term, defaults.maturity)
            amortization = terms[2].number_input(
                "Amortization (months)", 1, 120, defaults.amortization
            )
            overhead = terms[0].number_input("Monthly overhead ($)", 0.0, value=defaults.overhead)
            target = terms[1].number_input(
                "Minimum coverage (×)", 0.01, 10.0, defaults.target_coverage
            )
            shock_month = terms[2].number_input(
                "Shock begins (month)", 1, max_term, defaults.shock_month
            )
            demand_cut = terms[0].number_input(
                "Demand loss (%)", 0.0, 100.0, defaults.demand_cut * 100
            )
            price_cut = terms[1].number_input(
                "Customer price cut (%)", 0.0, 100.0, defaults.price_cut * 100
            )
            liquidation = terms[2].number_input(
                "Gross liquidation (% of equipment cost)",
                0.0,
                100.0,
                defaults.liquidation_share * 100,
            )
            friction = terms[2].number_input(
                "Liquidation costs (% of gross proceeds)",
                0.0,
                100.0,
                defaults.liquidation_cost * 100,
            )
        submitted = st.form_submit_button("Update financing", type="primary")
    if submitted or key not in st.session_state:
        try:
            financing = Financing(
                selling_price=price,
                overhead=overhead,
                loan=debt,
                annual_coupon=coupon / 100,
                amortization=amortization,
                maturity=maturity,
                target_coverage=target,
                demand_cut=demand_cut / 100,
                price_cut=price_cut / 100,
                shock_month=shock_month,
                liquidation_share=liquidation / 100,
                liquidation_cost=friction / 100,
            )
            policy = Policy(family="own", nodes=int(policy_id.split(":")[1]))
            cases = {
                "Base case": loan_case(bundle.run, policy, financing),
                "Lower demand": loan_case(
                    bundle.run, policy, financing, demand_cut=financing.demand_cut
                ),
                "Lower demand and price": loan_case(
                    bundle.run,
                    policy,
                    financing,
                    demand_cut=financing.demand_cut,
                    price_cut=financing.price_cut,
                ),
            }
            st.session_state[key] = (financing, cases, policy_id)
        except (ValueError, ArithmeticError) as exc:
            st.error(str(exc))
    if key not in st.session_state:
        return
    financing, cases, _ = st.session_state[key]
    downside = cases["Lower demand and price"]
    with summary:
        cards = st.columns(3)
        cards[0].metric("Base minimum coverage", multiple(cases["Base case"]["minimum"]))
        cards[1].metric("Downside minimum coverage", multiple(downside["minimum"]))
        cards[2].metric("Debt supported by downside cash", compact_dollars(downside["max_loan"]))
        if downside["minimum"] is not None and downside["minimum"] < 1:
            st.warning(
                "At least one downside month cannot pay all scheduled principal and interest."
            )
        elif downside["minimum"] is None:
            st.info(
                "Coverage is undefined with zero scheduled debt service. Debt sizing still uses the cash flows."
            )
        st.caption(
            f"Debt sizing requires {financing.target_coverage:.2f}× in every paying month and includes any maturity balloon. "
            "Unserved work earns zero revenue. The model assumes same-month collections, pre-tax cash flow and no refinancing."
        )
        if downside["service_fraction"] is not None and downside["service_fraction"] < 1 - 1e-9:
            st.info(
                f"The selected fleet serves {downside['service_fraction']:.1%} of downside workload."
            )
    figure = go.Figure()
    for (name, case), color in zip(cases.items(), ["#087F72", "#41658A", "#A95831"], strict=True):
        figure.add_scatter(
            x=[r["month"] for r in case["rows"]],
            y=[r["dscr"] for r in case["rows"]],
            name=name,
            line={"color": color},
        )
    figure.add_hline(y=1.0, line_dash="dot", line_color="#687681")
    show_chart(
        finish(figure, "Monthly repayment coverage", "Project month", "Cash / debt payment", 340),
        "credit_dscr",
    )
    st.subheader("Equipment resale and remaining loan balance")
    ltv = downside["ltv"]
    st.write(
        f"Initial loan to equipment cost **{ltv:.0%}**."
        if ltv is not None
        else "Initial loan to equipment cost is undefined with zero equipment cost."
    )
    st.write(
        f"Illustrative net liquidation **{markdown_dollars(downside['net_collateral'])}** against "
        f"**{markdown_dollars(downside['balance_at_12'])}** scheduled principal after "
        f"month {min(12, financing.maturity)}. Coverage **{multiple(downside['collateral_coverage'])}**."
    )
    st.caption(
        "Equipment proceeds are separate from debt sizing. Actual recovery depends on liens, timing, enforcement, access and realizable resale."
    )
    st.write(
        "For a real transaction, verify customer minimum payments, termination and assignment rights, "
        "counterparty concentration, cash reserves and an independent net liquidation appraisal. Align repayment "
        "with the contract term and economic life of the equipment."
    )
    if st.toggle("Show monthly cash flows and annual coverage"):
        st.dataframe(
            [
                {
                    "Case": name,
                    "Year": row["year"],
                    "Cash available": compact_dollars(row["cash"]),
                    "Debt service": compact_dollars(row["service"]),
                    "Coverage": multiple(row["dscr"]),
                }
                for name, case in cases.items()
                for row in case["annual"]
            ],
            hide_index=True,
        )
        st.dataframe(
            [
                {
                    "Month": row["month"],
                    "Revenue": round(row["revenue"], 2),
                    "Cash available": round(row["cash"], 2),
                    "Interest": round(row["interest"], 2),
                    "Principal": round(row["principal"], 2),
                    "Debt service": round(row["service"], 2),
                    "Balance": round(row["balance"], 2),
                    "Coverage": multiple(row["dscr"]),
                }
                for row in downside["rows"]
            ],
            hide_index=True,
        )
