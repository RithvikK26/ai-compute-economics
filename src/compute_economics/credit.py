"""Illustrative borrower cash flow. Procurement evaluation remains unlevered."""

from dataclasses import replace
from math import fsum

from pydantic import model_validator

from compute_economics.economics import evaluate_policy
from compute_economics.schemas import Nonnegative, Policy, RunInput, Share, StrictModel
from compute_economics.workload import build_demand


class Financing(StrictModel):
    selling_price: Nonnegative = 30.0
    overhead: Nonnegative = 5000.0
    loan: Nonnegative = 1_440_000.0
    annual_coupon: Share = 0.10
    amortization: int = 36
    maturity: int = 36
    target_coverage: Nonnegative = 1.25
    demand_cut: Share = 0.50
    price_cut: Share = 0.20
    shock_month: int = 7
    liquidation_share: Share = 0.20
    liquidation_cost: Share = 0.20

    @model_validator(mode="after")
    def terms(self):
        if not 1 <= self.maturity <= self.amortization <= 120:
            raise ValueError("Maturity must be within the amortization period, up to 120 months.")
        if not 1 <= self.shock_month <= 120 or self.target_coverage <= 0:
            raise ValueError("Shock month and required coverage must be positive.")
        return self


def coverage(cash, payment):
    return cash / payment if payment > 0 else None


def debt_schedule(loan: float, terms: Financing) -> list[dict]:
    rows = []
    monthly_principal = loan / terms.amortization
    for month in range(1, terms.maturity + 1):
        opening = loan - (month - 1) * monthly_principal
        principal = opening if month == terms.maturity else monthly_principal
        interest = opening * terms.annual_coupon / 12
        rows.append(
            {
                "interest": interest,
                "principal": principal,
                "service": principal + interest,
                "balance": max(0.0, opening - principal),
            }
        )
    return rows


def loan_case(
    run: RunInput, policy: Policy, terms: Financing, *, demand_cut: float = 0, price_cut: float = 0
) -> dict:
    if terms.maturity > run.horizon_months or policy.family != "own":
        raise ValueError("Credit requires owned equipment and a loan within the model horizon.")
    demand = build_demand(run)
    if demand_cut:
        demand = replace(
            demand, tokens=demand.tokens * (1 - demand_cut * (demand.period >= terms.shock_month))
        )
    op = evaluate_policy(run, policy, demand)
    if not op.monthly_ledger or run.workload.performance_tokens_s is None:
        raise ValueError("The owned fleet needs usable performance and cost assumptions.")
    node_hour = 3600 * run.workload.performance_tokens_s * run.transfer_fraction
    units = debt_schedule(1.0, terms)
    loan = debt_schedule(terms.loan, terms)
    rows = []
    for op_month in op.monthly_ledger[1:]:
        month = op_month["period"]
        price = terms.selling_price * (1 - price_cut if month >= terms.shock_month else 1)
        sales = price * op_month["delivered_tokens"] / node_hour
        operating = (
            op_month["cash_usd"]
            - op_month.get("exit_usd", 0)
            - op_month.get("residual_usd", 0)
            + terms.overhead
        )
        cash = sales - operating
        debt = loan[month - 1] if month <= terms.maturity else dict.fromkeys(loan[0], 0.0)
        rows.append(
            {
                "month": month,
                "revenue": sales,
                "operating": operating,
                "cash": cash,
                "dscr": coverage(cash, debt["service"]),
                **debt,
            }
        )
    ratios = [x["dscr"] for x in rows if x["dscr"] is not None]
    annual = []
    for offset in range(0, len(rows), 12):
        window = rows[offset : offset + 12]
        cash = fsum(x["cash"] for x in window)
        service = fsum(x["service"] for x in window)
        annual.append(
            {
                "year": offset // 12 + 1,
                "cash": cash,
                "service": service,
                "dscr": coverage(cash, service),
            }
        )
    cap = max(
        0.0,
        min(
            row["cash"] / (unit["service"] * terms.target_coverage)
            for row, unit in zip(rows[: terms.maturity], units, strict=True)
        ),
    )
    equipment = run.node_acquisition_usd * policy.nodes
    net_collateral = equipment * terms.liquidation_share * (1 - terms.liquidation_cost)
    balance_at_12 = rows[min(12, terms.maturity) - 1]["balance"]
    return {
        "rows": rows,
        "annual": annual,
        "minimum": min(ratios, default=None),
        "max_loan": cap,
        "ltv": coverage(terms.loan, equipment),
        "net_collateral": net_collateral,
        "balance_at_12": balance_at_12,
        "collateral_coverage": coverage(net_collateral, balance_at_12),
        "service_fraction": op.service_fraction,
    }
