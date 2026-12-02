"""Pricing context, methodology and explicitly requested audit downloads."""

from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
import streamlit as st

from compute_economics.catalog import build_catalog, query_catalog
from compute_economics.market import STALE, age
from compute_economics.reporting import EXCLUSIONS
from compute_economics.ui.common import markdown_dollars, policy_table
from compute_economics.ui.controls import publish
from compute_economics.ui.presentation import display_table, label, number_text
from compute_economics.ui.service import DATA, market_snapshot, select_market
from compute_economics.validation import read_table


@st.cache_data(show_spinner=False)
def public_catalog():
    with TemporaryDirectory(prefix="compute-ui-catalog-") as path:
        db = Path(path) / "catalog.duckdb"
        build_catalog(DATA, db)
        return {
            name: read_table(DATA, name)
            for name in ["sources", "offers", "benchmarks", "compatibility"]
        } | {
            "coverage": query_catalog(
                db,
                "evidence_coverage",
                {"region": "North America", "workload": "gpt-oss-120b-v6.1-offline"},
            )
        }


def pricing(bundle):
    run = bundle.run
    active = run.comparison_filters.get("market_price")
    latest = market_snapshot()
    source = latest[1] if latest else None
    try:
        failed = (DATA / "market/status").read_text().strip() == "failed"
    except OSError:
        failed = False
    if failed:
        st.warning(
            "The most recent recorded source check failed. The last verified observation is retained."
        )
    st.caption(
        "Use a historical or verified vendor rate, or enter a custom rental assumption under Compare Costs. "
        "Applying a published rate replaces the current rental price only."
    )
    if run.od_price_usd is None:
        st.write("**Active rental price** · Unavailable")
    else:
        st.write(f"**Active rental price** · \\${run.od_price_usd:,.2f} per eight-GPU server-hour")
    if active:
        receipt = market_snapshot(active)
        if receipt:
            checked = datetime.fromisoformat(receipt[1]["observed_at_utc"]).strftime("%B %d, %Y")
            st.caption(f"Active CoreWeave observation checked {checked}.")
            if age(receipt[1]) > STALE:
                st.warning("The active list price is older than 14 days.")
    if source:
        checked = datetime.fromisoformat(source["observed_at_utc"]).strftime("%B %d, %Y")
        st.write(
            f"**Most recent archived source check · {checked}**  \n"
            f"B200 {markdown_dollars(source['prices']['cw-b200-8'])} · B300 {markdown_dollars(source['prices']['cw-b300-8'])} "
            "per eight-GPU server-hour, on demand."
        )
        st.caption(
            "CoreWeave’s page leaves the region unspecified. Applying a rate uses it as a public list-price "
            "reference for this model. Actual region, contract terms and capacity require a quote."
        )
        if age(source) > STALE:
            st.warning(
                "The latest archived observation is older than 14 days. Confirm it with the vendor before using it."
            )
        st.markdown(
            f"[Provider list prices]({source['source']}) · [Refresh history](https://github.com/RithvikK26/ai-compute-economics/actions/workflows/market-refresh.yml)"
        )
    else:
        st.warning(
            "The verified pricing snapshot is unavailable. The frozen research snapshot remains accessible."
        )
    new, old = st.columns(2)
    if new.button("Apply latest verified list price", disabled=not source, width="stretch"):
        switch_price(bundle, latest=True)
    if old.button("Restore September research pricing", width="stretch"):
        switch_price(bundle, latest=False)


def switch_price(bundle, latest):
    try:
        publish(select_market(bundle.run, latest))
        st.rerun()
    except (ValueError, ArithmeticError, OSError) as exc:
        st.session_state["input_error"] = str(exc)


def exports(bundle):
    st.subheader("Reproduce this run")
    st.caption(
        "Downloads contain the last applied sourcing inputs and full-precision results, including the archived pricing snapshot ID when used."
    )
    if not st.toggle("Prepare audit downloads", key="prepare_downloads"):
        return
    with st.spinner("Preparing scenario, policy grid and ledgers…"):
        files = bundle.files
        archive = bundle.zip_bytes()
    for name, title, mime in (
        ("scenario.json", "Scenario inputs · JSON", "application/json"),
        ("monthly_ledger.csv", "Monthly ledger · CSV", "text/csv"),
        ("decision_memo.md", "Model-generated decision summary · Markdown", "text/markdown"),
        ("block_ledger.csv", "Capacity and billing · CSV", "text/csv"),
        ("decision_surface.csv", "Decision grid · CSV", "text/csv"),
        ("provenance.csv", "Sources and assumptions · CSV", "text/csv"),
    ):
        st.download_button(
            title, files[name], file_name=name, mime=mime, key=f"download:{name}", on_click="ignore"
        )
    st.download_button(
        "Complete audit · ZIP",
        archive,
        "compute-economics-run.zip",
        "application/zip",
        key="download:zip",
        on_click="ignore",
    )


def render(bundle):
    st.header("Data and assumptions")
    pricing(bundle)
    st.subheader("How to read the evidence")
    st.write(
        "Published prices and submitted benchmark results come from external sources. Demand, "
        "purchase cost, production throughput, useful life, residual value and financing terms are assumptions."
    )
    st.caption(
        "September 27, 2026 frozen benchmark and regional offer catalog. Missing prices remain unavailable."
    )
    with st.expander("Methodology and limitations"):
        st.write(EXCLUSIONS)
        st.write(
            "MLPerf is a standardized performance benchmark. The model scales each submitted system's measured "
            "throughput for production conditions and applies a separate availability allowance. "
            "Power usage effectiveness (PUE) converts IT energy use to total facility energy use."
        )
        st.markdown(
            "[Source code and methodology](https://github.com/RithvikK26/ai-compute-economics)"
        )
    if st.toggle("Show frozen catalog and technical evidence"):
        catalog = public_catalog()
        st.markdown("**Model inputs and subsequent edits**")
        display_table(
            pd.DataFrame(
                [
                    {
                        "Input": label(e.input_id),
                        "Value": number_text(e.value),
                        "Unit": e.unit,
                        "Source": e.source_url,
                        "Observed date": e.observed_at_utc.date().isoformat()
                        if e.observed_at_utc
                        else "—",
                        "Evidence": label(e.evidence_class),
                        "Artifact SHA-256": e.raw_artifact_sha256,
                    }
                    for e in bundle.run.evidence + bundle.run.override_history
                ]
            )
        )
        for name, entries in catalog.items():
            st.subheader(label(name))
            display_table(pd.DataFrame(entries))
        st.caption(f"Model {bundle.run.model_version} · schema {bundle.run.schema_version}")
    if st.toggle("Show complete policy comparison"):
        policy_table(bundle)
    exports(bundle)
    st.caption("Application release 2026.12.02.1 · model 0.1.0 · AI-assisted implementation")
