"""Run the six competency questions against ontology.ttl.

Runs every query in competency_queries.sparql with rdflib, prints the results,
checks each answer against the source files directly (glossary.csv,
metrics.yaml, the synthetic database), and writes two generated blocks into
README.md: a summary of the ontology's classes and relations with instance
counts, and the query results.

Usage (from the repo root):
  .venv\\Scripts\\python.exe ontology\\run_queries.py          # run, check, update README.md
  .venv\\Scripts\\python.exe ontology\\run_queries.py --check  # exit 1 if a check fails or
                                                             # README.md is out of date
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

import duckdb
import yaml
from rdflib import Graph, URIRef
from rdflib.namespace import OWL, RDFS

from build_ontology import (BM, CLASSES, DATABASE, GLOSSARY, METRICS, OBJECT_PROPERTIES,
                            OUTPUT as ONTOLOGY, PREFIXES)

HERE = Path(__file__).resolve().parent
QUERIES = HERE / "competency_queries.sparql"
README = HERE / "README.md"
NOTE = "(written by run_queries.py; do not edit by hand)"
MARKERS = {
    "summary": (f"<!-- ontology-summary:start {NOTE} -->", "<!-- ontology-summary:end -->"),
    "results": (f"<!-- competency-results:start {NOTE} -->", "<!-- competency-results:end -->"),
}


def load_queries() -> list[dict]:
    """Split the .sparql file at each '# CQn: question' line."""
    text = QUERIES.read_text(encoding="utf-8")
    parts = re.split(r"^# CQ(\d+): (.+)$", text, flags=re.MULTILINE)
    queries = []
    for number, question, body in zip(parts[1::3], parts[2::3], parts[3::3]):
        lines = body.strip("\n").splitlines()
        notes = [line[1:].strip() for line in lines if line.startswith("#")]
        sparql = "\n".join(line for line in lines if not line.startswith("#")).strip()
        queries.append({"n": int(number), "question": question.strip(),
                        "notes": " ".join(n for n in notes if n), "sparql": sparql})
    if [q["n"] for q in queries] != list(range(1, 7)):
        raise ValueError(f"expected CQ1..CQ6 in {QUERIES.name}")
    return queries


def short(value) -> str:
    if value is None:
        return ""
    if isinstance(value, URIRef):
        text = str(value)
        for prefix, ns in PREFIXES.items():
            if text.startswith(str(ns)):
                return f"{prefix}:{text[len(str(ns)):]}"
        return text
    text = str(value)
    if " | " in text:  # GROUP_CONCAT output: order is not guaranteed, so sort it
        text = ", ".join(sorted(text.split(" | ")))
    return text


def run(graph: Graph, queries: list[dict]) -> dict[int, dict]:
    results = {}
    for q in queries:
        rows = graph.query(q["sparql"])
        columns = [str(v) for v in rows.vars]
        results[q["n"]] = {
            "columns": columns,
            "rows": [[short(row[c]) for c in columns] for row in rows],
        }
    return results


def expectations(results: dict[int, dict]) -> list[str]:
    """Check each answer against the sources, not against the ontology."""
    def column(n: int, name: str) -> list[str]:
        i = results[n]["columns"].index(name)
        return [row[i] for row in results[n]["rows"]]

    def row_by(n: int, key: str, value: str) -> dict:
        cols = results[n]["columns"]
        for row in results[n]["rows"]:
            if row[cols.index(key)] == value:
                return dict(zip(cols, row))
        return {}

    spec = yaml.safe_load(METRICS.read_text(encoding="utf-8"))
    with GLOSSARY.open(encoding="utf-8", newline="") as f:
        terms = list(csv.DictReader(f))
    con = duckdb.connect(str(DATABASE), read_only=True)
    sku06_family = con.sql(
        "SELECT brand_family FROM dim_product WHERE sku_id = 'SKU06'").fetchall()[0][0]
    con.close()
    doi = next(m for m in spec["metrics"] if m["metric_id"] == "days_of_inventory")

    failures = []

    def expect(ok: bool, message: str) -> None:
        if not ok:
            failures.append(message)

    cq1 = set(column(1, "metric"))
    expect({"metric:depletions_volume", "metric:days_of_inventory"} <= cq1,
           "CQ1: depletions_volume and days_of_inventory depend on distributor data")
    expect("metric:shipments_volume" not in cq1,
           "CQ1: shipments_volume is the supplier's own data")
    cq2 = set(column(2, "input"))
    expected_cq2 = {f"metric:{k}" for k in doi["components"]} | {
        "metric:depletions_volume", "metric:shipments_volume"}
    expect(cq2 == expected_cq2, f"CQ2: expected {sorted(expected_cq2)}, got {sorted(cq2)}")
    cq3 = set(column(3, "term"))
    expect({"term:shipments", "term:depletions", "term:net_sales"} <= cq3,
           "CQ3: 'sales' must reach shipments, depletions and net sales")
    expect(column(4, "brand_family") == [sku06_family],
           f"CQ4: dim_product says SKU06 is in {sku06_family}")
    expect(row_by(5, "metric", "metric:depletions_volume").get("by_retail_channel") == "yes",
           "CQ5: depletions_volume can be split by retail channel")
    for metric_id in ("shipments_volume", "days_of_inventory"):
        expect(row_by(5, "metric", f"metric:{metric_id}").get("by_retail_channel") == "no",
               f"CQ5: {metric_id} cannot be split by retail channel")
    expect(len(column(5, "metric")) == len(set(column(5, "metric"))),
           "CQ5: one row per metric")
    drafts = {f"term:{t['term_id']}" for t in terms if t["status"] == "Draft"}
    expect(set(column(6, "term")) == drafts,
           f"CQ6: glossary.csv has Draft terms {sorted(drafts)}")
    for n, result in results.items():
        expect(bool(result["rows"]), f"CQ{n}: no rows")
    return failures


def table(columns: list[str], rows: list[list[str]]) -> list[str]:
    out = ["| " + " | ".join(columns) + " |", "|" + " --- |" * len(columns)]
    out += ["| " + " | ".join(str(c).replace("|", "\\|") for c in row) + " |" for row in rows]
    return out


def summary(graph: Graph) -> str:
    """Classes with instance counts and relations with link counts, from the graph."""
    labels = {BM[local]: label for local, label, *_ in CLASSES}

    def name(node) -> str:
        return labels.get(node) or short(node)

    class_rows = []
    for i, (local, label, comment, parent) in enumerate(CLASSES):
        count = len(set(graph.query(
            "SELECT ?i WHERE { ?i a/rdfs:subClassOf* ?c }",
            initBindings={"c": BM[local]}, initNs={"rdfs": RDFS})))
        kind = "core" if i < 9 else "helper"
        class_rows.append([f"`bm:{local}`", label, kind, f"{count:,}", comment])
    relation_rows = []
    for local, label, domain, rng, _ in OBJECT_PROPERTIES:
        links = len(list(graph.triples((None, BM[local], None))))
        relation_rows.append([f"`bm:{local}`", label, name(domain) if domain else "any",
                              name(rng), f"{links:,}"])
    out = [MARKERS["summary"][0], "",
           f"{len(graph):,} triples. Instances counted with their subclasses.", "",
           "**Classes**", ""]
    out += table(["Class", "Label", "Kind", "Instances", "Meaning"], class_rows)
    out += ["", "**Relations**", ""]
    out += table(["Property", "Label", "From", "To", "Links in the data"], relation_rows)
    out += ["", MARKERS["summary"][1]]
    return "\n".join(out)


def results_markdown(queries: list[dict], results: dict[int, dict]) -> str:
    out = [MARKERS["results"][0], ""]
    for q in queries:
        result = results[q["n"]]
        out += [f"### CQ{q['n']}. {q['question']}", ""]
        if q["notes"]:
            out += [q["notes"], ""]
        out += table(result["columns"], result["rows"])
        out += ["", "<details><summary>SPARQL</summary>", "", "```sparql", q["sparql"], "```",
                "", "</details>", ""]
    out.append(MARKERS["results"][1])
    return "\n".join(out)


def replace_block(text: str, key: str, block: str) -> str:
    start, end = MARKERS[key]
    if start not in text or end not in text:
        raise ValueError(f"{README.name} has no {key} markers")
    return text[:text.index(start)] + block + text[text.index(end) + len(end):]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true",
                        help="do not write README.md; exit 1 if it is out of date")
    args = parser.parse_args()

    graph = Graph().parse(ONTOLOGY, format="turtle")
    queries = load_queries()
    results = run(graph, queries)
    for q in queries:
        result = results[q["n"]]
        print(f"\nCQ{q['n']}. {q['question']}  ({len(result['rows'])} rows)")
        for row in result["rows"]:
            print("  " + " | ".join(row))

    failures = expectations(results)
    print()
    for failure in failures:
        print(f"FAIL {failure}")
    if not failures:
        print("ok: all six answers agree with the sources")

    readme = README.read_text(encoding="utf-8")
    updated = replace_block(readme, "summary", summary(graph))
    updated = replace_block(updated, "results", results_markdown(queries, results))
    if args.check:
        if updated != readme:
            print(f"OUT OF DATE: {README.name} differs from the ontology; run ontology/run_queries.py")
            return 1
        print(f"ok: {README.name} is current")
    elif updated != readme:
        README.write_text(updated, encoding="utf-8", newline="\n")
        print(f"updated {README.name}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
