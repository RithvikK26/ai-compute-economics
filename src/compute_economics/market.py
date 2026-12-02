"""Versioned CoreWeave list-price observations for the two modeled GPU configurations."""

import hashlib
import json
import math
import re
from datetime import UTC, datetime, timedelta
from html import unescape
from pathlib import Path

SOURCE = "https://www.coreweave.com/pricing"
PRODUCTS = {
    "cw-b200-8": ("nvidia-b200", "NVIDIA HGX B200"),
    "cw-b300-8": ("nvidia-b300", "NVIDIA HGX B300"),
}
RECHECK = timedelta(days=7)
STALE = timedelta(days=14)
PATTERN = r"sha256-[0-9a-f]{64}"


def parse_prices(html: str) -> dict[str, float]:
    """Admit only the identified eight-GPU instance rows and matching on-demand prices."""
    sections = re.findall(r"<section\b[^>]*>.*?</section>", html, re.DOTALL | re.IGNORECASE)
    intended = [
        section
        for section in sections
        if re.search(r"<h2\b[^>]*>\s*GPU instances\s*</h2>", section)
        and "On-Demand Price (Per Hour)" in section
        and "GPU Count" in section
    ]
    if len(intended) != 1:
        raise ValueError("GPU pricing section or hourly column changed")
    rows = re.split(r'<div class="table-grid">', intended[0])
    result = {}
    for config, (product, name) in PRODUCTS.items():
        matches = [r for r in rows if f'data-product="{product}"' in r]
        if len(matches) != 1:
            raise ValueError(f"{name}: expected exactly one instance row")
        row = matches[0]
        names = re.findall(rf'data-product="{product}"[^>]*>([^<]+)</h3>', row)
        desktop_count = re.search(
            r'</h3>\s*</div>\s*<div class="table-v2-cell"><div>(\d+)</div>', row
        )
        mobile_count = re.search(r">(\d+)</div>\s*<div>GPU Count</div>", row)
        desktop = re.findall(r'<span class="table-v2-price-cell">([^<]+)</span>', row)
        mobile = re.findall(
            r'<span class="instance-price">\s*On-Demand Price:\s*'
            r'<span class="item-value">([^<]+)</span>\s*/ Hour',
            row,
        )
        if (
            names != [name, name]
            or not desktop_count
            or not mobile_count
            or (desktop_count[1], mobile_count[1]) != ("8", "8")
            or not desktop
            or len(mobile) != 1
            or unescape(desktop[0]).strip() != mobile[0].strip()
            or not re.fullmatch(r"\$[1-9][0-9]{0,3}\.[0-9]{2}", mobile[0].strip())
        ):
            raise ValueError(f"{name}: product, count, unit or price could not be corroborated")
        result[config] = float(mobile[0].strip()[1:])
    return result


def observation(prices: dict, html: bytes, observed: datetime) -> dict:
    return {
        "format": 1,
        "source": SOURCE,
        "observed_at_utc": observed.isoformat(timespec="seconds"),
        "currency": "USD",
        "unit": "USD per eight-GPU node-hour",
        "product": "on-demand instance",
        "region": "Not specified on the provider pricing page",
        "prices": prices,
        "source_sha256": hashlib.sha256(html).hexdigest(),
    }


def snapshot_id(raw: dict) -> str:
    encoded = json.dumps(raw, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return "sha256-" + hashlib.sha256(encoded).hexdigest()


def load_snapshot(directory: Path, oid: str | None = None) -> tuple[str, dict]:
    if oid is None:
        oid = (directory / "latest").read_text().strip()
    if not re.fullmatch(PATTERN, oid):
        raise ValueError("Invalid pricing snapshot ID")
    raw = json.loads((directory / f"{oid}.json").read_text())
    observed = datetime.fromisoformat(raw["observed_at_utc"])
    prices = raw["prices"]
    if (
        snapshot_id(raw) != oid
        or raw["format"] != 1
        or raw["source"] != SOURCE
        or raw["currency"] != "USD"
        or raw["unit"] != "USD per eight-GPU node-hour"
        or raw["product"] != "on-demand instance"
        or raw["region"] != "Not specified on the provider pricing page"
        or not re.fullmatch(r"[0-9a-f]{64}", raw["source_sha256"])
        or observed.utcoffset() != timedelta(0)
        or observed > datetime.now(UTC) + timedelta(minutes=5)
        or not isinstance(prices, dict)
        or prices.keys() != PRODUCTS.keys()
        or any(
            type(x) not in (int, float) or not math.isfinite(x) or not 0 < x < 10000
            for x in prices.values()
        )
    ):
        raise ValueError("Invalid pricing snapshot or product metadata")
    return oid, raw


def age(snapshot: dict, now: datetime | None = None) -> timedelta:
    return (now or datetime.now(UTC)) - datetime.fromisoformat(snapshot["observed_at_utc"])


def promote(directory: Path, raw: dict, *, approved_change: bool = False) -> str | None:
    """Publish on change or weekly reverification. A failed check leaves the pointer intact."""
    if (directory / "latest").exists():
        _, previous = load_snapshot(directory)
        if datetime.fromisoformat(raw["observed_at_utc"]) < datetime.fromisoformat(
            previous["observed_at_utc"]
        ):
            raise ValueError("Refusing to replace a newer observation")
        if (
            any(
                abs(price / previous["prices"][key] - 1) > 0.25
                for key, price in raw["prices"].items()
            )
            and not approved_change
        ):
            raise ValueError(
                "Price moved over 25%. Verify the official listing before manual approval."
            )
        now = datetime.fromisoformat(raw["observed_at_utc"])
        if raw["prices"] == previous["prices"] and age(previous, now) < RECHECK:
            return None
    directory.mkdir(parents=True, exist_ok=True)
    oid = snapshot_id(raw)
    target = directory / f"{oid}.json"
    target.write_text(json.dumps(raw, indent=2, sort_keys=True) + "\n")
    load_snapshot(directory, oid)
    pending = directory / "latest.tmp"
    pending.write_text(oid + "\n")
    pending.replace(directory / "latest")
    return oid
