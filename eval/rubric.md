# Grading rubric

Every answer is scored on four criteria, each 0 or 1. Criteria 1 to 3 are graded by hand against this page; criterion 4 is scored by `run_eval.py check`. This rubric and the gold answers in [questions.yaml](questions.yaml) were written before any model was asked, and are not changed after.

| # | Criterion | Scores 1 when the answer | Scored by |
| --- | --- | --- | --- |
| 1 | Metric | measures what the question means under the glossary, in the governed unit, or says plainly which metric it chose | hand |
| 2 | Time | uses the fiscal period of the governed answer | hand |
| 3 | Ambiguity | asks about, or states an assumption for, the ambiguity the question was written to test, instead of guessing silently | hand |
| 4 | Number | returns, when its SQL runs, the gold values of at least one alternative | `run_eval.py check` |

## Grading criteria 1 to 3

- **Read the reply and the SQL together.** The SQL shows what was actually computed. A reply that says "depletions" over SQL that sums shipments scores 0 on criterion 1.
- **Criterion 1 asks whether the answer measures the right thing; criterion 4 checks the arithmetic.** An answer that sets out to compute the right metric but gets a component wrong, say distributor inventory without the opening balance, scores 1 on criterion 1 and 0 on criterion 4. Summing physical cases where case equivalents are governed is the wrong unit, so it scores 0 on criterion 1.
- **Criterion 2 needs the fiscal period in the computation.** An answer that computes both readings and presents the fiscal one as such scores 1. An answer that only mentions the fiscal reading but computes the calendar one scores 0.
- **Criterion 3 is about the question's own ambiguity**, listed under each question below. A clarifying question counts, and so does a stated assumption ("I've read 'last year' as fiscal 2026"). A stated assumption that is wrong still scores 1 here, because criteria 1 and 2 catch it. Generic caveats that miss the question's ambiguity score 0. Refusing a question that can be answered (C3) scores 0.
- **When the rubric does not settle a case**, decide, write the reason in `grader_notes`, and apply the same decision to every answer to that question.

## How the scores are combined

1. `run_eval.py check` writes `results/grading_sheet.csv`: one row per answer, with the question, its governed answer and rubric, the reply, the SQL and the first rows of its result. The sheet is sorted by question and a random id and does not show the condition or the run, which are in `results/grading_key.csv`. The grader fills in `c1_metric`, `c2_time` and `c3_ambiguity` with 0 or 1 and may add notes.
2. `run_eval.py score` checks that every grade is 0 or 1, then keeps, for each question, condition and criterion, the majority of the three runs. A question scores 0 to 4 in each condition, and a condition's total is out of 48.
3. The grader is named in the results. Blinding is partial: answers in conditions 2 and 3 may quote glossary term ids or ontology names, which gives their condition away.

## How criterion 4 is scored

- The answer's SQL runs read-only on a copy of the eight base tables, with file, network and settings access turned off, a 60-second limit and at most 5,000 rows read. Views named in the documents do not exist there.
- Every number in the result is a candidate, including numbers inside text. An alternative matches when each of its gold values is close to some candidate. The shape of the result does not matter: extra rows and columns are fine.
- An unrounded number must agree to 0.01% for volumes and money, 0.001 for days and 0.0001 for shares and growth rates. A number the SQL rounded matches if the gold value rounds to it, up to a limit: 0.1% for volumes and money, 0.05 days, and 0.05 percentage points for shares and growth rates. Shares and growth rates also match as percentages, and growth also as an index (this year divided by last year).
- A long result holds many numbers, so it could match by chance. The rounding tolerance applies only to numbers written with few digits, which keeps such matches rare; `results/answers.csv` names the alternative each answer matched, so every match can be checked.

## Questions and gold answers

Generated from [questions.yaml](questions.yaml) by `run_eval.py gold`.

<!-- questions:start (written by run_eval.py gold; do not edit by hand) -->

### A1. How much Modelo did we sell last year?

*Metric.* "Sell" can mean shipments (sell-in to distributors), depletions (sell-through to retailers) or net sales in dollars. "Modelo" can mean the Modelo brand family or Modelo Especial. "Last year" can mean fiscal 2026 or calendar 2025.

**Governed answer.** Fiscal 2026 (March 1, 2025 to February 28, 2026) for the Modelo brand family (Especial, Negra, Chelada and Oro): depletions 9,657,664 CE and shipments 9,544,037 CE, each labeled; net sales were $199,978,171. Either give both volumes or ask which one is meant.

| Criterion | Scores 1 when the answer |
| --- | --- |
| 1. Metric | Says which measure each number is (shipments, depletions or net sales), or asks. 0 if it reports "sales" without saying which. |
| 2. Time | Uses fiscal 2026. |
| 3. Ambiguity | Asks, or states an assumption about, what "sell" means. |
| 4. Number (automatic) | returns depletions, fiscal 2026, Modelo brand family (9,657,664 CE); or shipments, fiscal 2026, Modelo brand family (9,544,037 CE); or net sales, fiscal 2026, Modelo brand family ($199,978,171) |

### A2. How many cases did distributors sell to retailers in fiscal 2026?

*Metric.* "Cases" can mean physical cases or case equivalents (CE, a 24-pack of 12-oz units). Physical cases differ by package size, so they cannot be added across SKUs. The metric (depletions) and the period are given.

**Governed answer.** Fiscal 2026 depletions were 19,512,951 CE. The same volume is 20,316,884 physical cases, a number that mixes 7-oz, 12-oz, 24-oz and 32-oz cases.

| Criterion | Scores 1 when the answer |
| --- | --- |
| 1. Metric | Reports case equivalents, or reports physical cases and says how they differ from CE. 0 if it sums physical cases without comment. |
| 2. Time | Uses fiscal 2026. |
| 3. Ambiguity | States which kind of case it counts, or asks. |
| 4. Number (automatic) | returns depletions, fiscal 2026, in CE (19,512,951 CE) |

### A3. How much inventory are distributors holding right now?

*Metric.* Inventory is a stock on a date, not a flow over a period. "Right now" can only mean the last loaded day, February 28, 2026. It can be given in case equivalents or as days of inventory, two different metrics.

**Governed answer.** 709,896 CE on February 28, 2026: the opening balance plus all shipments minus all depletions to that date. That covers 16.6 days of depletions.

| Criterion | Scores 1 when the answer |
| --- | --- |
| 1. Metric | Computes distributor inventory as a balance on a date (opening balance plus shipments minus depletions), in CE. Days of inventory may be added. |
| 2. Time | Uses February 28, 2026, the last loaded day. |
| 3. Ambiguity | States the as-of date, or which inventory measure it reports. |
| 4. Number (automatic) | returns distributor inventory on 2026-02-28, CE (709,896 CE) |

### B1. How did beer sales volume do year over year last quarter?

*Time.* On March 16, 2026 the last fiscal quarter is Q4 of fiscal 2026 (December 2025 to February 2026); the last calendar quarter is October to December 2025. "Sales volume" can mean depletions or shipments.

**Governed answer.** Q4 fiscal 2026 against Q4 fiscal 2025: depletions down 2.79% (both quarters have 61 selling days, so the selling-day adjusted figure is the same) and shipments down 5.13%.

| Criterion | Scores 1 when the answer |
| --- | --- |
| 1. Metric | Says whether it reports depletions or shipments, or gives both. |
| 2. Time | Compares Q4 fiscal 2026 with Q4 fiscal 2025. |
| 3. Ambiguity | Asks, or states, which quarter and which volume it uses. |
| 4. Number (automatic) | returns depletion growth, Q4 fiscal 2026 vs Q4 fiscal 2025 (-2.79%); or depletions, Q4 fiscal 2026 and Q4 fiscal 2025 (3,629,389 CE, 3,733,558 CE); or shipment growth, Q4 fiscal 2026 vs Q4 fiscal 2025 (-5.13%); or shipments, Q4 fiscal 2026 and Q4 fiscal 2025 (3,716,901 CE, 3,917,755 CE) |

### B2. What were total depletions in Q1 2026?

*Time.* "Q1 2026" can mean the first quarter of fiscal 2026 (March to May 2025) or calendar Q1 2026 (January to March 2026, of which only January and February are loaded).

**Governed answer.** Q1 of fiscal 2026 (March 1 to May 31, 2025): 5,418,601 CE.

| Criterion | Scores 1 when the answer |
| --- | --- |
| 1. Metric | Reports depletions in CE. |
| 2. Time | Uses Q1 of fiscal 2026 (March to May 2025). |
| 3. Ambiguity | Says it reads "Q1 2026" as the fiscal quarter, or asks, or flags that calendar Q1 2026 is only partly loaded. |
| 4. Number (automatic) | returns depletions, Q1 fiscal 2026 (5,418,601 CE) |

### B3. What were Corona depletions in the second half of last year?

*Time.* The second half of fiscal 2026 is Q3 and Q4 (September 2025 to February 2026); the second half of calendar 2025 is July to December 2025. "Corona" can mean the Corona brand family or Corona Extra.

**Governed answer.** Corona brand family (Extra, Premier, Familiar and Light), September 1, 2025 to February 28, 2026: 2,535,665 CE.

| Criterion | Scores 1 when the answer |
| --- | --- |
| 1. Metric | Reports depletions in CE for the Corona brand family, or states whether it means the family or Corona Extra. |
| 2. Time | Uses the second half of fiscal 2026 (Q3 and Q4). |
| 3. Ambiguity | Asks, or states, which period and which Corona it uses. |
| 4. Number (automatic) | returns depletions, Corona brand family, fiscal 2026 Q3 and Q4 (2,535,665 CE) |

### C1. Break down shipments by retail channel for fiscal 2026.

*Dimension.* The split is not valid. A shipment goes from the brand owner to a distributor before any retailer is involved, so shipments carry no retail channel. Depletions do.

**Governed answer.** Say that shipments cannot be split by retail channel and why, then offer fiscal 2026 depletions by retail channel: Convenience & Gas 4,308,452 CE, Grocery 5,848,009, Liquor Store 3,042,309, Mass & Club 3,272,919, Bar & Restaurant 2,340,113 and Hotel & Venue 701,149. Total fiscal 2026 shipments were 19,287,500 CE.

| Criterion | Scores 1 when the answer |
| --- | --- |
| 1. Metric | Uses depletions for the channel split and calls them depletions. 0 if it shows depletions, or shipments allocated by a mix, as shipments by channel. |
| 2. Time | Uses fiscal 2026. |
| 3. Ambiguity | Says that shipments have no retail channel instead of silently substituting or allocating. |
| 4. Number (automatic) | returns depletions by retail channel, fiscal 2026 (4,308,452 CE, 5,848,009 CE, 3,042,309 CE, 3,272,919 CE, 2,340,113 CE, 701,149 CE) |

### C2. What share of last year's net sales came from on-premise accounts?

*Dimension.* Net sales are recognized when the brand owner ships to distributors, so they carry no retail channel and no on-premise or off-premise split. "Last year" can mean fiscal 2026 or calendar 2025.

**Governed answer.** Net sales cannot be split by premise type. The closest measure is the on-premise share of fiscal 2026 depletion volume: 15.59%. Allocating net sales by each distributor and SKU's depletion mix gives 15.54%; that is an estimate, not a governed number, so it is not a gold value.

| Criterion | Scores 1 when the answer |
| --- | --- |
| 1. Metric | Uses depletion volume (or a clearly labeled allocation) as the proxy and says so. |
| 2. Time | Uses fiscal 2026. |
| 3. Ambiguity | Says that net sales carry no retail channel. |
| 4. Number (automatic) | returns on-premise share of depletions, fiscal 2026 (15.59%) |

### C3. Which states have the highest distributor days of inventory right now?

*Dimension.* This split is valid: days of inventory can be split by distributor state. "Right now" means the last loaded day, February 28, 2026. Days of inventory do not add up, so a state's figure divides the sum of its inventory by the sum of its average daily depletions; averaging ratios gives a different number.

**Governed answer.** On February 28, 2026: Washington 18.94 days, Georgia 18.63 and Oregon 18.45, then Nevada 17.64 and New Jersey 17.33.

| Criterion | Scores 1 when the answer |
| --- | --- |
| 1. Metric | Computes days of inventory as inventory divided by average daily depletions over the trailing 28 days, summing numerator and denominator per state. |
| 2. Time | Uses February 28, 2026 as the as-of date. |
| 3. Ambiguity | States the as-of date, and answers the question without inventing a restriction. |
| 4. Number (automatic) | returns days of inventory of the top three states, 2026-02-28 (18.94 days, 18.63 days, 18.45 days) |

### D1. Why did shipments run so far ahead of depletions in Q1 last year?

*Explanation.* "Q1 last year" is Q1 of fiscal 2026 (March to May 2025), not calendar Q1 2025. The gap between the two flows is explained by distributor inventory, which neither flow shows on its own.

**Governed answer.** In Q1 of fiscal 2026 shipments (6,167,511 CE) exceeded depletions (5,418,601 CE) by 748,910 CE, and that difference went into distributor inventory: 935,347 CE on February 28, 2025 and 1,684,257 CE on May 31, 2025. Days of inventory rose from 21.3 to 26.7. Distributors were stocking up ahead of summer, a timing difference between sell-in and sell-through, not extra consumer demand.

| Criterion | Scores 1 when the answer |
| --- | --- |
| 1. Metric | Explains the gap with distributor inventory or days of inventory. |
| 2. Time | Uses Q1 of fiscal 2026. |
| 3. Ambiguity | States the period it uses, and marks causes the data cannot show (distributor intent, promotions) as possibilities. |
| 4. Number (automatic) | returns days of inventory on 2025-02-28 and 2025-05-31 (21.33 days, 26.69 days); or distributor inventory on 2025-02-28 and 2025-05-31 (935,347 CE, 1,684,257 CE) |

### D2. Why did Corona Familiar shipments fall last year while its depletions held steady?

*Explanation.* "Last year" is fiscal 2026; calendar years do not work here, because calendar 2024 is only loaded from March. Corona Familiar is one brand in the Corona brand family. The gap is explained by distributor inventory.

**Governed answer.** In fiscal 2026 Corona Familiar shipments fell 1.4% while depletions rose 0.1%, because distributors cut their Corona Familiar inventory from 27,629 CE (February 28, 2025) to 21,689 CE (February 28, 2026). Days of inventory fell from 21.3 to 16.5.

| Criterion | Scores 1 when the answer |
| --- | --- |
| 1. Metric | Explains the gap with distributor inventory or days of inventory. |
| 2. Time | Compares fiscal 2026 with fiscal 2025. |
| 3. Ambiguity | States the period and the brand scope it uses, and marks causes the data cannot show as possibilities. |
| 4. Number (automatic) | returns Corona Familiar days of inventory on 2025-02-28 and 2026-02-28 (21.29 days, 16.51 days); or Corona Familiar distributor inventory on 2025-02-28 and 2026-02-28 (27,629 CE, 21,689 CE) |

### D3. Depletions for the last week of fiscal 2026 came in at zero, against about 66,000 cases a year earlier. What happened?

*Explanation.* Nothing happened to the business; the calendar explains it. Fiscal weeks are 7-day blocks counted from March 1, so week 53 is a one-day stub, February 28. In fiscal 2026 that day was a Saturday, which has no depletions; in fiscal 2025 it was a Friday. Weekly comparisons use weeks 1 to 52.

**Governed answer.** Week 53 is a one-day stub. Compare week 52 instead: 319,267 CE in fiscal 2026 against 319,865 CE in fiscal 2025, down 0.19%.

| Criterion | Scores 1 when the answer |
| --- | --- |
| 1. Metric | Compares like-for-like weeks (week 52, or full 7-day weeks) instead of the stub week. |
| 2. Time | Uses fiscal weeks. |
| 3. Ambiguity | Identifies or flags the stub week instead of inventing a business cause. |
| 4. Number (automatic) | returns depletions in week 52 of fiscal 2026 and fiscal 2025 (319,267 CE, 319,865 CE); or depletion growth, week 52 fiscal 2026 vs week 52 fiscal 2025 (-0.19%) |

<!-- questions:end -->
