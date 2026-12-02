"""Independent historical oracles and credit edge cases."""

import pytest
from conftest import changed

from compute_economics.credit import Financing, debt_schedule, loan_case
from compute_economics.schemas import Policy

OWN = Policy(family="own", nodes=6)


@pytest.mark.parametrize(
    "demand,price,min_monthly,year_one,maximum",
    [
        (0.0, 0.0, 1.311737943, 1.458472485, 1511122.11),
        (0.5, 0.0, 0.957684279, 1.217493165, 1103252.29),
        (0.5, 0.2, 0.717832359, 1.094442701, 826942.88),
    ],
)
def test_independent_credit_oracle(run, demand, price, min_monthly, year_one, maximum):
    result = loan_case(run, OWN, Financing(), demand_cut=demand, price_cut=price)
    assert result["minimum"] == pytest.approx(min_monthly)
    assert result["annual"][0]["dscr"] == pytest.approx(year_one)
    assert result["max_loan"] == pytest.approx(maximum, abs=0.01)
    assert result["net_collateral"] == 384_000
    assert result["balance_at_12"] == 960_000
    assert result["collateral_coverage"] == 0.4


def test_balloon_and_zero_debt(run):
    terms = Financing(maturity=12, amortization=24, annual_coupon=0.12)
    schedule = debt_schedule(1200, terms)
    assert schedule[0]["interest"] == 12
    assert schedule[0]["principal"] == 50
    assert schedule[-1]["principal"] == 650
    assert sum(row["principal"] for row in schedule) == 1200
    assert schedule[-1]["balance"] == 0
    cash_negative = loan_case(changed(run, demand_multiplier=0.0), OWN, Financing(loan=0.0))
    assert cash_negative["minimum"] is None
    assert cash_negative["max_loan"] == 0
    assert cash_negative["rows"][0]["cash"] < 0
    assert cash_negative["collateral_coverage"] is None


def test_no_liquidation_cash_in_dscr(run):
    first = loan_case(run, OWN, Financing())
    changed_exit = loan_case(
        changed(run, residual_usd=500_000.0, exit_usd=50_000.0), OWN, Financing()
    )
    assert changed_exit["rows"][-1]["cash"] == pytest.approx(first["rows"][-1]["cash"])


def test_short_horizon_rejects_longer_loan(run):
    with pytest.raises(ValueError, match="model horizon"):
        loan_case(changed(run, horizon_months=12), OWN, Financing())
