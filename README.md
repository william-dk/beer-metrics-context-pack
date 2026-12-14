# Beer Metrics Context Pack

> **Personal portfolio project, not affiliated with Constellation Brands.** Definitions come from the company's public SEC filings. Every distributor, volume and transaction in this repository is **synthetic**.

"How much Modelo did we sell last year?" has two correct answers. **Shipments** count what the brewer sold to distributors, the volume behind net sales. **Depletions** count what distributors sold on to retailers. The two can move in opposite directions in the same quarter. With a fiscal year that starts on March 1, "last year" is ambiguous too.

This repository is a small business-context pack for Constellation Brands' beer metrics. It defines the terms once, from the public filings, and carries the same definitions, under the same IDs, into SQL, a Power BI semantic model, an ontology and an AI eval. Checks fail when the SQL, the Power BI measures or the ontology drift from the definitions.

**The one-page tour:** [william-dk.github.io/beer-metrics-context-pack](https://william-dk.github.io/beer-metrics-context-pack/)

## Run it

Windows, Python 3.14:

```powershell
py -3.14 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe data\generate.py
.venv\Scripts\python.exe checks\run_checks.py
```

After setup, the project is two commands:
- The first builds the synthetic data, in about 15 seconds.
- The second runs all 27 checks, in about 15 seconds.

On macOS or Linux, use `python3.14 -m venv .venv` and `.venv/bin/python`.

Neither command needs Power BI or an API key:
- The Power BI results that the checks compare against are committed in [`checks/powerbi/`](checks/powerbi/).
- The eval checks make no API calls.

## What's inside

| Folder | Module | Contents |
| --- | --- | --- |
| [`glossary/`](glossary/) | A. Business glossary | 16 terms in a CSV whose fields follow the structure of an Atlan business glossary. Three metrics in `metrics.yaml`, with grain, valid dimensions, SQL and DAX. Ten open questions the filings can't answer. Each definition names its source in a filing, down to the page, or is labeled as inferred. |
| [`data/`](data/) | B. Star schema and synthetic data | A DuckDB star schema at daily grain, a generator with a fixed seed, and the standard SQL for each metric. |
| [`semantic_model/`](semantic_model/) | C. Semantic model | A Power BI project saved as TMDL text. Measure descriptions are written from the glossary, the model documentation is generated, and the checks compare the measures with the SQL. |
| [`ontology/`](ontology/) | D. Ontology | The three-tier distribution chain and the metrics in Turtle (RDFS, OWL, SKOS), built from the glossary and the data, with six SPARQL competency questions. |
| [`eval/`](eval/) | E. AI eval | 12 ambiguous questions, each asked with four different contexts and three runs per context. The rubric, every raw answer and every grade are included. |
| [`site/`](site/) | Website | The one-page tour in five screens. [`build_site.py`](site/build_site.py) exports everything the page shows from the repository's own sources, and GitHub Pages serves the folder as it is. |
| [`checks/`](checks/) | Checks | One script runs all 27 checks: SQL assertions, metric contracts, Power BI against SQL, the ontology, the eval and the site data. |

## One ID in every layer

The term `depletions` and its metric `depletions_volume` keep the same identifiers everywhere:

| Layer | Where they appear |
| --- | --- |
| Glossary | Term `depletions` in [`glossary.csv`](glossary/glossary.csv); metric `depletions_volume` in [`metrics.yaml`](glossary/metrics.yaml) |
| SQL | View `depletions_volume_daily` in [`metrics.sql`](data/metrics.sql) |
| Power BI | Measure `Depletion Volume`, whose description quotes the glossary term `depletions` |
| Ontology | `term:depletions` and `metric:depletions_volume` in [`ontology.ttl`](ontology/ontology.ttl) |
| Checks | The `depletions_volume` contract in [`run_checks.py`](checks/run_checks.py): the SQL, the DAX and the view must agree |

## What the AI eval found

<!-- eval-summary:start (written by eval/run_eval.py score; do not edit by hand) -->

On 12 ambiguous questions, adding the glossary raised the score from 20 to 46 (of 48). Adding the ontology on top of the glossary left the score unchanged at 46. In the other order, adding the ontology alone raised the score from 20 to 46, and adding the glossary on top of it left the score unchanged at 46.

| Context given to the model | Score, of 48 |
| --- | ---: |
| 1. Table and column names | 20 |
| 2. + Glossary | 46 |
| 3. + Glossary + ontology | 46 |
| 4. + Ontology only | 46 |

DeepSeek `deepseek-flash`, 3 runs per question and context. Criteria 1-3 graded by Claude (Opus 5.5) as a blind first pass, to be reviewed by the author. Illustrative, not a benchmark: 12 questions written by the author, one model, synthetic data. Method, per-question scores and every answer: [eval/README.md](eval/README.md).

<!-- eval-summary:end -->

## Limits

- **The data is synthetic.** Volumes are far below the company's. Year-over-year changes match the filings in direction but are deliberately different in size.
- **"Verified" means checked against public filings**, not certified by the company. Terms the filings don't define are marked Draft, and [`open_questions.md`](glossary/open_questions.md) says who should confirm them.
- **The eval is illustrative, not a benchmark.** It has 12 questions written by the author and tests one model.
