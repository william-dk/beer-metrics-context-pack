# Synthetic data (Module B)

A small star schema of daily beer shipments and depletions, built to test the definitions in [`../glossary`](../glossary). One command builds it and one command checks it.

> **SYNTHETIC DATA. Not Constellation Brands data.** Brand names are the company's public beer brands. Every distributor, retailer, volume, price and transaction is invented by [`generate.py`](generate.py). Volumes are deliberately far below the company's scale: about 20M case equivalents a year, against 415.4M shipped in FY2026. File names, table comments and Parquet metadata all carry the synthetic label.

## Run it

From the repository root, with Python 3.14:

```
py -3.14 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe data\generate.py
.venv\Scripts\python.exe checks\run_checks.py
```

On macOS or Linux, use `python3.14 -m venv .venv` and `.venv/bin/python`. Generating takes about 15 seconds and checking under 10. The random seed is fixed (20260228, the last day of Fiscal 2026), so every run produces identical data.

## What you get

Everything is written to `data/output/`, which git ignores. Each run replaces it.

| Output | Contents |
|---|---|
| `synthetic_beer_metrics.duckdb` | The eight tables from [`schema.sql`](schema.sql) and the views from [`metrics.sql`](metrics.sql). About 10 MB. |
| `parquet/synthetic_<table>.parquet` | One file per table, sorted by key, read by the Power BI model in [`../semantic_model/`](../semantic_model/). Each file's metadata says `synthetic_data: true`. About 2 MB in all. |

## Tables

Facts are stored per day (decision D1 in the [glossary README](../glossary/README.md)). Every fiscal week, month, quarter and year is an exact rollup through `dim_date`.

| Table | Grain | Rows | Notes |
|---|---|---|---|
| `fact_shipments` | distributor x SKU x day | 101,485 | Sell-in: Constellation to distributor. No channel column, because no retail channel exists yet at shipment. Carries net sales. |
| `fact_depletions` | distributor x SKU x retail channel x day | 1,513,260 | Sell-through: distributor to retailer. |
| `seed_opening_inventory` | distributor x SKU | 510 | Distributor inventory on 1 March 2024, in case equivalents. |
| `dim_date` | day | 730 | 1 March 2024 to 28 February 2026 (FY2025 and FY2026). Fiscal labels, federal holidays and `is_selling_day`. |
| `dim_product` | SKU | 19 | Brand, brand family, package, pack format and `ce_factor`. |
| `dim_distributor` | distributor | 30 | Fictional names such as "Distributor 07 (TX)". |
| `dim_channel` | retail channel | 6 | Four off-premise and two on-premise channels. |
| `dim_geography` | state | 51 | 50 states and DC, with U.S. Census Bureau regions. |

Distributor inventory is not stored. It is derived as opening balance + cumulative shipments - cumulative depletions, the identity in the glossary.

**Keys.** Dimension and seed tables enforce their keys. The fact tables declare theirs but do not enforce them, as in most cloud warehouses. An enforced key on `fact_depletions` would add an index about 20 times the size of the data. The checks `pk_unique` and `fk_complete` guarantee the fact keys instead.

## Standard metric SQL

[`metrics.sql`](metrics.sql) holds the standard SQL for the three metrics in [`metrics.yaml`](../glossary/metrics.yaml), as views:

| View | Grain | Metric |
|---|---|---|
| `shipments_volume_daily` | distributor x SKU x day | `shipments_volume`, in case equivalents, plus net sales |
| `depletions_volume_daily` | distributor x SKU x channel x day | `depletions_volume`, in case equivalents |
| `days_of_inventory_daily` | distributor x SKU x day, every day | Ending inventory and `days_of_inventory`: inventory / trailing 28-day average daily depletions. NULL until 28 days of history exist, and when the window has no depletions. |
| `metrics_by_brand_quarter` | brand x fiscal quarter | What the Power BI measures are checked against: shipments, depletions, depletion growth YoY (also per selling day), ship-depletion gap, days of inventory at quarter end, net sales |
| `metrics_by_fiscal_week` | fiscal week, national | The weekly series behind the chart of shipments against depletions |

Days of inventory above day level is never an average of daily ratios. Inventory and average daily depletions are each summed, then divided.

## How the data is generated

**Calendar.** Fiscal years run 1 March to the end of February. Selling days are Monday to Friday, excluding U.S. federal holidays on their observed dates: 250 in FY2025 and 249 in FY2026. This is a project assumption (glossary term `selling_days`, open question Q7). Deliveries and depletions happen only on selling days.

**Products.** 19 SKUs across 10 brands in four brand families: Modelo, Corona, Pacifico and Victoria. The brand names are real. Packages, case configurations, volume shares and prices are invented.

**Distributors and channels.** 30 fictional distributors in 17 states, weighted toward the West and Southwest. Each carries 13 to 19 of the SKUs and receives deliveries on two fixed weekdays. Retail channels are grocery, convenience and gas, liquor stores, mass and club (off-premise), and bars and restaurants, hotels and venues (on-premise). Off-premise takes about 84% of depletions.

**Depletions (consumer demand).**
- A yearly cycle peaks around 1 July. On-premise swings more with summer than off-premise.
- Volume lifts in the week before Cinco de Mayo, Memorial Day, Independence Day, Labor Day, the Super Bowl and New Year's Eve.
- Each brand has its own trend. The directions loosely follow the company's public brand commentary; the sizes are invented.
- Pacifico sells more in the West and Victoria in Texas and the Southwest.
- Random noise is added per day and per week.

**Shipments (distributor orders).** Each distributor orders on its delivery days. An order covers forecast demand until the next delivery, plus enough to hold a target stock. The target is measured in days of planned demand:
- **Normal level.** 17 days at the start of FY2025, rising to 18 by its end, then cut to 14 across FY2026. FY2026 shipments therefore fall more than depletions.
- **Pre-season build.** Plus 8 days, built from 6 to 2 weeks before Memorial Day and held through Independence Day.
- **Post-season draw-down.** After Independence Day the extra days run down, reaching minus 3 two weeks after Labor Day. Stock is back to normal by 31 October.

Demand never exceeds a distributor's stock, so no sale is lost to a stockout.

**Net sales.** Cases x case equivalents x an invented net price per case equivalent, $17.75 to $24.00 by SKU in FY2025, up 1.5% in FY2026.

## What the data shows

**Shipments run ahead of depletions before the summer peak.** From mid-April to mid-May each year, national shipments exceed depletions by 120,000 to 170,000 case equivalents a week. Days of inventory climbs from about 20 to about 28 by mid-June. From Independence Day to early September, shipments run about 90,000 case equivalents a week below depletions. Days of inventory then falls to about 14 in FY2025 and 12 in FY2026. Measured days of inventory looks back 28 days while the policy plans forward. It therefore runs above target while demand is rising and below target while demand is falling.

**The two volume measures move the same way by different amounts.**

| FY2026 vs FY2025 | Synthetic data | FY2026 10-K (for direction only) |
|---|---|---|
| Shipments | -4.6% | -3.8% |
| Depletions | -3.2% | -2.1% |
| Net sales | -3.2% | -3% (beer segment) |

The direction matches the filings. The sizes are deliberately different, so the data cannot be mistaken for the company's. Distributors end FY2026 holding 16.6 days of inventory, down from 21.3 a year earlier.

**Brands diverge.** FY2026 depletions vs FY2025:
- Modelo Especial: -4.2%
- Corona Extra: -9.2%
- Pacifico: +5.8%
- Victoria: +7.7%
- The six smaller brands: from -9.8% to +2.1%

## Checks

[`../checks/run_checks.py`](../checks/run_checks.py) runs four kinds of check and exits with an error if any fails.

**Data assertions** in [`../checks/assertions.sql`](../checks/assertions.sql). Each query returns the rows that break a rule, so an empty result is a pass.

| Assertion | Rule |
|---|---|
| `pk_unique` | No duplicate keys in either fact table |
| `fk_complete` | Every fact and seed key exists in its dimension |
| `fiscal_calendar` | Every fiscal year starts 1 March with four complete quarters. Fiscal numbers follow from the date. Q4 FY2026 has 61 selling days. |
| `inventory_identity` | Opening + cumulative shipments - cumulative depletions = ending inventory, recomputed from monthly totals, at every fiscal month end |
| `no_negative_inventory` | Derived inventory is never negative |
| `seed_covers_facts` | Every distributor x SKU in the facts has an opening balance |
| `unit_conversion` | Every `ce_factor` = units per case x fl oz per unit / 288 |

Each assertion was also tested against a planted defect, and each one caught it.

**Contract checks** compare the data with [`metrics.yaml`](../glossary/metrics.yaml):
- every check it lists is implemented;
- the database's tables and columns match its logical model;
- `fact_shipments` has no channel column;
- every SQL snippet in it returns the same numbers as the views in `metrics.sql`;
- every DAX snippet in it is the measure of the same name in the Power BI model.

**Power BI consistency** (`powerbi_consistency`). [`../checks/export_powerbi.py`](../checks/export_powerbi.py) runs the DAX queries in [`../checks/powerbi/`](../checks/powerbi/) against the model open in Power BI Desktop and saves the results in `checks/powerbi/evidence/`. `run_checks.py` compares them cell by cell with the SQL, so this check runs without Power BI.

| Power BI query | Compared with | Rows x values |
|---|---|---|
| `brand_quarter` | `metrics_by_brand_quarter` (brand x fiscal quarter) | 80 x 7 measures |
| `fiscal_week` | `metrics_by_fiscal_week` (national weekly series) | 106 x 5 |
| `row_counts` | the row count of each DuckDB table | 8 x 1 |

The evidence records the fingerprint of the model it came from: a hash of the measures, relationships and table queries. If the model changes and nobody exports again, the check fails.

**Ontology and eval.** `run_checks.py` also runs the checks of the [ontology](../ontology/) and the [AI eval](../eval/):
- `ontology.ttl` is current with the glossary and the data (`build_ontology.py --check`);
- the six competency queries return what the source files say (`run_queries.py --check`);
- every gold answer of the eval still comes out of its SQL (`run_eval.py gold --check`);
- the eval's number matcher accepts the gold numbers and rejects the numbers that wrong readings give (`test_matcher.py`).

For a period with no rows, DAX returns BLANK where SQL returns 0. Week 53 of Fiscal 2026 is one such period: a single Saturday. The comparison reads BLANK as 0 for sums only.

Planted defects tested the comparison, and it caught every one: a days-of-inventory value off by 0.1%, a missing row, a blank where SQL has a value, a row Power BI did not load, and a measure changed after the export.

## Deliberately left out

- **Returns.** Sales terms allow returns only for manufacturing defects (10-K p.68).
- **Changes to the product line or territories.** No new products, discontinued SKUs, or distributor territory changes.
- **Other markets and state structures.** No non-U.S. sales, and no control-state handling.
- **Supply problems.** No price promotions, stockouts, breakage or write-offs.
- **Weekend activity.** No weekend deliveries or weekend depletions.

Each would make a useful next test of the definitions. None is needed to show how shipments and depletions relate.
