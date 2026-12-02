# AI Compute Economics

[Open the public application](https://ai-compute-economics-ln4kzm3c2kn74qbpntdomz.streamlit.app/)

When should an AI operator rent computing capacity, reserve a baseline or buy the hardware? This independent research project by Rithvik Konda compares the cost, upfront cash and workload served by each approach. It also shows how a demand shortfall can affect a lender.

In the frozen September 2026 case, owning six B200 GPU servers and renting extra capacity costs **$3.97M** in today’s dollars and requires **$2.45M** upfront. Buying five requires **$400K less upfront** for roughly **$24.5K more** in modeled costs. In the separate illustrative loan case, the lowest monthly coverage is **1.31×** at base demand, **0.96×** after a 50% demand decline and **0.72×** after the demand shock plus a 20% customer price reduction.

- **Overview and Compare Costs** show comparable strategies, monthly outflows and the capital trade-off.
- **Risk & Scenarios** keeps the chosen fleet fixed under stress and shows the hindsight alternatives, thresholds and an optional fleet-size grid.
- **Credit & Financing** estimates monthly debt coverage, loan sizing and collateral coverage using editable hypothetical borrower terms.
- **Data & Methodology** provides observed vendor list prices, original research pricing, custom inputs and reproductions.

![Overview of the AI Compute Economics application](docs/assets/overview.webp)

## Run locally

Use Python 3.12 and [uv](https://docs.astral.sh/uv/). Start at the repository root.

~~~sh
uv sync --locked --python 3.12
uv run --offline streamlit run app.py --server.address 127.0.0.1
uv run --offline pytest -q
uv run --offline python scripts/verify_reproduction.py
~~~

CSV/JSON source records and checksummed research evidence feed the Python capacity and economics engines. DuckDB builds the source catalog and annual audit tables. The Streamlit app uses session-local inputs, computes headlines first and prepares detailed analyses and downloads on demand. Runtime operations use bundled data.

The default preserves the historical September 2026 research case. Use **Use latest verified rental price** on the overview to replace only the rental rate with the latest archived CoreWeave list price. The same view lets you restore the historical rate. Benchmark results describe submitted test systems. Procurement analysis still depends on production throughput, comparable contracts and actual availability. The financing view uses hypothetical terms and excludes taxes, working-capital timing and refinancing.

[Model methodology](docs/methodology.md) · [Data sources and scope](docs/source_collection.md) · [Data refresh and maintenance](docs/market_refresh.md) · [Deployment and rollback](docs/deployment.md) · [Validation](docs/validation.md)

Original code is [MIT licensed](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md). The project was developed with AI assistance.
