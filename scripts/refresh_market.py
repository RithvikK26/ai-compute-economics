"""Refresh CoreWeave data outside the Streamlit process."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from urllib.request import Request, urlopen

from compute_economics.market import SOURCE, observation, parse_prices, promote


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approve-change", action="store_true")
    args = parser.parse_args()
    request = Request(SOURCE, headers={"User-Agent": "AIComputeEconomicsResearch/1.0"})
    with urlopen(request, timeout=25) as response:
        if response.geturl().rstrip("/") not in (SOURCE, "https://coreweave.com/pricing"):
            raise ValueError("Unexpected pricing source redirect")
        if response.headers.get_content_type() != "text/html":
            raise ValueError("Unexpected pricing source format")
        payload = response.read(2_000_001)
    if len(payload) > 2_000_000:
        raise ValueError("Unexpected pricing page size")
    observed = observation(parse_prices(payload.decode("utf-8")), payload, datetime.now(UTC))
    directory = Path(__file__).resolve().parents[1] / "data/market"
    oid = promote(directory, observed, approved_change=args.approve_change)
    print(json.dumps({"status": "verified", "snapshot_written": oid, **observed}, indent=2))


if __name__ == "__main__":
    main()
