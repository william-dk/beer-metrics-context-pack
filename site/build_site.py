"""Export everything the one-page site shows into site/data/*.json.

The page (site/index.html) carries no hand-typed numbers: every volume, count,
score and date it shows is read here from the repository's own sources.

  data/output/synthetic_beer_metrics.duckdb   views from data/metrics.sql
                                              (rebuilt by data/generate.py)
  glossary/glossary.csv, metrics.yaml, open_questions.md, README.md
  ontology/ontology.ttl, competency_queries.sparql
  eval/questions.yaml, rubric.md, results/

Outputs, in site/data/:
  synthetic_weekly_volume.json   screen 1: shipments, depletions, days of inventory
  glossary.json                  screen 2: terms and metric definitions
  ontology_graph.json            screen 3: classes, terms, metrics and relations
  synthetic_eval_results.json    screen 4: scores and side-by-side answers
  site_meta.json                 screen 5: data scope, sources, checks

The output is deterministic: no timestamps, no local paths (every path is
relative to the repo root), sorted wherever a source has no fixed order, and
DuckDB runs on one thread so float sums add up in the same order. A rebuild
with unchanged inputs gives byte-identical files.

SYNTHETIC DATA: every volume, inventory figure and eval result comes from
data/generate.py. Personal portfolio project, not affiliated with
Constellation Brands.

Usage (from the repo root):
  .venv\\Scripts\\python.exe site\\build_site.py           # write site/data/*.json
  .venv\\Scripts\\python.exe site\\build_site.py --check   # exit 1 if site/data is out of date
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import sys
from pathlib import Path

import duckdb
import yaml
from rdflib import RDF, RDFS, BNode, Graph, Literal, URIRef
from rdflib.namespace import OWL, SKOS

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
OUT = SITE / "data"

sys.path.insert(0, str(ROOT / "ontology"))
sys.path.insert(0, str(ROOT / "eval"))
from build_ontology import BM, PREFIXES, split_list, strip_trailing_note  # noqa: E402
from run_eval import CATEGORIES, CONDITIONS, CRITERIA, RUNS, load_questions  # noqa: E402
from run_queries import load_queries, short  # noqa: E402

DATABASE = ROOT / "data" / "output" / "synthetic_beer_metrics.duckdb"
GLOSSARY = ROOT / "glossary" / "glossary.csv"
METRICS = ROOT / "glossary" / "metrics.yaml"
OPEN_QUESTIONS = ROOT / "glossary" / "open_questions.md"
GLOSSARY_README = ROOT / "glossary" / "README.md"
ONTOLOGY = ROOT / "ontology" / "ontology.ttl"
RUBRIC = ROOT / "eval" / "rubric.md"
RESULTS = ROOT / "eval" / "results"

# The public repository; None makes the page show a placeholder instead.
REPO_URL = "https://github.com/william-dk/beer-metrics-context-pack"

# Screen 4 shows these questions side by side, one per kind of ambiguity the
# eval tests (metric, time, dimension).
FEATURED_QUESTIONS = ["A1", "B3", "C1"]
FEATURED_DEFAULT_PAIR = [1, 2]  # conditions shown first: table names only vs + glossary

# The shaded season on the hero chart runs between these two holidays of dim_date.
SEASON = ("Memorial Day", "Labor Day")

# Classes of the governance layer. Their instances (metrics, terms, ...) are
# the graph's nodes, so the classes themselves become the legend.
KIND_OF_CLASS = {"Metric": "metric", "Dimension": "dimension",
                 "GlossaryTerm": "term", "CandidateTerm": "candidate"}
NOT_DRAWN = {"Status"}  # shown as a node attribute instead
FLOWS = ["shipsTo", "sellsTo"]  # drawn as nodes, so metrics can point at them


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def plain(text: str) -> str:
    """Markdown inline -> plain text: links keep their text, emphasis and code marks go."""
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", text)
    return text.replace("`", "").strip()


def md_table(text: str, after: str) -> list[list[str]]:
    """Rows of the first Markdown table after the heading or line `after`."""
    lines = text[text.index(after):].splitlines()[1:]
    rows, started = [], False
    for line in lines:
        if line.startswith("|"):
            started = True
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if not all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
                rows.append(cells)
        elif started:
            break
    return rows[1:]  # without the header row


def num(value, digits: int):
    return None if value is None else round(float(value), digits)


def approx(value: float) -> int:
    """A size quoted as 'about N': nearest 10 below 1,000, else nearest 100."""
    return int(round(value, -1 if value < 1000 else -2))


# ---------------------------------------------------------------------------
# Screen 1: shipments vs depletions and days of inventory (synthetic data)
# ---------------------------------------------------------------------------

def rows_of(con, sql: str) -> list[dict]:
    rel_ = con.sql(sql)
    names = [d[0] for d in rel_.description]
    return [dict(zip(names, row)) for row in rel_.fetchall()]


def weekly(con, metrics: dict) -> dict:
    week_rows = rows_of(con, "SELECT * FROM metrics_by_fiscal_week ORDER BY fiscal_year, fiscal_week")
    weeks = [{
        "fiscal_year": r["fiscal_year"], "fiscal_week": r["fiscal_week"],
        "start": r["week_start"].isoformat(), "end": r["week_end"].isoformat(),
        "calendar_days": r["calendar_days"], "selling_days": r["selling_days"],
        "shipments_ce": num(r["shipments_ce"], 2), "depletions_ce": num(r["depletions_ce"], 2),
        "gap_ce": num(r["ship_depletion_gap_ce"], 2),
        "ending_inventory_ce": num(r["ending_inventory_ce"], 2),
        "days_of_inventory": num(r["days_of_inventory"], 3),
        # metrics.yaml week_53: a 1-2 day stub that counts only in period totals
        "in_chart": r["calendar_days"] == 7,
    } for r in week_rows]

    years = sorted({w["fiscal_year"] for w in weeks})
    totals = []
    for fy in years:
        ws = [w for w in weeks if w["fiscal_year"] == fy]
        last = max(ws, key=lambda w: w["end"])
        totals.append({"fiscal_year": fy, "start": min(w["start"] for w in ws), "end": last["end"],
                       "shipments_ce": num(sum(w["shipments_ce"] for w in ws), 2),
                       "depletions_ce": num(sum(w["depletions_ce"] for w in ws), 2),
                       "ending_inventory_ce": last["ending_inventory_ce"],
                       "ending_days_of_inventory": last["days_of_inventory"]})

    def extreme(fy, key, pick):
        ws = [w for w in weeks if w["fiscal_year"] == fy and w["in_chart"] and w[key] is not None]
        return pick(ws, key=lambda w: w[key])

    by_year = {t["fiscal_year"]: t for t in totals}
    latest, prior = years[-1], years[-2]
    growth = lambda key: num(by_year[latest][key] / by_year[prior][key] - 1, 5)  # noqa: E731
    highlights = {fy: {"peak_build": extreme(fy, "gap_ce", max), "peak_drawdown": extreme(fy, "gap_ce", min),
                       "peak_days_of_inventory": extreme(fy, "days_of_inventory", max),
                       "low_days_of_inventory": extreme(fy, "days_of_inventory", min)} for fy in years}

    holidays = rows_of(con, "SELECT date_key, holiday_name, fiscal_year, fiscal_week FROM dim_date "
                            "WHERE holiday_name IS NOT NULL ORDER BY date_key")
    seasons = []
    for fy in years:
        days = {h["holiday_name"]: h["date_key"].isoformat() for h in holidays if h["fiscal_year"] == fy}
        if all(name in days for name in SEASON):
            seasons.append({"fiscal_year": fy, "start": days[SEASON[0]], "end": days[SEASON[1]],
                            "from": SEASON[0], "to": SEASON[1]})
    quarters = rows_of(con, "SELECT fiscal_year, fiscal_quarter, MIN(date_key) AS start, MAX(date_key) AS end_ "
                            "FROM dim_date GROUP BY ALL ORDER BY ALL")

    m = {x["metric_id"]: x for x in metrics["metrics"]}
    doi = m["days_of_inventory"]
    week53 = next(e for e in m["shipments_volume"]["edge_cases"] if e["id"] == "week_53")
    window = next(e for e in doi["edge_cases"] if e["id"] == "window_choice")
    return {
        "synthetic": True,
        "source": f"{rel(DATABASE)}, view metrics_by_fiscal_week ({rel(ROOT / 'data' / 'metrics.sql')})",
        "unit": metrics["conventions"]["volume_unit"]["id"],
        "unit_label": metrics["conventions"]["volume_unit"]["label"],
        "metrics": {
            key: {"label": m[key]["label"], "status": m[key]["status"],
                  "description": " ".join(m[key]["description"].split())}
            for key in ("shipments_volume", "depletions_volume", "days_of_inventory")
        },
        "days_of_inventory_window": doi["time"]["window"],
        "days_of_inventory_window_rule": " ".join(window["rule"].split()),
        "week_53_rule": " ".join(week53["rule"].split()),
        "fiscal_years": years,
        "latest_fiscal_year": latest,
        "prior_fiscal_year": prior,
        "totals": totals,
        "growth": {"shipments_ce": growth("shipments_ce"), "depletions_ce": growth("depletions_ce")},
        "highlights": {str(fy): {k: {"fiscal_year": w["fiscal_year"], "fiscal_week": w["fiscal_week"]}
                                 for k, w in h.items()} for fy, h in highlights.items()},
        "seasons": seasons,
        "fiscal_quarters": [{"fiscal_year": q["fiscal_year"], "fiscal_quarter": q["fiscal_quarter"],
                             "start": q["start"].isoformat(), "end": q["end_"].isoformat()} for q in quarters],
        "weeks": weeks,
    }


# ---------------------------------------------------------------------------
# Screen 2: glossary
# ---------------------------------------------------------------------------

def source_documents() -> tuple[list[dict], dict[str, str]]:
    """The Sources table of glossary/README.md, and a label for every URL in it."""
    text = GLOSSARY_README.read_text(encoding="utf-8")
    documents, labels = [], {}
    for short_name, document, filed in md_table(text, "## Sources"):
        links = re.findall(r"\[([^\]]+)\]\(([^)]+)\)", document)
        documents.append({"short_name": short_name, "document": plain(document), "filed": filed,
                          "links": [{"label": label, "url": url} for label, url in links]})
        for label, url in links:
            labels[url] = short_name if len(links) == 1 else f"{short_name} ({label})"
    return documents, labels


def status_meanings() -> dict[str, str]:
    text = GLOSSARY_README.read_text(encoding="utf-8")
    return {m.group(1): plain(m.group(2))
            for m in re.finditer(r"^\s*- \*\*(Verified|Draft)\*\*: (.+)$", text, flags=re.MULTILINE)}


def open_questions(term_ids: set[str]) -> list[dict]:
    text = OPEN_QUESTIONS.read_text(encoding="utf-8")
    questions = []
    for qid, question, ask, affects in md_table(text, "# Open questions"):
        terms = re.findall(r"`([a-z_]+)`", affects)
        questions.append({"id": qid, "question": plain(question), "ask": plain(ask),
                          "affects": [t for t in terms if t in term_ids], "affects_text": plain(affects)})
    return questions


def metric_detail(metric: dict) -> dict:
    expr = metric.get("expression", {})
    clean = lambda s: " ".join(str(s).split()) if s is not None else None  # noqa: E731
    return {
        "metric_id": metric["metric_id"],
        "label": metric["label"],
        "status": metric["status"],
        "description": clean(metric["description"]),
        "unit": metric["unit"],
        "grain": metric["grain"],
        "additivity": clean(metric["additivity"]),
        "sql": expr.get("sql"),
        "dax": expr.get("dax", "").strip() or None,
        "formula": expr.get("formula"),
        "components": {k: clean(v) for k, v in metric.get("components", {}).items()},
        "standard_sql": metric.get("standard_sql"),
        "reference_sql": (metric.get("reference_sql") or "").strip() or None,
        "valid_dimensions": metric["dimensions"]["valid"],
        "not_valid_dimensions": [{"dimension": d["dimension"], "why": clean(d["why"])}
                                 for d in metric["dimensions"]["not_valid"]],
        "time": {k: clean(v) for k, v in metric.get("time", {}).items()},
        "edge_cases": [{"id": e["id"], "question": clean(e["question"]), "rule": clean(e["rule"]),
                        "status": e.get("status")} for e in metric.get("edge_cases", [])],
        "derived": [{"id": d["id"], "expression": d["expression"], "meaning": d.get("meaning")}
                    for d in metric.get("derived", [])],
        "source": clean(metric.get("source")),
    }


def glossary(metrics: dict) -> dict:
    rows = read_csv(GLOSSARY)
    ids = {r["term_id"] for r in rows}
    documents, url_labels = source_documents()
    questions = open_questions(ids)
    by_term = {m["term_id"]: m for m in metrics["metrics"]}
    terms = []
    for r in rows:
        confuse = []
        for entry in split_list(r["not_to_confuse_with"]):
            label, note = strip_trailing_note(entry)
            confuse.append({"label": label, "note": note, "term_id": label if label in ids else None})
        urls = [u.strip() for u in r["source_url"].split(";") if u.strip()]
        terms.append({
            "id": r["term_id"], "name": r["name"], "category": r["category"], "status": r["status"],
            "definition": r["definition"], "formula": r["formula"], "grain": r["grain"], "unit": r["unit"],
            "synonyms": split_list(r["synonyms"]), "not_to_confuse_with": confuse,
            "owner": r["owner"], "source": r["source"],
            "sources": [{"url": u, "label": url_labels.get(u, u)} for u in urls],
            "source_excerpt": r["source_excerpt"], "notes": r["notes"],
            "open_questions": [q["id"] for q in questions if r["term_id"] in q["affects"]],
            "metric": metric_detail(by_term[r["term_id"]]) if r["term_id"] in by_term else None,
        })
    categories = list(dict.fromkeys(t["category"] for t in terms))
    return {
        "source": f"{rel(GLOSSARY)}; {rel(METRICS)} {metrics['version']}",
        "metrics_version": str(metrics["version"]),
        "statuses": status_meanings(),
        "categories": categories,
        "documents": documents,
        "open_questions": questions,
        "conventions": {
            "volume_unit": metrics["conventions"]["volume_unit"]["label"],
            "fiscal_year": " ".join(metrics["conventions"]["fiscal_calendar"]["fiscal_year"].split()),
            "fiscal_quarter": metrics["conventions"]["fiscal_calendar"]["fiscal_quarter"],
            "year_over_year": " ".join(metrics["conventions"]["year_over_year"].split()),
        },
        "terms": terms,
    }


# ---------------------------------------------------------------------------
# Screen 3: ontology graph (classes, terms, metrics; no instance data)
# ---------------------------------------------------------------------------

def ontology_graph() -> dict:
    g = Graph()
    g.parse(ONTOLOGY, format="turtle")
    curie = lambda node: short(node)  # noqa: E731
    text = lambda node, prop: next((str(o) for o in g.objects(node, prop)), None)  # noqa: E731
    texts = lambda node, prop: sorted(str(o) for o in g.objects(node, prop))  # noqa: E731

    def count_instances(cls) -> int:
        classes = {cls, *g.transitive_subjects(RDFS.subClassOf, cls)}
        return len({s for c in classes for s in g.subjects(RDF.type, c)})

    bm_classes = sorted((c for c in g.subjects(RDF.type, OWL.Class) if str(c).startswith(str(BM))), key=str)
    local = lambda node: str(node)[len(str(BM)):]  # noqa: E731
    nodes, kinds = {}, {}
    for cls in bm_classes:
        name = local(cls)
        if name in KIND_OF_CLASS:
            kinds[KIND_OF_CLASS[name]] = {"id": KIND_OF_CLASS[name], "class": curie(cls),
                                          "label": text(cls, RDFS.label), "comment": text(cls, RDFS.comment),
                                          "count": count_instances(cls)}
            continue
        if name in NOT_DRAWN:
            continue
        superclass = next((curie(o) for o in g.objects(cls, RDFS.subClassOf) if str(o).startswith(str(BM))), None)
        nodes[curie(cls)] = {"id": curie(cls), "kind": "class", "label": text(cls, RDFS.label),
                             "comment": text(cls, RDFS.comment), "subclass_of": superclass,
                             "instances": count_instances(cls)}
    kinds["class"] = {"id": "class", "class": "owl:Class", "label": "Class",
                      "comment": "An entity type of the three-tier chain or the fiscal calendar. Its instances "
                                 "(SKUs, distributors, states, fiscal weeks) are left out of the graph.",
                      "count": len(nodes)}

    relations = {}
    for prop in g.subjects(RDF.type, OWL.ObjectProperty):
        relations[curie(prop)] = {"id": curie(prop), "label": text(prop, RDFS.label),
                                  "comment": text(prop, RDFS.comment),
                                  "domain": curie(next(g.objects(prop, RDFS.domain), None)),
                                  "range": curie(next(g.objects(prop, RDFS.range), None))}
    relations["rdfs:subClassOf"] = {"id": "rdfs:subClassOf", "label": "subclass of", "comment": None,
                                    "domain": "owl:Class", "range": "owl:Class"}
    relations["rdfs:seeAlso"] = {"id": "rdfs:seeAlso", "label": "see also", "comment": None,
                                 "domain": None, "range": None}

    for flow in FLOWS:
        prop = BM[flow]
        r = relations[curie(prop)]
        nodes[curie(prop)] = {"id": curie(prop), "kind": "flow", "label": r["label"], "comment": r["comment"],
                              "domain": r["domain"], "range": r["range"]}
    kinds["flow"] = {"id": "flow", "class": "owl:ObjectProperty", "label": "Flow",
                     "comment": "A movement of beer between two tiers, drawn as a node so that each volume "
                                "metric can point at the flow it measures.",
                     "count": len(FLOWS)}

    status_of = lambda node: next((text(o, RDFS.label) for o in g.objects(node, BM.status)), None)  # noqa: E731
    for cls_name, kind in KIND_OF_CLASS.items():
        for s in g.subjects(RDF.type, BM[cls_name]):
            node = {"id": curie(s), "kind": kind, "status": status_of(s)}
            if kind in ("term", "candidate"):
                node["label"] = text(s, SKOS.prefLabel)
                node["comment"] = text(s, SKOS.definition) or text(s, SKOS.scopeNote)
                node["synonyms"] = texts(s, SKOS.altLabel)
            else:
                node["label"] = text(s, RDFS.label)
                node["comment"] = text(s, RDFS.comment)
            attributes = {}
            for prop in ("formula", "unit", "grain", "additivity", "owner", "source", "powerBIMeasure", "tableName"):
                value = text(s, BM[prop])
                if value:
                    attributes[prop] = value
            node["attributes"] = attributes
            node["links"] = texts(s, RDFS.seeAlso)
            node["links"] = [u for u in node["links"] if not u.startswith(str(PREFIXES["term"]))]
            if kind == "term":
                node["category"] = next((text(c, SKOS.prefLabel) for c in g.subjects(SKOS.member, s)), None)
            nodes[node["id"]] = node

    # Reasons attached to statements (owl:Axiom annotations), e.g. why a metric
    # cannot be split by a dimension.
    reasons = {}
    for axiom in g.subjects(RDF.type, OWL.Axiom):
        key = (curie(g.value(axiom, OWL.annotatedSource)), curie(g.value(axiom, OWL.annotatedProperty)),
               curie(g.value(axiom, OWL.annotatedTarget)))
        reasons[key] = text(axiom, RDFS.comment)

    edges, seen = [], set()

    def add(source, relation, target, directed=True):
        if source not in nodes or target not in nodes or source == target:
            return
        key = (source, relation, target) if directed else (min(source, target), relation, max(source, target))
        if key in seen:
            return
        seen.add(key)
        edges.append({"id": f"e{len(edges) + 1}", "source": key[0], "target": key[2], "relation": relation,
                      "directed": directed, "reason": reasons.get((source, relation, target))})

    # Class level: domain -> range of each object property between drawn classes.
    for r in sorted(relations.values(), key=lambda r: r["id"]):
        if r["id"] in (f"bm:{f}" for f in FLOWS):
            add(r["domain"], r["id"], r["id"])   # Supplier -> ships to
            add(r["id"], r["id"], r["range"])    # ships to -> Distributor
        elif r["domain"] in nodes and r["range"] in nodes:
            add(r["domain"], r["id"], r["range"])
    for n in list(nodes.values()):
        if n.get("subclass_of"):
            add(n["id"], "rdfs:subClassOf", n["subclass_of"])

    # Instance level: statements between drawn nodes.
    for s, p, o in sorted(g, key=lambda t: tuple(str(x) for x in t)):
        if isinstance(s, BNode) or isinstance(o, (BNode, Literal)):
            continue
        sc, pc, oc = curie(s), curie(p), curie(o)
        if sc in nodes and oc in nodes and nodes[sc]["kind"] != "class":
            if pc == "bm:notToConfuseWith":
                add(sc, pc, oc, directed=False)
            elif pc in relations and pc != "bm:hasGrain":   # grain is listed in the details instead
                add(sc, pc, oc)

    for n in nodes.values():
        if n["kind"] == "metric":
            n["grain_dimensions"] = sorted(curie(o) for o in g.objects(URIRef(expand(n["id"])), BM.hasGrain))

    used = {e["relation"] for e in edges}
    queries = []
    for q in load_queries():
        result = g.query(q["sparql"])
        columns = [str(v) for v in result.vars]
        rows = [[short(row[c]) for c in columns] for row in result]
        mentioned = set(re.findall(r"\b[a-z]+:[A-Za-z_][A-Za-z0-9_]*", q["sparql"]))
        highlight = {cell for row in rows for cell in row if cell in nodes} | (mentioned & set(nodes))
        for r in relations.values():  # a class-level relation named in the query
            if r["id"] in mentioned and r["domain"] in nodes and r["range"] in nodes:
                highlight |= {r["domain"], r["range"]}
        queries.append({"id": f"CQ{q['n']}", "question": q["question"], "notes": q["notes"],
                        "sparql": q["sparql"], "columns": columns, "rows": rows,
                        "highlight": sorted(highlight)})

    return {
        "source": rel(ONTOLOGY),
        "triples": len(g),
        "left_out": "Instances of the classes (SKUs, brands, distributors, states, retail channels, "
                    "fiscal years, quarters and weeks) and the hasGrain statements, which the details panel lists.",
        "kinds": [kinds[k] for k in ("class", "flow", "metric", "dimension", "term", "candidate")],
        "relations": [r for r in sorted(relations.values(), key=lambda r: r["id"]) if r["id"] in used],
        "nodes": sorted(nodes.values(), key=lambda n: (n["kind"], n["id"])),
        "edges": edges,
        "queries": queries,
    }


def expand(curie_: str) -> str:
    prefix, name = curie_.split(":", 1)
    return str(PREFIXES[prefix]) + name


# ---------------------------------------------------------------------------
# Screen 4: AI eval
# ---------------------------------------------------------------------------

def eval_results() -> dict:
    questions = load_questions()
    scores = read_csv(RESULTS / "scores.csv")
    answers = read_csv(RESULTS / "answers.csv")
    sheet = {r["answer_id"]: r for r in read_csv(RESULTS / "grading_sheet.csv")}
    manifest = json.loads((RESULTS / "run_manifest.json").read_text(encoding="utf-8"))
    summary = (RESULTS / "summary.md").read_text(encoding="utf-8")

    headline = summary.split("\n\n")[1].strip()
    notes = [plain(line[2:]) for line in summary.splitlines() if line.startswith("- ")]
    grader = re.search(r"graded by hand against .+? by (.+?), from a sheet", summary)
    grader = plain(grader.group(1)) if grader else None

    raw = {}
    for path in sorted((RESULTS / "raw").glob("*.json")):
        d = json.loads(path.read_text(encoding="utf-8"))
        raw[(d["question_id"], d["condition"], d["run"])] = d

    conditions = sorted({int(r["condition"]) for r in scores})
    criteria_rows = md_table(RUBRIC.read_text(encoding="utf-8"), "# Grading rubric")
    criteria = []
    for key, label in CRITERIA.items():
        number, name = label.split(". ", 1)
        row = next(r for r in criteria_rows if r[0] == number)
        criteria.append({"id": key, "number": int(number), "name": name, "rule": plain(row[2]),
                         "scored_by": plain(row[3])})

    def prompt_tokens(c: int) -> list[int]:
        return [d["usage"]["input_tokens"] + (d["usage"].get("cache_read_input_tokens") or 0)
                + (d["usage"].get("cache_creation_input_tokens") or 0)
                for (_, cond, _), d in raw.items() if cond == c]

    per_question = len(CRITERIA)
    cond_out = []
    for c in conditions:
        rows = [r for r in scores if int(r["condition"]) == c]
        tokens = prompt_tokens(c)
        cond_out.append({
            "id": c, "label": CONDITIONS[c], "total": sum(int(r["total"]) for r in rows),
            "criteria": {k: sum(int(r[k]) for r in rows) for k in CRITERIA},
            "prompt_tokens": {"min": min(tokens), "max": max(tokens), "about": approx(statistics.median(tokens))},
            "answers": len(tokens),
        })

    q_out = []
    for q in questions:
        cells = {}
        for r in scores:
            if r["question_id"] == q["id"]:
                cells[r["condition"]] = {k: int(r[k]) for k in (*CRITERIA, "total")}
        q_out.append({"id": q["id"], "category": q["category"], "category_label": CATEGORIES[q["category"]],
                      "question": q["question"], "ambiguity": " ".join(q["ambiguity"].split()),
                      "governed_answer": " ".join(q["governed_answer"].split()),
                      "rubric": {k: " ".join(v.split()) for k, v in q["rubric"].items()},
                      "scores": cells})

    featured = []
    for qid in FEATURED_QUESTIONS:
        by_condition = {}
        for a in sorted((a for a in answers if a["question_id"] == qid),
                        key=lambda a: (int(a["condition"]), int(a["run"]))):
            s = sheet[a["answer_id"]]
            d = raw[(qid, int(a["condition"]), int(a["run"]))]
            by_condition.setdefault(a["condition"], []).append({
                "run": int(a["run"]), "answer_id": a["answer_id"], "reply": a["reply"], "sql": a["sql"],
                "sql_status": a["sql_status"], "sql_error": a["sql_error"] or None,
                "result_preview": a["result_preview"], "result_rows": int(a["result_rows"] or 0),
                "grades": {"c1_metric": int(s["c1_metric"]), "c2_time": int(s["c2_time"]),
                           "c3_ambiguity": int(s["c3_ambiguity"]), "c4_number": int(a["c4_number"])},
                "c4_matched": a["c4_matched"] or None,
                "grader_notes": s["grader_notes"] or None,
                "output_tokens": d["usage"]["output_tokens"],
            })
        featured.append({"question_id": qid, "answers": by_condition})

    return {
        "synthetic": True,
        "source": f"{rel(RESULTS)}/ (scores.csv, summary.md, answers.csv, grading_sheet.csv, raw/); "
                  f"{rel(ROOT / 'eval' / 'questions.yaml')}; {rel(RUBRIC)}",
        "headline": plain(headline),
        "notes": notes,
        "grader": grader,
        "review_pending": bool(grader and re.search(r"first pass|to be reviewed", grader)),
        "model": manifest["model"], "thinking": manifest["thinking"], "effort": manifest["effort"],
        "started_at": manifest["started_at"],
        "runs": RUNS,
        "question_count": len(questions),
        "max_per_question": per_question,
        "max_total": per_question * len(questions),
        "conditions": cond_out,
        "criteria": criteria,
        "categories": CATEGORIES,
        "questions": q_out,
        "featured": featured,
        "featured_default_pair": FEATURED_DEFAULT_PAIR,
    }


# ---------------------------------------------------------------------------
# Screen 5: method and disclaimers
# ---------------------------------------------------------------------------

def site_meta(con, metrics: dict) -> dict:
    one = lambda sql: con.sql(sql).fetchall()[0]  # noqa: E731
    first, last, days = one("SELECT MIN(date_key), MAX(date_key), COUNT(*) FROM dim_date")
    documents, _ = source_documents()
    return {
        "project": "Beer Metrics Context Pack",
        "repo_url": REPO_URL,
        "synthetic": True,
        "data": {
            "database": rel(DATABASE),
            "first_date": first.isoformat(), "last_date": last.isoformat(), "days": days,
            "fiscal_years": [r[0] for r in con.sql("SELECT DISTINCT fiscal_year FROM dim_date ORDER BY 1").fetchall()],
            "skus": one("SELECT COUNT(*) FROM dim_product")[0],
            "brands": one("SELECT COUNT(DISTINCT brand) FROM dim_product")[0],
            "brand_families": one("SELECT COUNT(DISTINCT brand_family) FROM dim_product")[0],
            "distributors": one("SELECT COUNT(*) FROM dim_distributor")[0],
            "distributor_states": one("SELECT COUNT(DISTINCT state_code) FROM dim_distributor")[0],
            "retail_channels": one("SELECT COUNT(*) FROM dim_channel")[0],
            "shipment_rows": one("SELECT COUNT(*) FROM fact_shipments")[0],
            "depletion_rows": one("SELECT COUNT(*) FROM fact_depletions")[0],
        },
        "documents": documents,
        "checks": [{"id": c["id"], "rule": c["rule"]} for c in metrics["checks"]],
        "inputs": [rel(p) for p in (DATABASE, ROOT / "data" / "metrics.sql", GLOSSARY, METRICS, OPEN_QUESTIONS,
                                    GLOSSARY_README, ONTOLOGY, ROOT / "ontology" / "competency_queries.sparql",
                                    ROOT / "eval" / "questions.yaml", RUBRIC, RESULTS)],
    }


# ---------------------------------------------------------------------------

def build() -> dict[str, dict]:
    if not DATABASE.exists():
        raise SystemExit(f"{rel(DATABASE)} not found: run data/generate.py first")
    metrics = yaml.safe_load(METRICS.read_text(encoding="utf-8"))
    # One thread: a parallel SUM over floats can differ in the last bit from run to run.
    con = duckdb.connect(str(DATABASE), read_only=True, config={"threads": 1})
    try:
        return {
            "synthetic_weekly_volume.json": weekly(con, metrics),
            "glossary.json": glossary(metrics),
            "ontology_graph.json": ontology_graph(),
            "synthetic_eval_results.json": eval_results(),
            "site_meta.json": site_meta(con, metrics),
        }
    finally:
        con.close()


def serialize(obj: dict) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=1) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="change nothing; exit 1 if site/data is out of date")
    args = parser.parse_args()

    outputs = {name: serialize(obj).encode("utf-8") for name, obj in build().items()}
    stale = [name for name, data in outputs.items()
             if not (OUT / name).exists() or (OUT / name).read_bytes() != data]
    if args.check:
        for name in stale:
            print(f"OUT OF DATE: site/data/{name}; run site/build_site.py")
        if not stale:
            print(f"ok: site/data is current ({len(outputs)} files)")
        return 1 if stale else 0
    OUT.mkdir(exist_ok=True)
    for name, data in outputs.items():
        if name in stale:
            (OUT / name).write_bytes(data)  # UTF-8, LF line ends
        print(f"{'wrote' if name in stale else 'same '} site/data/{name} ({len(data):,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
