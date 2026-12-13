# Open questions for business owners

Constellation's FY2026 10-K and Q4 FY2026 earnings release say *what* the company reports. They don't say how the numbers are built. These ten questions are the gaps this project could not close from public sources. Each one names who would know, why the answer matters, what the filings show, and the assumption the project uses until someone answers.

Owners are roles, not people, and the role names are assumptions.

| # | Question | Ask | Affects |
|---|---|---|---|
| Q1 | How is the third-party depletion feed built, and when is a week final? | Commercial Insights / Sales Analytics | `depletions` |
| Q2 | Is shipment volume dated at ship or delivery, and is it net of returns? | Revenue Accounting / Beer Finance | `shipments`, `net_sales` |
| Q3 | Do shipments and depletions cover the same scope? | Beer Finance (FP&A) | `shipments`, `depletions` |
| Q4 | How is launch pipeline fill separated from demand? | Beer Finance / Revenue Management | `shipments`, `distributor_inventory` |
| Q5 | How are distributor days-on-hand calculated, and what is the target? | Sales Operations / S&OP | `days_of_inventory` |
| Q6 | How do weekly data map onto fiscal quarters that end on month-ends? | FP&A / Data Engineering | `fiscal_quarter`, `depletions` |
| Q7 | Are depletion trends adjusted for selling days? | Sales Analytics / FP&A | `selling_days`, `depletions` |
| Q8 | Does "Modelo" mean the brand family or Modelo Especial? | Beer Marketing / Master Data | `brand_family`, `sku` |
| Q9 | Does the depletion feed include transfers or sub-distributor sales? | Distributor Management | `depletions`, `distributor_inventory` |
| Q10 | Who certifies a definition, and how are changes versioned? | Data Governance with Commercial Finance | every `Verified` term |

---

## Q1. How is the third-party depletion feed built, and when is a week final?

**Ask:** Commercial Insights / Sales Analytics, the owner of depletion reporting.

**Question:** The 10-K says depletions are based on third-party data. Which feed is the system of record, at what grain (distributor x SKU x retail account? daily or weekly?), how many days after period end does it arrive, and how far back can earlier periods be restated? How is each retail account assigned to on-premise or off-premise?

**Why it matters:** It sets the freshness promise behind any depletion number, decides whether a model needs as-of snapshots, and fixes how the channel split is built.

**Public record:** FY2026 10-K p.v; Q4 FY2026 earnings release p.19. Depletions are published only as growth rates, never as volumes.

**Assumption until answered:** Synthetic depletions are daily, complete and final, and each retailer belongs to exactly one channel.

## Q2. Is shipment volume dated at ship or delivery, and is it net of returns?

**Ask:** Revenue Accounting / Beer Finance.

**Question:** Shipments are not in the 10-K's Defined Terms. Is reported shipment volume dated by ship date or by revenue recognition, which can be delivery? Is it gross or net of defect returns?

**Why it matters:** Quarter-end cut-off moves volume between periods, which changes both shipments and the shipment-depletion gap for that quarter.

**Public record:** FY2026 10-K p.67 (revenue is recognized when goods are shipped or delivered, depending on shipping terms); p.68 (returns are allowed only for manufacturing defects).

**Assumption until answered:** Ship date equals delivery date; a defect return, if any, reduces shipments on the day it is processed.

## Q3. Do shipments and depletions cover the same scope?

**Ask:** Beer Finance (FP&A).

**Question:** Depletions are explicitly U.S. Is the 415.4 million-case FY2026 beer shipment figure also U.S.-only, and are non-alcoholic and other Beer-segment products (for example Corona Non-Alcoholic) treated the same way in both measures?

**Why it matters:** The FY2026 gap (shipments -3.8%, depletions -2.1%) only means something if both numbers cover the same products and geography.

**Public record:** FY2026 10-K p.v (depletions are U.S. distributor shipments); p.40 (shipments are "branded product", scope not stated); p.107 (non-U.S. net sales of $133.3 million across all segments).

**Assumption until answered:** Both measures are U.S.-only and cover the same branded Beer-segment products.

## Q4. How is launch pipeline fill separated from demand?

**Ask:** Beer Finance / Revenue Management.

**Question:** When a product launches nationally, as Corona Sunbrew did in Fiscal 2026, how is the first fill of distributor inventory separated from underlying demand when the team reads shipment trends?

**Why it matters:** Launch fill lifts shipments ahead of depletions. Read naively, it looks like demand growth or like an inventory build.

**Public record:** FY2026 10-K p.4 (national launch of Corona Sunbrew; new pack sizes).

**Assumption until answered:** The synthetic data has no launches; questions about demand are answered with depletions.

## Q5. How are distributor days-on-hand calculated, and what is the target?

**Ask:** Sales Operations / S&OP (supply chain planning).

**Question:** The Q2 FY2027 10-Q says distributors "sought to rebuild inventory days-on-hand." Is days-on-hand computed on trailing or forward depletions, over what window, at what level (national, distributor, SKU), and in calendar or selling days? What range is the target in each season?

**Why it matters:** A trailing window inflates days-on-hand before the summer peak; a forward window doesn't. The same inventory can look heavy or normal depending on that choice.

**Public record:** Q2 FY2027 10-Q p.35 and p.38 (term used, method not given). FY2026 10-K p.8 (beer sales peak in fiscal Q1 and Q2 because Customer demand precedes consumer purchases); p.40 (FY2027 shipments expected to "generally align with depletion volume").

**Assumption until answered:** Trailing 28 calendar days, computed per distributor x SKU and rolled up by summing numerator and denominator.

## Q6. How do weekly data map onto fiscal quarters that end on month-ends?

**Ask:** FP&A / Data Engineering.

**Question:** Fiscal quarters end on May 31, August 31, November 30 and the last day of February. If depletion data arrives in weekly buckets, how is a week that straddles a quarter end assigned: split by day, assigned by week-ending date, or some other rule?

**Why it matters:** The rule decides what "last quarter's depletions" means, and whether quarterly numbers in SQL, Power BI and the earnings release reconcile.

**Public record:** FY2026 10-K p.v (fiscal years end on the last day of February); Form 10-Q period ends.

**Assumption until answered:** Facts are stored per day, so every fiscal period adds up exactly. Fiscal weeks are 7-day buckets from March 1, with a 1-2 day week 53.

## Q7. Are depletion trends adjusted for selling days?

**Ask:** Sales Analytics / FP&A.

**Question:** Are depletion trends reviewed on a selling-day-adjusted basis? Which days count (Saturdays, holidays), and how will February 29 in Fiscal 2028 be treated?

**Why it matters:** One selling day is roughly 1.5% of a quarter, more than the +0.6% beer depletion growth reported for Q4 FY2026.

**Public record:** No public source found in any of the filings reviewed. The glossary definition of `selling_days` is an inference; its reasoning is in that row's notes column in glossary.csv.

**Assumption until answered:** Monday to Friday excluding U.S. federal holidays. Reported growth is unadjusted, with a selling-day-adjusted variant next to it.

## Q8. Does "Modelo" mean the brand family or Modelo Especial?

**Ask:** Beer Marketing (Brand Management) / Master Data.

**Question:** When internal reports say "Modelo," do they mean the Modelo Brand Family or Modelo Especial alone? And does Pacifico, which the 10-K lists as a brand rather than a brand family, roll up as its own family?

**Why it matters:** The two readings give different numbers. In FY2026, Modelo Especial depletions fell about 3% while the Modelo Chelada brands fell about 1%, so a family-level figure differs from the flagship's.

**Public record:** FY2026 10-K p.3 (brand table); Q4 FY2026 earnings release p.2 (depletion change by brand).

**Assumption until answered:** "Modelo" means the Modelo Brand Family; Pacifico is a one-brand family.

## Q9. Does the depletion feed include transfers or sub-distributor sales?

**Ask:** Sales Operations - Distributor Management, or whoever owns the depletion data vendor.

**Question:** Does the depletion feed include distributor-to-distributor transfers or sales to sub-distributors, and if so, how are they removed?

**Why it matters:** Counting a transfer as a depletion double-counts volume nationally and misstates inventory at both distributors.

**Public record:** FY2026 10-K p.v (depletions are shipments to retail customers).

**Assumption until answered:** Transfers are not depletions, and the synthetic data does not simulate them.

## Q10. Who certifies a definition, and how are changes versioned?

**Ask:** The Data Governance team, with Commercial Finance.

**Question:** Who may certify a volume definition as Verified? When a definition changes (for example, a new rule for launch fill), is history restated, or does the change apply from a date forward?

**Why it matters:** The answer decides what "Verified" can mean in a glossary and how lineage and versions are recorded, in Atlan or anywhere else.

**Public record:** Not applicable; this is an internal process.

**Assumption until answered:** In this project "Verified" means checked against public filings only. No business owner has certified any definition.
