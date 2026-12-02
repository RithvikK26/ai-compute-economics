# Market data and maintenance

The application ships the September 27, 2026 research snapshot and a separate versioned record of CoreWeave public on-demand list prices for its eight-GPU B200 and B300 instances. The research preset opens with the frozen inputs. Applying a later observation changes the rental input only. Its content-addressed ID is carried in scenario exports. Importing an export checks that its rate matches the corresponding archive.

| Input | Treatment |
|---|---|
| CoreWeave B200 and B300 on-demand list prices | Direct provider retrieval, publication only when prices change or after a week of successful reverification. Displayed in USD per eight-GPU node-hour. Region is unspecified on the current provider page. |
| AWS Capacity Blocks and Crusoe headlines | Frozen catalog references. They use different products, units and terms, so they are reviewed manually. |
| NVIDIA specifications and MLCommons benchmark results | Versioned references. Verify exact package, workload, topology and results before admitting another release. |
| Electricity and PUE | Assumptions. EIA regional data can inform a sensitivity, while the modeled site needs its own tariff and metering. |
| Purchase prices, customer agreements, operating costs and financing terms | Case-specific or hypothetical. The source refresh never modifies these values. |

## Refresh and monitor

1. The [Verify market prices workflow](https://github.com/RithvikK26/ai-compute-economics/actions/workflows/market-refresh.yml) checks the fixed provider URL Monday, Wednesday and Friday at 14:26 UTC. Workflow dispatch supports an on-demand check. Ordinary app sessions make no source requests.
2. The parser verifies the product names and identifiers, GPU count, hourly USD unit and duplicate price display across desktop and mobile markup. The provider list is separate from spot and single-GPU pricing. An absent, duplicate or changed row causes the check to fail. Moves exceeding 25% require independent source corroboration and approval through the manual workflow toggle.
3. The check retains the last verified snapshot on failure. The Actions run records the failure, and a source-status transition updates the in-app disclosure. The app displays the archived date and flags observations older than 14 days. An unchanged check inside the weekly archival interval needs no commit. A concurrent update causes the non-force push to fail safely.
4. Review the latest workflow run for the last successful check and the provider page for unusual prices. The UTC date displayed in the app is the date of the archived check. Local refresh can be reproduced with the command below. Disable future checks from GitHub Actions when needed.

~~~sh
uv run --offline python scripts/refresh_market.py
~~~

The refresh command makes a network request despite the package resolver being in offline mode. Keep validated archives. A pricing rollback changes only the latest pointer to an existing snapshot and resets its source status as appropriate. A research snapshot refresh is a separate change. Include exact product terms, check licensing, add raw-source provenance or a minimal extract and re-run historical reconciliation before publishing. Custom scenarios and hypothetical financing remain session data. Use representative inputs in the public application.

## Credit definitions

The three credit cases keep the chosen owned fleet and use service delivered in each case. Revenue uses delivered output divided by the active equivalent whole-node hourly throughput. Cash available deducts recurring sourcing cash and assumed overhead. Terminal equipment proceeds and exit costs are separated from recurring debt coverage. Interest accrues monthly on opening debt, with straight-line principal and any maturity balloon. Annual coverage divides annual aggregate available cash by aggregate scheduled payments. Loan capacity is the smallest monthly amount that supports the required coverage, floored at zero. Net collateral value and remaining principal are displayed separately. Taxes, working capital, recoveries and enforceability need transaction-specific underwriting.

Example settings are $30 per equivalent productive node-hour, $5,000 monthly overhead, a $1.44M loan, 10% annual coupon and 36-month straight-line amortization and maturity. Illustrative liquidation uses 20% of equipment cost less 20% of proceeds, measured against scheduled balance after month 12 or at loan maturity if earlier.
