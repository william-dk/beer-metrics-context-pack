# AI eval: does governed context help an AI answer ambiguous questions?

> **SYNTHETIC DATA. Illustrative, not a benchmark.** Twelve questions written by the author, one model, data invented by [`../data/generate.py`](../data/generate.py). Personal portfolio project, not affiliated with Constellation Brands.

Business questions about beer volume are often ambiguous. "How much Modelo did we sell last year?" could mean shipments or depletions, fiscal or calendar 2025/2026, Modelo Especial or the whole brand family. An AI with only the table names has to guess. This eval measures how much the governed context from this project helps: the [glossary](../glossary/) and the [ontology](../ontology/).

## Design

**Twelve questions, each written to be ambiguous**, three in each category:

| Category | What is ambiguous | Questions |
| --- | --- | --- |
| Metric | which metric or unit a word means (shipments or depletions, physical or equivalent cases, inventory or days of inventory) | A1-A3 |
| Time | which period a phrase means (fiscal or calendar year and quarter) | B1-B3 |
| Dimension | whether the metric can be split as asked (shipments and net sales have no retail channel) | C1-C3 |
| Explanation | a "why" question that needs the right evidence (distributor inventory, the fiscal calendar) | D1-D3 |

Each question, its gold answer and the SQL that computes it are in [questions.yaml](questions.yaml). They were written and frozen before any model was asked; the run records the file's SHA-256 and refuses to mix versions.

**Four conditions** differ only in the context the system prompt carries. Everything else is the same: the instructions, the question, the model and its settings.

| Condition | Context given to the model | Size |
| --- | --- | --- |
| 1. Table and column names | the eight base tables, with column names and types | about 530 tokens |
| 2. + Glossary | condition 1, plus [glossary.csv](../glossary/glossary.csv) and [metrics.yaml](../glossary/metrics.yaml) as they are | about 10,600 tokens |
| 3. + Glossary + ontology | condition 2, plus [ontology.ttl](../ontology/ontology.ttl) as it is | about 39,900 tokens |
| 4. + Ontology only | condition 1, plus [ontology.ttl](../ontology/ontology.ttl), without the glossary | about 29,900 tokens |

Sizes are the whole prompt, instructions and question included, as DeepSeek counted it. Condition 4 was added after conditions 1 to 3 had run, because with the first three the glossary always came first and took the credit for what both documents share. With all four, each document is measured alone and on top of the other.

The instructions (`SYSTEM_PROMPT` in [run_eval.py](run_eval.py)) say that today is March 16, 2026 and the data runs through February 28, 2026, that only the listed tables exist, and that the model gets one message: it cannot run its query or ask and wait for an answer. It returns JSON with a reply and one DuckDB query.

**Four criteria, each 0 or 1** ([rubric.md](rubric.md)):

1. **Metric**: measures what the question means, or says plainly which metric it chose.
2. **Time**: uses the right fiscal period.
3. **Ambiguity**: asks about, or states an assumption for, the question's ambiguity instead of guessing silently.
4. **Number**: the result of its SQL contains the gold values. Scored automatically: the SQL runs in a read-only sandbox on the base tables.

Criteria 1 to 3 are graded by hand from a sheet that hides the condition. Each question runs three times in each condition, and each criterion keeps the majority: 12 questions x 4 conditions x 3 runs = 144 calls to DeepSeek's `deepseek-flash`, with thinking on at effort `high`, its defaults. A question scores 0 to 4 in each condition; a condition's total is out of 48.

## Results

<!-- results:start (written by run_eval.py score; do not edit by hand) -->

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

<!-- results:end -->

## How to run

Put your DeepSeek API key in `.env` at the repo root: copy [`.env.example`](../.env.example) to `.env` and fill in `DEEPSEEK_API_KEY`. `.env` is in `.gitignore`, so it is never committed.

Then, from the repo root, after building the data (`data/generate.py`), the ontology (`ontology/build_ontology.py`) and installing `requirements.txt`:

```powershell
.venv\Scripts\python.exe eval\run_eval.py gold
```

```powershell
.venv\Scripts\python.exe eval\run_eval.py plan
```

```powershell
.venv\Scripts\python.exe eval\run_eval.py key
```

```powershell
.venv\Scripts\python.exe eval\run_eval.py ask --yes
```

```powershell
.venv\Scripts\python.exe eval\run_eval.py check
```

Then grade `results/grading_sheet.csv` (fill in `c1_metric`, `c2_time` and `c3_ambiguity` with 0 or 1) and run:

```powershell
.venv\Scripts\python.exe eval\run_eval.py score --grader "name"
```

| Step | What it does |
| --- | --- |
| `gold` | Checks that every gold SQL still returns its frozen values, and writes the per-question rubric into [rubric.md](rubric.md). |
| `plan` | Estimates prompt sizes and cost. Calls no API. |
| `key` | Checks, with free calls that list the models and read the balance, that DeepSeek accepts your key. Never prints the key. |
| `ask` | Calls the DeepSeek API and saves each answer in `results/raw/`. It resumes where it stopped, refuses to mix versions of the questions or prompts, and stops starting calls at a budget (`--max-cost`, in CNY, default 10). It costs money, so it runs only with `--yes`. It takes the key from `DEEPSEEK_API_KEY` in the terminal, then from `.env`, and checks the key and the balance before the first paid call. |
| `check` | Runs each answer's SQL, scores criterion 4, and writes `results/answers.csv`, the blind `results/grading_sheet.csv` and its key. Grades already in the sheet are kept. |
| `score` | Keeps the majority of the three runs for each criterion and writes `results/scores.csv`, `results/summary.md`, the results section above and the summary on the repository's front page. |

`--questions A1,B2`, `--conditions 1,3` and `--runs 1` limit `plan` and `ask`, for example for a pilot.

[test_matcher.py](test_matcher.py) tests criterion 4 on its own: it must accept the gold numbers written in 28 ways (rounded, as percentages, as text) and reject 24 numbers that wrong readings give, such as calendar 2025 instead of fiscal 2026, Modelo Especial instead of the Modelo family, or physical cases instead of case equivalents. [`checks/run_checks.py`](../checks/run_checks.py) runs it together with `run_eval.py gold --check`.

## Choices and limits

- **One message, no tools.** The model cannot look at the data before it answers. An analyst could run `SELECT DISTINCT brand_family` first, so condition 1 is harder than real life; what this eval isolates is what the documentation adds.
- **Base tables only.** The answers run on a copy of the eight base tables. The views in `data/metrics.sql` are left out, because condition 1 does not know them, and the instructions say that tables named in documents do not exist.
- **The whole documents, as they are.** Conditions 2 to 4 get the files verbatim, with nothing selected for the question. The ontology adds about 29,000 tokens, most of it instance data (fiscal weeks, states), and that is part of what is tested.
- **The author wrote the questions, the gold answers and the documentation**, and grades criteria 1 to 3 (or names who did). The rubric, the raw answers and the grades are all in `results/` so anyone can re-grade.
- **The model.** `deepseek-flash` (listed as DeepSeek-V4.1-Flash-1017 on DeepSeek's pricing page in December 2026), called through DeepSeek's Anthropic-format API with the `anthropic` Python SDK. It is DeepSeek's cheaper model. A three-answer pilot on `deepseek-v4-pro` showed that the full run would cost about three times as much there, more than the budget, so the run uses flash; the pilot is not part of the results. Thinking is on at effort `high`, DeepSeek's defaults. In thinking mode DeepSeek fixes the temperature at 1.0, so the three runs of a question can differ; each criterion keeps the majority. Each saved answer keeps the model's thinking, for error analysis.
- **JSON by instruction.** DeepSeek's API cannot hold an answer to a JSON schema, so the instructions ask for a JSON object and nothing else, and `run_eval.py` also reads one inside a code fence or prose. An answer that is still not readable scores 0 on criterion 4, and the grading sheet shows its raw text for criteria 1 to 3.
- **Cost in CNY.** Each answer records its token counts, its price period and its cost at DeepSeek's list prices. Weekdays 9:00-12:00 and 14:00-18:00 Beijing time cost double; other hours, weekends included, are off-peak.
- **Only synthetic data leaves the machine.** The prompts carry this repo's documentation, the table names and the questions; the data itself stays local, where the answers' SQL runs.
- **Reported as measured.** If the ontology adds nothing over the glossary, the results say so.
