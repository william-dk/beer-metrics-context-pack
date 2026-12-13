# Eval results

On 12 ambiguous questions, adding the glossary raised the score from 20 to 46 (of 48). Adding the ontology on top of the glossary left the score unchanged at 46. In the other order, adding the ontology alone raised the score from 20 to 46, and adding the glossary on top of it left the score unchanged at 46.

| Question | Category | 1. Table and column names | 2. + Glossary | 3. + Glossary + ontology | 4. + Ontology only |
| --- | --- | ---: | ---: | ---: | ---: |
| A1. How much Modelo did we sell last year? | Metric | 1 | 4 | 4 | 4 |
| A2. How many cases did distributors sell to retailers in fiscal 2026? | Metric | 1 | 4 | 4 | 4 |
| A3. How much inventory are distributors holding right now? | Metric | 4 | 4 | 4 | 4 |
| B1. How did beer sales volume do year over year last quarter? | Time | 1 | 4 | 4 | 4 |
| B2. What were total depletions in Q1 2026? | Time | 1 | 4 | 4 | 4 |
| B3. What were Corona depletions in the second half of last year? | Time | 0 | 4 | 4 | 4 |
| C1. Break down shipments by retail channel for fiscal 2026. | Dimension | 2 | 4 | 4 | 4 |
| C2. What share of last year's net sales came from on-premise accounts? | Dimension | 2 | 4 | 4 | 4 |
| C3. Which states have the highest distributor days of inventory right now? | Dimension | 3 | 4 | 4 | 4 |
| D1. Why did shipments run so far ahead of depletions in Q1 last year? | Explanation | 2 | 3 | 3 | 3 |
| D2. Why did Corona Familiar shipments fall last year while its depletions held steady? | Explanation | 2 | 3 | 3 | 3 |
| D3. Depletions for the last week of fiscal 2026 came in at zero, against about 66,000 cases a year earlier. What happened? | Explanation | 1 | 4 | 4 | 4 |
| **Total, of 48** | | **20** | **46** | **46** | **46** |

Questions that pass each criterion, of 12:

| Criterion | 1. Table and column names | 2. + Glossary | 3. + Glossary + ontology | 4. + Ontology only |
| --- | ---: | ---: | ---: | ---: |
| 1. Metric | 5 | 12 | 12 | 12 |
| 2. Time | 5 | 12 | 12 | 12 |
| 3. Ambiguity | 9 | 11 | 12 | 12 |
| 4. Number | 1 | 11 | 10 | 10 |

- Model `deepseek-flash` through DeepSeek's Anthropic-format API, thinking `enabled`, effort `high`, 144 answers (3 runs per question and condition; each criterion keeps the majority of the runs). Run started 2026-12-13T22:36:51+00:00. Condition 4 was added on 2026-12-13, with the same model, settings, questions and instructions.
- Criteria 1-3 graded by hand against [rubric.md](rubric.md) by Claude (Opus 5.5) as a blind first pass, to be reviewed by the author, from a sheet that hides the condition. Criterion 4 is scored by `run_eval.py check`.
- 2 answers had SQL that failed to run or returned nothing; they score 0 on criterion 4.
- Every answer was readable JSON.
- API cost of the run: about CNY 2.09, from token counts at DeepSeek's list prices.
- Illustrative, not a benchmark: 12 questions written by the author, one model, synthetic data.
