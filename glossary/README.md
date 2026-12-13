# Glossary (Module A)

Sixteen business terms and three metric definitions for Constellation Brands' beer business, written so that people, BI tools and AI assistants use the same words the same way.

> Personal portfolio project, not affiliated with Constellation Brands. Definitions come from the company's public SEC filings. All transaction-level data elsewhere in this repo is **synthetic**.

| File | Contents |
|---|---|
| [`glossary.csv`](glossary.csv) | 16 terms, one row each. The fields follow the structure of an Atlan business glossary. |
| [`metrics.yaml`](metrics.yaml) | The three core metrics (`shipments_volume`, `depletions_volume`, `days_of_inventory`): grain, valid dimensions, SQL and DAX, edge cases, and the checks they imply. |
| [`open_questions.md`](open_questions.md) | Ten questions the filings can't answer, with who to ask and the assumption used meanwhile. |

## Reading glossary.csv

- **`term_id`** is the shared key. The same id is used in SQL, in Power BI measure descriptions, in the ontology and in the AI eval.
- **`status`**
  - **Verified**: the definition is stated in a filing, or its formula reproduces the filed figures exactly. It means *checked against public sources*, not certified by Constellation.
  - **Draft**: the filings don't define the term; the definition is this project's and needs a business owner (see `open_questions.md`).
- **`not_to_confuse_with`** is a semicolon-separated list. An entry that matches a `term_id` points to that term; any other entry names a concept outside the glossary.
- **`owner`** is a role, never a person, and it is an assumption.
- **`source`** uses the printed page numbers of each document. The 10-K's Defined Terms list is on front-matter pages iii-vii.
- **`source_excerpt`** quotes only the words that carry the definition. **`notes`** holds governance remarks (the README field of an Atlan term).
- A definition that begins **"Inferred definition (no public source found)"** is reasoned from related facts rather than taken from a filing. Its `source` lists what was searched and what the inference rests on, and its `notes` give the reasoning step by step. Today only `selling_days` is in this state.

## Sources

| Short name | Document | Filed |
|---|---|---|
| FY2026 10-K | [Form 10-K, fiscal year ended Feb 28, 2026](https://www.sec.gov/Archives/edgar/data/16918/000001691826000011/stz-20260228.htm) | 2026-04-22 |
| Q4 FY2026 earnings release | [Exhibit 99.1 to Form 8-K](https://www.sec.gov/Archives/edgar/data/16918/000001691826000008/stzex991_22820268kearnings.htm) | 2026-04-08 |
| Form 10-Q, FY2026 | Quarters ended [May 31](https://www.sec.gov/Archives/edgar/data/16918/000001691825000075/stz-20250531.htm), [Aug 31](https://www.sec.gov/Archives/edgar/data/16918/000001691825000141/stz-20250831.htm) and [Nov 30, 2025](https://www.sec.gov/Archives/edgar/data/16918/000001691826000005/stz-20251130.htm) (used for quarter boundaries) | 2025-07-02 to 2026-01-08 |
| Q2 FY2027 10-Q | [Form 10-Q, quarter ended Aug 31, 2026](https://www.sec.gov/Archives/edgar/data/16918/000001691826000040/stz-20260831.htm) | 2026-10-07 |

## What the filings settle, and what they leave open

1. **Depletions has a formal definition; shipments does not.** The 10-K defines depletions in its Defined Terms (p.v). Shipments, the volume behind revenue, appears only as a table row (p.40), so it stays Draft here.
2. **Depletions are published only as growth rates.** Shipments have volumes (415.4M CE in FY2026); depletions have only a % change.
3. **The two volume measures can point in opposite directions.** FY2026: shipments -3.8%, depletions -2.1%. Q2 FY2027: shipments +5.5%, depletions -0.6%, "as distributors sought to rebuild inventory days-on-hand" (10-Q p.35).
4. **"Operating margin" has three published values for the same year:** 29.8% reported, 32.2% comparable, 38.0% for the beer segment (earnings release p.12-13).
5. **The fiscal calendar is month-based.** Years run March 1 to the end of February; there is no 52/53-week year, so a "week 53" exists only in weekly views.
6. **Shipments lead depletions by design.** Beer sales peak in fiscal Q1 and Q2 because Customer demand precedes consumer purchases (10-K p.8).
7. **Returns are rare by contract.** Sales terms allow returns only for manufacturing defects (10-K p.68).
8. **Pacifico is a brand, not a brand family,** in the 10-K's brand table (p.3).
9. **Distributor inventory and days-on-hand are never quantified.** The company uses the term days-on-hand (Q2 FY2027 10-Q) but publishes no method or values.
10. **Selling days appear in none of the filings reviewed.** The glossary entry is an inference and is labeled as one.

## Headline figures checked against the filings (FY2026)

| Figure | Filed value | Where |
|---|---|---|
| Consolidated net sales | $9,139.0M, -10% | 10-K p.40 |
| Beer net sales | $8,315.2M, -3% | 10-K p.40 |
| Beer shipments | 415.4M CE, -3.8% | 10-K p.40 |
| Beer depletions | -2.1% | 10-K p.40 |
| Wine and Spirits net sales | $823.8M, -51% (organic -14%) | 10-K p.40; earnings release p.10 |
| Consolidated organic net sales | $9,139.0M vs. $9,497.5M, -4% | Earnings release p.10 |
| EPS, reported and comparable | $9.61 and $11.82 (comparable -14%) | Earnings release p.13 |

## Decisions taken in this module

| # | Decision | Why |
|---|---|---|
| D1 | Facts are stored per day; weeks are rollups. | Fiscal quarters end on month-ends, so only daily facts make every fiscal period add up exactly. |
| D2 | Fiscal weeks are 7-day buckets from March 1; week 53 is a 1-2 day stub. | Keeps every fiscal year starting on March 1, as the company's does. |
| D3 | Pacifico is modeled as a one-brand family. | Keeps a clean brand family > brand > SKU hierarchy (see Q8). |
| D4 | Days of inventory uses trailing 28 calendar days. | Simple and reproducible; the method the company uses is unknown (see Q5). |
| D5 | Verified means checked against public filings. | No business owner has certified anything (see Q10). |
