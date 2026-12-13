# Semantic model (Module C)

> **SYNTHETIC DATA.** The model loads the synthetic data built in [`../data/`](../data/). No number it shows is a Constellation Brands figure.

This folder holds the Power BI semantic model for the core metrics. It is saved as a Power BI project (PBIP), so the model definition is plain text (TMDL) that Git can diff. The model is the deliverable. The report has one blank page on purpose, because this project builds no dashboard.

| Path | What it is |
|---|---|
| `BeerMetrics.pbip` | The file to open in Power BI Desktop |
| `BeerMetrics.SemanticModel/definition/` | The model in TMDL: tables, columns, relationships, and measures with their descriptions |
| `BeerMetrics.Report/` | The blank report that a Power BI project requires |
| [`model_docs.md`](model_docs.md) | Generated documentation of every measure, table, column and relationship, plus a gap report |
| [`generate_docs.py`](generate_docs.py), [`tmdl.py`](tmdl.py) | The documentation generator and the TMDL reader it uses |

## Open it

1. Build the data with `.venv\Scripts\python.exe data\generate.py`. It writes `data\output\parquet\`.
2. Open `BeerMetrics.pbip` in Power BI Desktop. The model was validated in version 2.160 (November 2026).
3. The `ParquetFolder` parameter holds the absolute path of the Parquet folder on the machine where the model was built. If your copy of the repository is somewhere else, go to Home > Transform data > Edit parameters and point it at your `data\output\parquet`.
4. Click Home > Refresh. It loads about 1.6 million rows in under a minute.

## The model

- **Star schema at daily grain.** It has five dimensions (`dim_date`, `dim_product`, `dim_distributor`, `dim_channel`, `dim_geography`), two facts and the opening-inventory seed. The facts and the seed are hidden, so report authors use the measures rather than raw physical cases.
- **Relationships.** All 10 are many-to-one, and each filters in one direction: the dimension filters the table on the many side. `dim_channel` relates to depletions only, because a shipment happens before any retail channel exists.
- **Date table.** `dim_date` is marked as the date table, and auto date/time is off.
- **Measures.** All measures live in the `Metrics` table.

| Measure | Glossary term | What it returns |
|---|---|---|
| Shipment Volume | `shipments` | Sell-in, in case equivalents |
| Depletion Volume | `depletions` | Sell-through, in case equivalents |
| Depletion Growth % YoY | `depletions` | Depletions against the same fiscal period one fiscal year earlier |
| Ship-Depletion Gap | `distributor_inventory` | Shipments minus depletions. A positive value means distributors are building inventory. |
| Distributor Inventory | `distributor_inventory` | Inventory at the end of the period's last day. Days of Inventory divides this number. |
| Days of Inventory | `days_of_inventory` | Inventory divided by average daily depletions over the trailing 28 days |
| Net Sales | `net_sales` | Net sales in dollars, recognized on shipments |

The project spec asks for six measures. Distributor Inventory is the seventh: it is the numerator of Days of Inventory, written once and reused.

Rules that run through the measures, all taken from [`metrics.yaml`](../glossary/metrics.yaml):

- **Case equivalents row by row.** Each fact row's cases are multiplied by that SKU's `ce_factor` before summing. Physical cases are never added across SKUs.
- **Retail channel.** Every measure built on shipments returns BLANK when anything filters `dim_channel`. `metrics.yaml` lists the channel as not valid for shipments, so these measures show nothing rather than a misleading total.
- **Semi-additive inventory.** Distributor Inventory and Days of Inventory take the last day of the period. They are never summed over time.
- **The 28-day window.** Days of Inventory uses the trailing 28 calendar days. It is blank for the first 27 days of data (until 28 March 2024) and whenever the window has no depletions.
- **Year over year.** The comparison is with the same fiscal period one fiscal year earlier. Fiscal 2025 and Fiscal 2026 both have 365 days, so shifting every date back a year lines up weeks and quarters exactly. The measure is blank for week 53 and for Fiscal 2025, which has no prior year in the data. It is not adjusted for selling days; the per-selling-day version exists in SQL only (`metrics_by_brand_quarter.depletion_growth_yoy_sda`).
- **BLANK, not 0.** A period with no rows returns BLANK in DAX, where the SQL views return 0. This keeps visuals from filling with empty brand × day rows. The consistency check reads BLANK as 0 for sums and nowhere else.

## Descriptions come from the glossary

Each measure's description says what the measure returns, then ends with this line, copied from [`glossary.csv`](../glossary/glossary.csv):

```
Glossary term: <term_id> (<status>). <the glossary definition>
```

`generate_docs.py` checks every measure against the glossary and lists any problems in a gap report at the top of `model_docs.md`:
- a missing description;
- a term the glossary does not contain;
- a definition or status that no longer matches the glossary.

Run it after changing the model or the glossary:

```
.venv\Scripts\python.exe semantic_model\generate_docs.py --check
```

The script reads only the TMDL text, so it runs without Power BI and on any operating system. With `--check` it exits with an error when the gap report is not empty.

## How the numbers are checked

The project spec requires that each measure in Power BI equals the SQL for the same metric at brand × fiscal quarter. Two scripts do this:

1. **Export.** With the model open and refreshed in Power BI Desktop, run `.venv\Scripts\python.exe checks\export_powerbi.py`.
   - It first confirms that the measures open in Power BI are the measures in these TMDL files.
   - It then runs the DAX queries in [`../checks/powerbi/`](../checks/powerbi/) through Power BI Desktop's local engine.
   - It saves the results and the model's fingerprint in `checks/powerbi/evidence/`.
2. **Compare.** `checks/run_checks.py` compares that evidence cell by cell with the standard SQL views. It does not need Power BI.
   - It fails if the model has changed since the export.
   - It also checks that the DAX in `metrics.yaml` is the same as the measures here.

**Result of the last export** (13 December 2026, Power BI Desktop 2.160.1233.0):
- The model loaded with every table and measure in a ready state.
- Power BI loaded every row of all 8 tables.
- All 7 measures equal the SQL views at brand × fiscal quarter (80 rows) and for the national weekly series (106 weeks).

## Known limits

- `fiscal_quarter_label` (for example "Q1 FY2025") sorts alphabetically, so on its own it mixes the two years. Put `fiscal_year` before it, or use `fiscal_year` with `fiscal_quarter`.
- The data comes from local Parquet files, so the model is not set up for scheduled refresh in the Power BI service.
