"""Session-owned UI adapter around the stable engine and export contract."""

import json
import tempfile
import zipfile
from dataclasses import dataclass
from functools import cached_property
from io import BytesIO
from pathlib import Path

import pandas as pd

from compute_economics.economics import evaluate_policy
from compute_economics.market import load_snapshot
from compute_economics.reporting import MAX_JSON_BYTES, digest, export_run, load_run
from compute_economics.scenarios import decision_analysis
from compute_economics.schemas import Evidence, Policy, RunInput
from compute_economics.workload import build_demand

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data"
PRESETS = {
    "Stable demand": "stable_demand",
    "Demand disappointment": "demand_disappointment",
    "Delayed capacity": "delayed_capacity",
}


@dataclass(frozen=True)
class ViewRun:
    run: RunInput
    analysis: dict

    @cached_property
    def risk(self):
        return decision_analysis(self.run, include_surface=False)

    @cached_property
    def detailed_analysis(self):
        return decision_analysis(self.run)

    @cached_property
    def _export(self):
        with tempfile.TemporaryDirectory(prefix="compute-export-") as directory:
            output = Path(directory)
            envelope, _ = export_run(self.run, output, analysis=self.detailed_analysis)
            files = {p.name: p.read_bytes() for p in output.iterdir() if p.is_file()}
        if receipt := self.run.comparison_filters.get("market_price"):
            snapshot_id, observed = load_snapshot(DATA / "market", receipt)
            files["market_observation.json"] = json.dumps(
                {"id": snapshot_id, **observed}, indent=2, sort_keys=True
            ).encode()
        return envelope, files

    @property
    def envelope(self):
        return self._export[0]

    @property
    def files(self):
        return self._export[1]

    @cached_property
    def _ledgers(self):
        return {}

    def ledger(self, policy_id):
        if policy_id not in self._ledgers:
            family, count = policy_id.split(":")
            self._ledgers[policy_id] = evaluate_policy(
                self.run, Policy(family=family, nodes=int(count)), build_demand(self.run)
            )
        return self._ledgers[policy_id]

    def table(self, filename):
        payload = self.files[filename]
        return pd.read_csv(BytesIO(payload)) if payload.strip() else pd.DataFrame()

    @cached_property
    def archive(self):
        buffer = BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, data in self.files.items():
                archive.writestr(name, data)
        return buffer.getvalue()

    def zip_bytes(self):
        return self.archive


def compute_bytes(payload: bytes) -> ViewRun:
    if len(payload) > MAX_JSON_BYTES:
        raise ValueError("Scenario exceeds the 1 MB import limit.")
    with tempfile.TemporaryDirectory(prefix="compute-ui-") as directory:
        path = Path(directory) / "input.json"
        path.write_bytes(payload)
        run, prior = load_run(path, DATA)
    blocks = run.horizon_months * len(run.block_fractions)
    if blocks > 1440 or blocks * run.max_fleet_nodes > 48000:
        raise ValueError(
            "This public app limits the combined size of the workload and fleet search."
        )
    bundle = ViewRun(run, decision_analysis(run, headline_only=True))
    if prior:
        if digest(bundle.detailed_analysis) != prior["expected_output_sha256"]:
            raise ValueError("Reproduction failed: output hash mismatch")
    return bundle


def compute_preset(name):
    if name == "Strong demand":
        base = compute_preset("Stable demand").run
        return compute_bytes(
            candidate(
                base,
                {"demand_multiplier": 1.5, "scenario_id": "strong_demand"},
                base.configuration_id,
                base.workload.model,
            )
        )
    return compute_bytes((ROOT / "scenarios" / f"{PRESETS[name]}.json").read_bytes())


def market_snapshot(oid=None):
    try:
        return load_snapshot(DATA / "market", oid)
    except (OSError, KeyError, TypeError, ValueError):
        return None


def select_market(base: RunInput, latest: bool):
    filters = dict(base.comparison_filters)
    if latest:
        market = market_snapshot()
        if market is None:
            raise ValueError("A verified list-price snapshot is unavailable.")
        filters["market_price"], observation = market
        price = observation["prices"][base.configuration_id]
    else:
        filters.pop("market_price", None)
        price = (
            next(e.value for e in base.evidence if e.input_id == "od_price_usd")
            if base.configuration_id == "cw-b200-8"
            else None
        )
    raw = base.model_dump(mode="json")
    raw.update(od_price_usd=price, comparison_filters=filters)
    return compute_bytes(json.dumps(raw, allow_nan=False).encode())


def b300_price_rationale(run: RunInput) -> str:
    if run.configuration_id != "cw-b300-8" or run.od_price_usd is None:
        return ""
    return next(
        (
            evidence.rationale
            for evidence in reversed(run.override_history)
            if "offer:cw-b300-8-na-od" in evidence.parent_input_ids
            and evidence.value == run.od_price_usd
        ),
        "",
    )


def candidate(
    base: RunInput, updates: dict, configuration: str, model: str, price_reason: str = ""
) -> bytes:
    raw = base.model_dump(mode="json")
    raw.update(updates)
    if configuration != base.configuration_id or model != base.workload.model:
        family = "b200" if configuration == "cw-b200-8" else "b300"
        anchor = next(
            (
                r
                for r in base.benchmark_references
                if r.model == model and r.benchmark_id.startswith(family + "-")
            ),
            None,
        )
        if anchor is None:
            raise ValueError("This imported scenario has no benchmark reference for the selection.")
        raw["workload"] = anchor.model_dump(mode="json")
    raw["configuration_id"] = configuration
    receipt = base.comparison_filters.get("market_price")
    if receipt and "od_price_usd" not in updates and configuration != base.configuration_id:
        market = market_snapshot(receipt)
        if market is None:
            raise ValueError("The selected pricing observation is unavailable.")
        raw["od_price_usd"] = market[1]["prices"][configuration]
    if receipt and (
        "od_price_usd" not in updates
        or (configuration == base.configuration_id and updates["od_price_usd"] == base.od_price_usd)
    ):
        return json.dumps(raw, allow_nan=False).encode()
    if receipt:
        raw["comparison_filters"].pop("market_price")
    # Never carry B200 pricing into a B300 selection. A price is explicit and requires rationale.
    if configuration == "cw-b300-8" and raw["od_price_usd"] is not None:
        if raw["od_price_usd"] == base.od_price_usd:
            existing_reason = b300_price_rationale(base)
            if existing_reason and price_reason.strip() in ("", existing_reason.strip()):
                return json.dumps(raw, allow_nan=False).encode()
        if not price_reason.strip():
            raise ValueError(
                "B300 price: provide a rationale for this assumed offer, or leave its price unavailable."
            )
        parent = next(e for e in base.evidence if e.input_id == "od_price_usd")
        override = Evidence.model_validate(
            dict(
                parent.model_dump(),
                input_id="ui:b300-price",
                value=raw["od_price_usd"],
                configuration_id=configuration,
                evidence_class="user_assumption",
                measurement_kind="hypothetical",
                source_id=None,
                source_url=None,
                source_locator="Explicit UI price assumption",
                observed_at_utc=None,
                raw_artifact_sha256=None,
                parent_input_ids=["offer:cw-b300-8-na-od"],
                rationale=price_reason,
                low=raw["od_price_usd"],
                base=raw["od_price_usd"],
                high=raw["od_price_usd"],
                zero_assertion="Explicit user zero" if raw["od_price_usd"] == 0 else None,
            )
        )
        raw["override_history"] = [
            e for e in raw["override_history"] if e["input_id"] != "ui:b300-price"
        ] + [override.model_dump(mode="json")]
    return json.dumps(raw, allow_nan=False).encode()
