"""Provider parser, integrity safeguards, and reproducible UI pricing modes."""

from datetime import UTC, datetime, timedelta

import pytest

from compute_economics.market import (
    PRODUCTS,
    age,
    load_snapshot,
    observation,
    parse_prices,
    promote,
)
from compute_economics.ui.service import (
    candidate,
    compute_bytes,
    compute_preset,
    market_snapshot,
    select_market,
)


def row(product, name, value, count=8):
    return f"""<div class="table-grid"><div><h3 data-product="{product}">{name}</h3></div>
    <div class="table-v2-cell"><div>{count}</div></div>
    <span class="table-v2-price-cell">{value}</span><h3 data-product="{product}">{name}</h3>
    <span class="instance-price">On-Demand Price: <span class="item-value">{value}</span> / Hour</span>
    <div>{count}</div><div>GPU Count</div></div>"""


def page(second="$150.40", count=8, duplicate=False):
    labels = list(PRODUCTS.values())
    first = row(*labels[0], "$115.04", count)
    second = row(*labels[1], second)
    return (
        "<section><h2>GPU instances</h2>On-Demand Price (Per Hour)"
        + first
        + second
        + (first if duplicate else "")
        + "</section>"
    )


def test_parse_and_reject_changes():
    assert parse_prices(page()) == {"cw-b200-8": 115.04, "cw-b300-8": 150.4}
    for broken in [
        page("contact sales"),
        page("EUR 150.40"),
        page(count=4),
        page(duplicate=True),
        page().replace(" / Hour", " / GPU"),
        page().replace("GPU instances", "CPU instances"),
        page().replace("$115.04", "$119.00", 1),
    ]:
        with pytest.raises(ValueError):
            parse_prices(broken)


def test_archive_heartbeat_anomaly_and_rollback(tmp_path):
    now = datetime.now(UTC) - timedelta(days=10)
    raw = observation(parse_prices(page()), page().encode(), now)
    old = promote(tmp_path, raw)
    assert age(load_snapshot(tmp_path)[1]).days >= 9
    same = observation(raw["prices"], page().encode(), now + timedelta(days=2))
    assert promote(tmp_path, same) is None
    changed = observation(
        dict(raw["prices"], **{"cw-b300-8": 220.0}), b"changed", now + timedelta(days=3)
    )
    with pytest.raises(ValueError, match="over 25%"):
        promote(tmp_path, changed)
    assert load_snapshot(tmp_path)[0] == old
    new = promote(tmp_path, changed, approved_change=True)
    assert new != old
    assert load_snapshot(tmp_path, old)[1] == raw
    assert load_snapshot(tmp_path)[0] == new
    with pytest.raises(ValueError, match="newer"):
        promote(tmp_path, raw)


def test_verified_rate_is_stable_through_unrelated_edits_and_import():
    historical = compute_preset("Stable demand")
    latest = select_market(historical.run, latest=True)
    _, snapshot = market_snapshot()
    assert latest.run.od_price_usd == snapshot["prices"]["cw-b200-8"]
    assert latest.run.node_acquisition_usd == historical.run.node_acquisition_usd
    b300 = compute_bytes(
        candidate(latest.run, {"demand_multiplier": 1.1}, "cw-b300-8", latest.run.workload.model)
    )
    assert b300.run.od_price_usd == snapshot["prices"]["cw-b300-8"]
    assert b300.run.demand_multiplier == 1.1
    restored = compute_bytes(b300.files["scenario.json"])
    assert restored.run.comparison_filters == b300.run.comparison_filters
    assert restored.envelope["expected_output_sha256"] == b300.envelope["expected_output_sha256"]
    back = select_market(b300.run, latest=False)
    assert back.run.od_price_usd is None
    assert back.run.demand_multiplier == 1.1
