"""Application acceptance: real AppTest runs against the stable engine."""

import hashlib
import json
import socket
import zipfile
from dataclasses import replace
from io import BytesIO

import pytest
from streamlit.testing.v1 import AppTest

from compute_economics.reporting import apply_overrides, digest, load_run, render_memo, safe_text
from compute_economics.scenarios import decision_analysis
from compute_economics.schemas import RunInput
from compute_economics.ui.service import DATA, ROOT, candidate, compute_bytes


def app():
    result = AppTest.from_file(ROOT / "app.py", default_timeout=90).run()
    assert not result.exception
    return result


def input_by_label(at, kind, label):
    return next(x for x in getattr(at, kind) if x.label == label)


def click(at, label):
    input_by_label(at, "button", label).click().run(timeout=90)
    assert not at.exception
    return at


def all_text(at):
    return "\n".join(
        x.value
        for kind in ["markdown", "caption", "info", "warning", "error"]
        for x in getattr(at, kind)
    )


@pytest.mark.parametrize(
    "preset,scenario,winner,selected",
    [
        ("Stable demand", "stable_demand", "own:6", "own:6"),
        ("Demand disappointment", "demand_disappointment", "own:5", "own:6"),
        ("Delayed capacity", "delayed_capacity", "commit:7", "commit:7"),
    ],
)
def test_required_presets(preset, scenario, winner, selected):
    at = app()
    at.selectbox(key="preset").select(preset)
    click(at, "Load preset")
    bundle = at.session_state["completed"]
    assert bundle.run.scenario_id == scenario
    assert bundle.analysis["comparison"]["winner"] == winner
    assert bundle.analysis["selected_policy_id"] == selected
    assert len(at.metric) == 3
    if preset == "Demand disappointment":
        assert "keeps its fleet size" in all_text(at)


def test_all_five_views_and_evidence(monkeypatch):
    attempted = []

    def deny_network(*args, **kwargs):
        attempted.append(True)
        raise AssertionError("Offline app attempted a network connection")

    monkeypatch.setattr(socket.socket, "connect", deny_network)
    monkeypatch.setattr(socket.socket, "connect_ex", deny_network)
    monkeypatch.setattr(socket, "create_connection", deny_network)
    at = app()
    bundle = at.session_state["completed"]
    assert "_export" not in bundle.__dict__
    assert "detailed_analysis" not in bundle.__dict__
    assert any(m.label == "Upfront cash" and m.value == "$2.45M" for m in at.metric)
    for view in [
        "Overview",
        "Compare Costs",
        "Risk & Scenarios",
        "Credit & Financing",
        "Data & Methodology",
    ]:
        at.segmented_control(key="view").set_value(view).run(timeout=90)
        assert not at.exception
        assert not at.download_button
    assert not attempted
    assert "detailed_analysis" not in bundle.__dict__
    assert "_export" not in bundle.__dict__
    input_by_label(at, "toggle", "Show frozen catalog and technical evidence").set_value(True).run()
    assert any("Artifact SHA-256" in x.value.columns for x in at.dataframe)
    assert "99% of 83.13%" in str(bundle.run.workload.quality)


def test_frontier_spec_and_threshold_visibility():
    at = app()
    at.segmented_control(key="view").set_value("Risk & Scenarios").run()
    assert "Nearby change" in all_text(at)
    assert len(at.get("plotly_chart")) >= 2
    input_by_label(at, "toggle", "Calculate full demand and hardware-cost grid").set_value(
        True
    ).run()
    fig = json.loads(at.get("plotly_chart")[-1].proto.spec)
    heatmap = fig["data"][0]
    assert heatmap["type"] == "heatmap"
    assert len(at.session_state["completed"].detailed_analysis["surface"]) == 400
    assert fig["data"][1]["name"] == "Active inputs"


def test_invalid_edit_keeps_previous_result_and_downloads():
    at = app()
    before = at.session_state["completed"]
    old_hash = before.envelope["run_hash"]
    input_by_label(at, "number_input", "Baseline throughput transfer (0–1)").set_value(1.2)
    # A widget rerun alone cannot calculate or replace exports.
    at.run()
    assert at.session_state["completed"].envelope["run_hash"] == old_hash
    click(at, "Update results")
    assert any("Benchmark-to-production transfer factor" in e.value for e in at.error)
    assert at.session_state["completed"].envelope["run_hash"] == old_hash
    assert at.session_state["completed"].files["scenario.json"] == before.files["scenario.json"]
    input_by_label(at, "number_input", "Baseline throughput transfer (0–1)").set_value(0.65)
    click(at, "Update results")
    assert not at.error and at.session_state["completed"].envelope["run_hash"] != old_hash


def test_missing_b300_price_has_no_fallback():
    at = app()
    input_by_label(at, "selectbox", "Configuration").select("cw-b300-8")
    click(at, "Update results")
    bundle = at.session_state["completed"]
    assert bundle.run.od_price_usd is None
    assert bundle.run.workload.performance_tokens_s == 112840.0
    assert bundle.analysis["comparison"]["winner"] is None
    assert all(
        p["status"] == "unavailable" and p["pv_cost_usd"] is None
        for p in bundle.analysis["policies"]
    )
    assert "No strategy meets the service" in all_text(at)
    assert not at.download_button
    at.segmented_control(key="view").set_value("Compare Costs").run()
    assert not at.exception
    assert "Monthly costs are unavailable" in all_text(at)
    at.segmented_control(key="view").set_value("Risk & Scenarios").run()
    assert not at.exception
    assert "Risk comparisons need a feasible starting strategy" in all_text(at)


def test_infeasible_owned_capacity_is_visible():
    at = app()
    at.selectbox(key="preset").select("Delayed capacity")
    click(at, "Load preset")
    at.segmented_control(key="view").set_value("Risk & Scenarios").run()
    at.selectbox(key="capacity_policy").select("own:6").run()
    assert not at.exception
    assert any(
        m.label == "Workload demand not served" and float(m.value.removesuffix("%")) > 0
        for m in at.metric
    )
    chart = json.loads(at.get("plotly_chart")[0].proto.spec)
    assert any(t["name"] == "Unmet demand" and t["type"] == "scatter" for t in chart["data"])


def test_economic_controls_validate_without_erasing_result():
    at = app()
    at.segmented_control(key="view").set_value("Compare Costs").run()
    before = at.session_state["completed"].envelope["run_hash"]
    input_by_label(at, "number_input", "Whole-node idle power (kW)").set_value(12.0)
    click(at, "Apply economic assumptions")
    assert "idle exceeds load" in all_text(at)
    assert at.session_state["completed"].envelope["run_hash"] == before
    input_by_label(at, "number_input", "Whole-node idle power (kW)").set_value(2.0)
    input_by_label(at, "text_input", "Complete owned node (USD)").set_value("450000")
    click(at, "Apply economic assumptions")
    assert at.session_state["completed"].run.node_acquisition_usd == 450000.0
    assert any(
        "node_acquisition_usd" in e.parent_input_ids
        for e in at.session_state["completed"].run.override_history
    )


def test_download_import_roundtrip_and_bytes(tmp_path):
    at = app()
    at.segmented_control(key="view").set_value("Data & Methodology").run()
    input_by_label(at, "toggle", "Prepare audit downloads").set_value(True).run()
    bundle = at.session_state["completed"]
    assert len(at.download_button) == 7 and all(d.proto.url for d in at.download_button)
    at.download_button(key="download:scenario.json").click().run()
    assert (
        not at.exception
        and at.session_state["completed"].envelope["run_hash"] == bundle.envelope["run_hash"]
    )
    with zipfile.ZipFile(BytesIO(bundle.zip_bytes())) as z:
        assert set(z.namelist()) == set(bundle.files)
        assert z.read("decision_memo.md") == bundle.files["decision_memo.md"]
    path = tmp_path / "scenario.json"
    path.write_bytes(bundle.files["scenario.json"])
    restored, envelope = load_run(path, DATA)
    assert digest(restored.model_dump(mode="json")) == envelope["run_hash"]
    at.file_uploader(key="scenario_upload").set_value(
        ("scenario.json", bundle.files["scenario.json"], "application/json")
    )
    click(at, "Import and run")
    assert (
        at.session_state["completed"].envelope["expected_output_sha256"]
        == bundle.envelope["expected_output_sha256"]
    )
    assert (
        at.session_state["completed"].files["monthly_ledger.csv"]
        == bundle.files["monthly_ledger.csv"]
    )


def test_bad_import_and_missing_file_keep_last_run():
    at = app()
    before = at.session_state["completed"].envelope["run_hash"]
    click(at, "Import and run")
    assert "Select a scenario JSON" in all_text(at)
    at.file_uploader(key="scenario_upload").set_value(
        ("bad.json", b'{"schema_version":"bogus"}', "application/json")
    )
    click(at, "Import and run")
    assert at.error and at.session_state["completed"].envelope["run_hash"] == before


def test_two_sessions_are_isolated():
    first = app()
    second = app()
    initial = second.session_state["completed"].envelope["run_hash"]
    assert first.session_state["completed"] is not second.session_state["completed"]
    input_by_label(first, "number_input", "Expected demand (× base case)").set_value(0.5)
    click(first, "Update results")
    assert first.session_state["completed"].run.demand_multiplier == 0.5
    assert second.session_state["completed"].run.demand_multiplier == 1.0
    second.run()
    assert second.session_state["completed"].envelope["run_hash"] == initial
    assert (
        first.session_state["completed"].files["scenario.json"]
        != second.session_state["completed"].files["scenario.json"]
    )


def test_import_size_rejected_before_computation():
    with pytest.raises(ValueError, match="1 MB"):
        compute_bytes(b" " * 1_000_001)


def test_edit_retains_user_measurement_and_labels_it():
    base, _ = load_run(ROOT / "scenarios/stable_demand.json", DATA)
    workload = base.workload.model_copy(
        update={"measurement_kind": "user_measurement", "performance_tokens_s": 55000.0}
    )
    base = base.model_copy(update={"workload": workload, "max_fleet_nodes": 1})
    edited = RunInput.model_validate_json(
        candidate(base, {"discount_rate_fraction": 0.12}, base.configuration_id, workload.model)
    )
    assert edited.workload == workload
    memo = render_memo(edited, decision_analysis(edited, include_surface=False))
    assert "User-supplied measurement: 55000.0 output tokens/s" in memo
    assert "Published reference: 55000.0" not in memo


def test_b300_reuses_provenance_for_an_unchanged_price():
    base, _ = load_run(ROOT / "scenarios/stable_demand.json", DATA)
    config = "cw-b300-8"
    priced = RunInput.model_validate_json(
        candidate(base, {"od_price_usd": 75.0}, config, base.workload.model, "Scenario quote")
    )
    edited = RunInput.model_validate_json(
        candidate(priced, {"demand_multiplier": 0.6}, config, priced.workload.model)
    )
    assert edited.override_history == priced.override_history
    assert edited.od_price_usd == 75.0
    assert apply_overrides(edited).override_history[:1] == edited.override_history
    assert not any(
        e.parent_input_ids in (["od_price_usd"], ["performance_tokens_s"])
        for e in apply_overrides(edited).override_history
    )
    with pytest.raises(ValueError, match="provide a rationale"):
        candidate(priced, {"od_price_usd": 80.0}, config, priced.workload.model)


def test_ui_has_not_changed_frozen_engine_or_source_data():
    # Lock exact pre-UI source bytes, not a comparison against newly generated values.
    frozen = json.loads((ROOT / "tests/fixtures/pre_ui_integrity.json").read_text())
    approved = json.loads(
        (ROOT / "tests/fixtures/deterministic_reduction_integrity.json").read_text()
    )
    assert approved["file"] == "src/compute_economics/economics.py"
    assert frozen[approved["file"]] == approved["original_sha256"]
    # The approved scalar-power correction changes only these two implementation files.
    # Keep the original fixture hashes and every other exact-byte guard intact.
    power_changes = {
        "src/compute_economics/economics.py": (
            "4da12631c7eee084a0ed2271e82f3505244aef88572a931d60f2a7024820e89c",
            "db9e17f0414877e024cdf1ffd37eba4bfee713296cd48e845aa8d2ba23adef99",
        ),
        "src/compute_economics/workload.py": (
            "8385082326db66de9b919288e8ac5d48f4c913e0ed9bcb045061f3d20849cfd1",
            "674d0410e55282fc6422cebfedff34df3b9caef3a1a26e8c7d322fc025bcc624",
        ),
    }
    # Review fixes preserve every other engine and source artifact byte-for-byte.
    review_changes = {
        "src/compute_economics/economics.py": "5578796d7d915db0dfb7a654fcf4f8f7313d21ccffdcda78c1b9ee363305213c",
        "src/compute_economics/scenarios.py": "51685ce6f739d7ca2dafd59d4aa28607e098ae8378838c1712ac129ef763c282",
        "src/compute_economics/reporting.py": "5bdd644702402fc36b9222e43e997b4abb14935970f2ddac4d44b8d6c4692cfc",
    }
    for name, expected in frozen.items():
        if name == approved["file"]:
            expected = approved["approved_sha256"]
        if name in power_changes:
            previous, current = power_changes[name]
            assert expected == previous, name
            expected = current
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == review_changes.get(
            name, expected
        ), name


def test_imported_scenario_name_is_escaped_in_display():
    at = app()
    label = "![scenario](https://example.invalid/image.png) <b>name</b>"
    bundle = at.session_state["completed"]
    at.session_state["completed"] = replace(
        bundle, run=bundle.run.model_copy(update={"scenario_id": label})
    )
    at.run()
    assert not at.exception
    assert any(safe_text(label) in caption.value for caption in at.caption)
    assert label not in all_text(at)


def test_display_tables_preserve_values_and_explain_units(monkeypatch):
    from copy import deepcopy

    import pandas as pd

    from compute_economics.ui.presentation import display_table

    rows = [
        {
            "bracket": [0.9500000000000001, 1.0],
            "from": "own:1",
            "to": "own:2",
            "fixed_policy_utilization_bracket": [0.8174880792235923, 0.85],
        }
    ]
    before = deepcopy(rows)
    captured = []
    monkeypatch.setattr(
        "compute_economics.ui.presentation.st.dataframe",
        lambda frame, **kwargs: captured.append(frame),
    )
    display_table(pd.DataFrame(rows), axis="demand")
    assert rows == before
    shown = captured[0].iloc[0]
    assert shown["Fixed-capacity utilization"] == "81.7%–85.0%"
    assert shown["Tested interval"] == "0.95–1×"
    assert shown["Preferred policy before"] == "Own 1 GPU server and rent extra capacity as needed"
    assert "0000000001" not in captured[0].to_string()


def test_public_copy_and_display_do_not_change_export_contract():
    at = app()
    bundle = at.session_state["completed"]
    original = dict(bundle.files)
    assert at.title[0].value == "AI Compute Economics"
    assert at.selectbox(key="preset").label == "Scenario preset"
    assert at.file_uploader(key="scenario_upload").proto.max_upload_size_mb == 1
    assert bundle.envelope["run_hash"][:12] not in all_text(at)
    assert "Capital trade-off" in all_text(at)
    assert "September 27, 2026" in all_text(at)
    assert all("_" not in str(c) for table in at.dataframe for c in table.value.columns)
    for view in ["Compare Costs", "Risk & Scenarios", "Data & Methodology"]:
        at.segmented_control(key="view").set_value(view).run(timeout=90)
        assert not at.exception
        assert at.session_state["completed"].files == original


def test_overview_prices_only_change_rental_input_and_update_cost_bars():
    from compute_economics.ui.common import best_by_family, compact_dollars
    from compute_economics.ui.service import market_snapshot

    def chart(at):
        return next(h.proto.body for h in at.get("html") if 'class="cost-compare"' in h.proto.body)

    def assert_costs(at):
        bundle = at.session_state["completed"]
        for _, row in best_by_family(bundle.analysis["policies"]):
            assert row["status"] == "conditional"
            assert compact_dollars(row["pv_cost_usd"]) in chart(at)
        return bundle

    at = app()
    historical = assert_costs(at)
    historical_chart = chart(at)
    snapshot, observation = market_snapshot()
    click(at, "Use latest verified rental price")
    updated = assert_costs(at)
    assert chart(at) != historical_chart
    assert updated.run.od_price_usd == observation["prices"][historical.run.configuration_id]
    assert updated.run.comparison_filters["market_price"] == snapshot
    provenance_and_price = {"od_price_usd", "comparison_filters", "override_history"}
    assert updated.run.model_dump(exclude=provenance_and_price) == historical.run.model_dump(
        exclude=provenance_and_price
    )
    click(at, "Restore September research pricing")
    assert chart(at) == historical_chart
    assert at.session_state["completed"].envelope["run_hash"] == historical.envelope["run_hash"]


def test_overview_cost_chart_uses_feasible_costs_only(monkeypatch):
    from compute_economics.ui.decision import cost_comparison

    def policy(family, status, cost, servers):
        return dict(family=family, policy_id=f"{family}:{servers}", status=status, pv_cost_usd=cost)

    captured = []
    monkeypatch.setattr("compute_economics.ui.decision.st.html", captured.append)
    cost_comparison(
        [
            policy("on_demand", "conditional", 40_000, 0),
            policy("commit", "ineligible", 20_000, 1),
            policy("own", "ineligible", -60_000, 1),
            policy("own", "conditional", -40_000, 2),
        ]
    )
    (chart,) = captured
    assert chart.count('class="cost-track"') == 2
    assert "-$40K" in chart and "--zero:50.0000%" in chart
    assert "Does not meet workload or cash requirements" in chart
    assert "$20K" not in chart and "-$60K" not in chart
