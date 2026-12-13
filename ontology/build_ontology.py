"""Build ontology/ontology.ttl from the glossary and the synthetic star schema.

SYNTHETIC DATA: the instance data (SKUs, distributors, periods...) comes from
the synthetic database that data/generate.py builds.

Sources, read only:
  glossary/glossary.csv     glossary terms (SKOS concepts) and candidate terms
  glossary/metrics.yaml     metrics, their grain, dimensions and derivations
  data/output/synthetic_beer_metrics.duckdb
                            brand families, brands, SKUs, distributors, states,
                            retail channels and fiscal periods

The schema (classes and properties) is declared below. No instance is typed by
hand: rerun this script whenever the glossary or the data changes. The output
is deterministic, so `--check` can tell whether ontology.ttl is current.

Usage (from the repo root):
  .venv\\Scripts\\python.exe ontology\\build_ontology.py          # write ontology.ttl
  .venv\\Scripts\\python.exe ontology\\build_ontology.py --check  # exit 1 if out of date
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from decimal import Decimal
from pathlib import Path

import duckdb
import yaml
from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.compare import isomorphic
from rdflib.namespace import DCTERMS, OWL, RDF, RDFS, SKOS, XSD

ROOT = Path(__file__).resolve().parent.parent
GLOSSARY = ROOT / "glossary" / "glossary.csv"
METRICS = ROOT / "glossary" / "metrics.yaml"
DATABASE = ROOT / "data" / "output" / "synthetic_beer_metrics.duckdb"
OUTPUT = Path(__file__).resolve().parent / "ontology.ttl"

ONTOLOGY_VERSION = "0.1.0"
BASE = "https://example.org/beer-metrics/"
ONTOLOGY_IRI = URIRef(BASE + "ontology")

BM = Namespace(BASE + "ontology#")
TERM = Namespace(BASE + "term/")
METRIC = Namespace(BASE + "metric/")
DIM = Namespace(BASE + "dimension/")
SUPPLIER = Namespace(BASE + "supplier/")
FAMILY = Namespace(BASE + "family/")
BRAND = Namespace(BASE + "brand/")
SKU = Namespace(BASE + "sku/")
DISTRIBUTOR = Namespace(BASE + "distributor/")
STATE = Namespace(BASE + "state/")
CHANNEL = Namespace(BASE + "channel/")
PERIOD = Namespace(BASE + "period/")

# Prefixes in the order they appear in the file.
PREFIXES = {
    "bm": BM, "term": TERM, "metric": METRIC, "dim": DIM,
    "supplier": SUPPLIER, "family": FAMILY, "brand": BRAND, "sku": SKU,
    "distributor": DISTRIBUTOR, "state": STATE, "channel": CHANNEL, "period": PERIOD,
    "dcterms": DCTERMS, "owl": OWL, "rdf": RDF, "rdfs": RDFS, "skos": SKOS, "xsd": XSD,
}

# ---------------------------------------------------------------------------
# Schema. Nine core entities (the first nine classes) plus helper classes.
# ---------------------------------------------------------------------------

CLASSES = [  # (local name, label, comment, superclass)
    ("Supplier", "Supplier",
     "The brand owner: brews and imports the beer and ships it to distributors.", None),
    ("BrandFamily", "Brand family",
     "A group of brands sold under one name, such as the Modelo Brand Family "
     "(dim_product.brand_family).", None),
    ("Brand", "Brand", "One brand within a brand family, such as Modelo Especial.", None),
    ("SKU", "SKU",
     "The smallest unit sold: one brand in one package. Carries the case-equivalent "
     "conversion factor.", None),
    ("Distributor", "Distributor",
     "The middle tier: a wholesaler that buys from the supplier and sells to "
     "retailers. Every distributor in this project is fictional.", None),
    ("Retailer", "Retailer",
     "The consumer-facing tier: on-premise or off-premise accounts that buy from "
     "distributors. The synthetic data identifies retailers only by retail channel, "
     "so this class has no instances.", None),
    ("FiscalPeriod", "Fiscal period",
     "A span of the fiscal calendar, which runs from March 1 to the last day of "
     "February.", None),
    ("Metric", "Metric",
     "A computable measure with a formula, a grain and a unit, defined in "
     "glossary/metrics.yaml.", None),
    ("GlossaryTerm", "Glossary term",
     "A governed business term from glossary/glossary.csv.", SKOS.Concept),
    ("FiscalYear", "Fiscal year", "March 1 to the last day of February, named for the year it ends in.",
     "FiscalPeriod"),
    ("FiscalQuarter", "Fiscal quarter", "Q1 Mar-May, Q2 Jun-Aug, Q3 Sep-Nov, Q4 Dec-Feb.",
     "FiscalPeriod"),
    ("FiscalWeek", "Fiscal week",
     "A 7-day bucket counted from March 1. Week 53 is a 1-day stub (2 days in leap "
     "years). Weeks 14, 27 and 40 straddle two fiscal quarters.", "FiscalPeriod"),
    ("State", "State", "A U.S. state or D.C. (dim_geography).", None),
    ("RetailChannel", "Retail channel",
     "A type of retail account, such as Grocery or Bar & Restaurant, with its "
     "premise type (dim_channel).", None),
    ("Dimension", "Dimension",
     "A dimension table of the star schema that metrics can be grouped by.", None),
    ("Status", "Status", "Governance status of a term or metric: Draft, Verified or Deprecated.",
     None),
    ("CandidateTerm", "Candidate term",
     "A term that glossary.csv says people confuse with a glossary term, but that "
     "is not in the glossary itself.", SKOS.Concept),
]

OBJECT_PROPERTIES = [  # (local name, label, domain, range, comment)
    # Product hierarchy
    ("supplies", "supplies", BM.Supplier, BM.BrandFamily,
     "The supplier brews or imports the brand family."),
    ("inBrandFamily", "in brand family", BM.Brand, BM.BrandFamily, None),
    ("ofBrand", "of brand", BM.SKU, BM.Brand, None),
    # The two flows of the three-tier system
    ("shipsTo", "ships to", BM.Supplier, BM.Distributor,
     "Flow 1 of the three-tier system, recorded by the supplier. "
     "Measured by shipments_volume (sell-in)."),
    ("sellsTo", "sells to", BM.Distributor, BM.Retailer,
     "Flow 2 of the three-tier system, made by the distributor. "
     "Measured by depletions_volume (sell-through)."),
    ("operatesIn", "operates in", BM.Distributor, BM.State, None),
    ("inChannel", "in channel", BM.Retailer, BM.RetailChannel, None),
    # Metrics
    ("measuresFlow", "measures flow", BM.Metric, RDF.Property,
     "The flow (bm:shipsTo or bm:sellsTo) whose transactions the metric counts. "
     "A shipment happens before any retailer is involved, which is why "
     "shipments cannot be split by retail channel."),
    ("derivedFrom", "derived from", BM.Metric, BM.Metric,
     "The metric is computed from the other metric."),
    ("hasGrain", "has grain", BM.Metric, BM.Dimension,
     "One dimension of the metric's finest grain."),
    ("validFor", "can be split by", BM.Metric, BM.Dimension,
     "Grouping the metric by this dimension gives a meaningful answer."),
    ("notValidFor", "cannot be split by", BM.Metric, BM.Dimension,
     "Grouping the metric by this dimension is meaningless. The reason is an "
     "owl:Axiom annotation (rdfs:comment) on the statement."),
    ("definedBy", "defined by", BM.Metric, BM.GlossaryTerm, None),
    # Glossary
    ("notToConfuseWith", "not to confuse with", BM.GlossaryTerm, SKOS.Concept,
     "A term that people mix up with this one. Ask which one is meant."),
    ("status", "status", None, BM.Status, None),
    # Context
    ("withinFiscalYear", "within fiscal year", BM.FiscalPeriod, BM.FiscalYear, None),
    ("describes", "describes", BM.Dimension, OWL.Class,
     "The kind of thing a dimension table lists."),
]

DATATYPE_PROPERTIES = [  # (local name, label, range)
    ("formula", "formula", XSD.string),
    ("unit", "unit", XSD.string),
    ("grain", "grain", XSD.string),
    ("additivity", "additivity", XSD.string),
    ("owner", "owner (assumed role)", XSD.string),
    ("source", "source", XSD.string),
    ("powerBIMeasure", "Power BI measure", XSD.string),
    ("package", "package", XSD.string),
    ("packFormat", "pack format", XSD.string),
    ("unitsPerCase", "units per case", XSD.integer),
    ("flOzPerUnit", "fluid ounces per unit", XSD.decimal),
    ("ceFactor", "case-equivalent factor", XSD.decimal),
    ("stateCode", "state code", XSD.string),
    ("region", "region", XSD.string),
    ("premiseType", "premise type", XSD.string),
    ("fiscalYear", "fiscal year number", XSD.integer),
    ("quarterNumber", "quarter number", XSD.integer),
    ("weekNumber", "week number", XSD.integer),
    ("startDate", "start date", XSD.date),
    ("endDate", "end date", XSD.date),
    ("dayCount", "day count", XSD.integer),
    ("tableName", "table name", XSD.string),
]

SUBPROPERTY = {"notToConfuseWith": SKOS.related}
TRANSITIVE = {"derivedFrom"}

STATUSES = {"Draft": "Draft", "Verified": "Verified", "Deprecated": "Deprecated"}

# Star-schema knowledge the sources do not state as data.
DIMENSIONS = {  # table -> (local name, label, the class it lists)
    "dim_date": ("date", "Date", BM.FiscalPeriod),
    "dim_product": ("product", "Product", BM.SKU),
    "dim_distributor": ("distributor", "Distributor", BM.Distributor),
    "dim_geography": ("geography", "Geography (distributor state)", BM.State),
    "dim_channel": ("channel", "Retail channel", BM.RetailChannel),
}
GRAIN_WORDS = {  # word in a metrics.yaml grain -> dimension table
    "day": "dim_date", "sku": "dim_product", "distributor": "dim_distributor",
    "retail channel": "dim_channel",
}
FACT_FLOWS = {"fact_shipments": BM.shipsTo, "fact_depletions": BM.sellsTo}

SUPPLIER_ID = "constellation_brands_beer"
SUPPLIER_LABEL = "Constellation Brands, Beer Business"
SUPPLIER_COMMENT = (
    "The brand owner, named from its public filings. Every transaction linked to "
    "it in this project is synthetic. Not affiliated with the company."
)


# ---------------------------------------------------------------------------
# A small document model: sections of subjects, written in a fixed order.
# ---------------------------------------------------------------------------

class Doc:
    def __init__(self) -> None:
        self.graph = Graph()
        for prefix, ns in PREFIXES.items():
            self.graph.bind(prefix, ns, override=True, replace=True)
        self.sections: list[tuple[str, list]] = []
        self._seen: set = set()

    def section(self, title: str) -> None:
        self.sections.append((title, []))

    def add(self, s, p, o) -> None:
        if o is None or (isinstance(o, Literal) and str(o).strip() == ""):
            return
        self.graph.add((s, p, o))
        if s not in self._seen:
            self._seen.add(s)
            self.sections[-1][1].append(s)

    def axiom(self, source, prop, target, comment: str) -> None:
        node = BNode()
        self.add(node, RDF.type, OWL.Axiom)
        self.add(node, OWL.annotatedSource, source)
        self.add(node, OWL.annotatedProperty, prop)
        self.add(node, OWL.annotatedTarget, target)
        self.add(node, RDFS.comment, Literal(comment))


LOCAL_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_\-]*")

PREDICATE_ORDER = [
    RDF.type, RDFS.label, SKOS.prefLabel, SKOS.altLabel, SKOS.definition, RDFS.comment,
    SKOS.scopeNote, RDFS.subClassOf, RDFS.subPropertyOf, RDFS.domain, RDFS.range,
    OWL.annotatedSource, OWL.annotatedProperty, OWL.annotatedTarget,
]


def fmt(term, nsm) -> str:
    if isinstance(term, URIRef):
        if term == RDF.type:
            return "a"
        text = str(term)
        for prefix, ns in PREFIXES.items():
            if text.startswith(str(ns)) and LOCAL_NAME.fullmatch(text[len(str(ns)):]):
                return f"{prefix}:{text[len(str(ns)):]}"
        return f"<{text}>"
    if isinstance(term, Literal):
        lexical = str(term)
        if term.datatype == XSD.integer and re.fullmatch(r"[+-]?\d+", lexical):
            return lexical
        if term.datatype == XSD.decimal and re.fullmatch(r"[+-]?\d*\.\d+", lexical):
            return lexical
        return term.n3(nsm)
    raise TypeError(f"cannot write {term!r}")


def predicate_key(p) -> tuple:
    return (PREDICATE_ORDER.index(p), "") if p in PREDICATE_ORDER else (len(PREDICATE_ORDER), str(p))


def write_block(doc: Doc, subject) -> str:
    nsm = doc.graph.namespace_manager
    lines = []
    preds = sorted(set(doc.graph.predicates(subject, None)), key=predicate_key)
    for p in preds:
        objs = sorted((fmt(o, nsm) for o in doc.graph.objects(subject, p)), key=_natural)
        if len(objs) > 3 or sum(len(o) for o in objs) > 80:
            joined = (" ,\n" + " " * 8).join(objs)
            lines.append(f"{fmt(p, nsm)}\n        {joined}")
        else:
            lines.append(f"{fmt(p, nsm)} {', '.join(objs)}")
    body = " ;\n    ".join(lines)
    if isinstance(subject, BNode):
        return f"[ {body.replace(chr(10) + '    ', chr(10) + '  ')} ] .\n"
    return f"{fmt(subject, nsm)} {body} .\n"


def _natural(text: str) -> list:
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", text)]


def render(doc: Doc, header: str) -> str:
    out = [header, ""]
    width = max(len(p) for p in PREFIXES)
    for prefix, ns in PREFIXES.items():
        out.append(f"@prefix {prefix + ':':<{width + 1}} <{ns}> .")
    out.append("")
    for title, subjects in doc.sections:
        out.append(f"# {'-' * 76}")
        out.append(f"# {title}")
        out.append(f"# {'-' * 76}")
        out.append("")
        for subject in subjects:
            out.append(write_block(doc, subject))
    return "\n".join(out).rstrip() + "\n"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def humanize(metric_id: str) -> str:
    special = {"yoy": "YoY", "sda": "SDA", "ce": "CE", "28d": "28d"}
    words = [special.get(w, w) for w in metric_id.split("_")]
    words[0] = words[0][:1].upper() + words[0][1:]
    return " ".join(words)


def decimal(value: float) -> Literal:
    return Literal(Decimal(str(round(value, 6))), datatype=XSD.decimal)


def split_list(text: str) -> list[str]:
    return [part.strip() for part in text.split(";") if part.strip()]


def strip_trailing_note(text: str) -> tuple[str, str | None]:
    """'DTC (direct-to-consumer, outside the tiers)' -> ('DTC', 'direct-to-...')."""
    match = re.fullmatch(r"(.+?)\s*\(([^()]*)\)", text)
    return (match.group(1), match.group(2)) if match else (text, None)


def grain_dimensions(grain: str) -> list[str]:
    words = [w.strip() for w in re.sub(r"\(.*?\)", "", grain).split(" x ")]
    unknown = [w for w in words if w not in GRAIN_WORDS]
    if unknown:
        raise ValueError(f"grain {grain!r}: no dimension for {unknown}")
    return [GRAIN_WORDS[w] for w in words]


def mentioned(text: str, names) -> list[str]:
    tokens = set(re.findall(r"[a-z][a-z0-9_]*", text))
    return sorted(n for n in names if n in tokens)


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------

def build() -> tuple[str, Doc]:
    with GLOSSARY.open(encoding="utf-8", newline="") as f:
        terms = list(csv.DictReader(f))
    spec = yaml.safe_load(METRICS.read_text(encoding="utf-8"))
    con = duckdb.connect(str(DATABASE), read_only=True)
    term_ids = {t["term_id"] for t in terms}
    doc = Doc()

    # --- Ontology header and schema -------------------------------------
    doc.section("Ontology")
    doc.add(ONTOLOGY_IRI, RDF.type, OWL.Ontology)
    doc.add(ONTOLOGY_IRI, RDFS.label, Literal("Beer Metrics ontology"))
    doc.add(ONTOLOGY_IRI, RDFS.comment, Literal(
        "Entities, flows and governed terms of a U.S. beer three-tier distribution "
        "chain. Portfolio project, not affiliated with Constellation Brands. "
        "Instance data is generated from synthetic data."))
    doc.add(ONTOLOGY_IRI, OWL.versionInfo, Literal(ONTOLOGY_VERSION))
    doc.add(ONTOLOGY_IRI, DCTERMS.source, Literal(
        f"glossary/glossary.csv; glossary/metrics.yaml {spec['version']}; "
        "data/output/synthetic_beer_metrics.duckdb (built by ontology/build_ontology.py)"))

    doc.section("Classes. The first nine are the core entities; the rest are helpers.")
    for local, label, comment, parent in CLASSES:
        s = BM[local]
        doc.add(s, RDF.type, OWL.Class)
        doc.add(s, RDFS.label, Literal(label))
        doc.add(s, RDFS.comment, Literal(comment))
        if parent is not None:
            doc.add(s, RDFS.subClassOf, parent if isinstance(parent, URIRef) else BM[parent])

    doc.section("Object properties (relations)")
    for local, label, domain, rng, comment in OBJECT_PROPERTIES:
        s = BM[local]
        doc.add(s, RDF.type, OWL.ObjectProperty)
        if local in TRANSITIVE:
            doc.add(s, RDF.type, OWL.TransitiveProperty)
        doc.add(s, RDFS.label, Literal(label))
        if comment:
            doc.add(s, RDFS.comment, Literal(comment))
        if domain is not None:
            doc.add(s, RDFS.domain, domain)
        doc.add(s, RDFS.range, rng)
        if local in SUBPROPERTY:
            doc.add(s, RDFS.subPropertyOf, SUBPROPERTY[local])

    doc.section("Datatype properties (attributes)")
    for local, label, rng in DATATYPE_PROPERTIES:
        s = BM[local]
        doc.add(s, RDF.type, OWL.DatatypeProperty)
        doc.add(s, RDFS.label, Literal(label))
        doc.add(s, RDFS.range, rng)

    doc.section("Statuses")
    for local, label in STATUSES.items():
        doc.add(BM[local], RDF.type, BM.Status)
        doc.add(BM[local], RDFS.label, Literal(label))

    # --- Dimensions -------------------------------------------------------
    doc.section("Dimensions of the star schema (glossary/metrics.yaml logical_model)")
    logical_dims = {t for t in spec["logical_model"] if t.startswith("dim_")}
    if logical_dims != set(DIMENSIONS):
        raise ValueError(f"dimension tables changed: {sorted(logical_dims ^ set(DIMENSIONS))}")
    for table, (local, label, cls) in DIMENSIONS.items():
        s = DIM[local]
        doc.add(s, RDF.type, BM.Dimension)
        doc.add(s, RDFS.label, Literal(label))
        doc.add(s, BM.tableName, Literal(table))
        doc.add(s, BM.grain, Literal(spec["logical_model"][table]["grain"]))
        doc.add(s, BM.describes, cls)

    def dim(table: str) -> URIRef:
        return DIM[DIMENSIONS[table][0]]

    # --- Glossary -----------------------------------------------------------
    doc.section("Glossary terms (glossary/glossary.csv), as SKOS concepts")
    scheme = TERM.glossary
    doc.add(scheme, RDF.type, SKOS.ConceptScheme)
    doc.add(scheme, RDFS.label, Literal("Beer Metrics business glossary"))
    categories: dict[str, list[URIRef]] = {}
    candidates: dict[str, tuple[str, str | None, set[URIRef]]] = {}
    for row in sorted(terms, key=lambda r: r["term_id"]):
        s = TERM[row["term_id"]]
        if row["status"] not in STATUSES:
            raise ValueError(f"{row['term_id']}: unknown status {row['status']!r}")
        doc.add(s, RDF.type, BM.GlossaryTerm)
        doc.add(s, SKOS.prefLabel, Literal(row["name"]))
        for synonym in split_list(row["synonyms"]):
            doc.add(s, SKOS.altLabel, Literal(synonym))
        doc.add(s, SKOS.definition, Literal(row["definition"]))
        doc.add(s, SKOS.inScheme, scheme)
        doc.add(s, BM.status, BM[row["status"]])
        for field, prop in (("formula", BM.formula), ("grain", BM.grain), ("unit", BM.unit),
                            ("owner", BM.owner), ("source", BM.source)):
            if row[field].strip().lower() not in ("", "n/a"):
                doc.add(s, prop, Literal(row[field]))
        for url in split_list(row["source_url"]):
            doc.add(s, RDFS.seeAlso, URIRef(url))
        categories.setdefault(row["category"], []).append(s)
        for other in split_list(row["not_to_confuse_with"]):
            if other in term_ids:
                doc.add(s, BM.notToConfuseWith, TERM[other])
                continue
            label, note = strip_trailing_note(other)
            key = slug(label)
            if key in term_ids:
                raise ValueError(f"candidate {other!r} collides with term {key!r}")
            _, _, linked = candidates.setdefault(key, (label, note, set()))
            linked.add(s)
            doc.add(s, BM.notToConfuseWith, TERM[key])
    for category in sorted(categories):
        c = TERM["category_" + slug(category)]
        doc.add(c, RDF.type, SKOS.Collection)
        doc.add(c, SKOS.prefLabel, Literal(category))
        for member in categories[category]:
            doc.add(c, SKOS.member, member)

    doc.section("Candidate terms: confused with a glossary term, not in the glossary")
    backlog = TERM.candidates
    doc.add(backlog, RDF.type, SKOS.ConceptScheme)
    doc.add(backlog, RDFS.label, Literal("Candidate terms (not yet in the glossary)"))
    for key in sorted(candidates):
        label, note, _ = candidates[key]
        s = TERM[key]
        doc.add(s, RDF.type, BM.CandidateTerm)
        doc.add(s, SKOS.prefLabel, Literal(label))
        if note:
            doc.add(s, SKOS.scopeNote, Literal(note))
        doc.add(s, SKOS.inScheme, backlog)

    # --- Metrics --------------------------------------------------------------
    doc.section("Metrics (glossary/metrics.yaml): core metrics, their components and derived metrics")
    core = spec["metrics"]
    component_ids = [k for m in core for k in (m.get("components") or {})]
    derived_ids = [d["id"] for m in core for d in (m.get("derived") or [])]
    metric_ids = [m["metric_id"] for m in core] + component_ids + derived_ids
    if len(set(metric_ids)) != len(metric_ids):
        raise ValueError("metric ids are not unique")

    def inputs(owner_id: str, text: str) -> list[str]:
        found = [m for m in mentioned(text, metric_ids) if m != owner_id]
        if not found:
            raise ValueError(f"{owner_id}: names no input metric in {text!r}")
        return found

    for m in core:
        s = METRIC[m["metric_id"]]
        if m["term_id"] not in term_ids:
            raise ValueError(f"{m['metric_id']}: unknown term {m['term_id']}")
        doc.add(s, RDF.type, BM.Metric)
        doc.add(s, RDFS.label, Literal(m["label"]))
        doc.add(s, RDFS.comment, Literal(m["description"]))
        doc.add(s, BM.definedBy, TERM[m["term_id"]])
        doc.add(s, BM.status, BM[m["status"]])
        doc.add(s, BM.unit, Literal(m["unit"]))
        doc.add(s, BM.grain, Literal(m["grain"]))
        doc.add(s, BM.additivity, Literal(m["additivity"]))
        expression = m["expression"]
        doc.add(s, BM.formula, Literal(expression.get("sql") or expression["formula"]))
        doc.add(s, BM.powerBIMeasure, Literal(m["label"]))
        doc.add(s, BM.source, Literal(m["source"]))
        for table in grain_dimensions(m["grain"]):
            doc.add(s, BM.hasGrain, dim(table))
        for table in m["dimensions"]["valid"]:
            doc.add(s, BM.validFor, dim(table))
        for rule in m["dimensions"]["not_valid"]:
            doc.add(s, BM.notValidFor, dim(rule["dimension"]))
            doc.axiom(s, BM.notValidFor, dim(rule["dimension"]), rule["why"])
        for fact, flow in FACT_FLOWS.items():
            if fact in (expression.get("sql") or ""):
                doc.add(s, BM.measuresFlow, flow)
        for key, text in (m.get("components") or {}).items():
            c = METRIC[key]
            doc.add(s, BM.derivedFrom, c)
            doc.add(c, RDF.type, BM.Metric)
            doc.add(c, RDFS.label, Literal(humanize(key)))
            doc.add(c, BM.formula, Literal(text))
            for name in inputs(key, text):
                doc.add(c, BM.derivedFrom, METRIC[name])
            for term in re.findall(r"\(glossary term (\w+)\)", text):
                doc.add(c, BM.definedBy, TERM[term])
        for d in m.get("derived") or []:
            c = METRIC[d["id"]]
            doc.add(c, RDF.type, BM.Metric)
            doc.add(c, RDFS.label, Literal(humanize(d["id"])))
            doc.add(c, BM.formula, Literal(d["expression"]))
            if d.get("meaning"):
                doc.add(c, RDFS.comment, Literal(d["meaning"]))
                for term in re.findall(r"see glossary term (\w+)", d["meaning"]):
                    doc.add(c, RDFS.seeAlso, TERM[term])
            for name in inputs(d["id"], d["expression"]):
                doc.add(c, BM.derivedFrom, METRIC[name])

    # --- Supplier and products ----------------------------------------------
    products = con.sql(
        "SELECT sku_id, sku_name, brand, brand_family, package, pack_format, "
        "units_per_case, fl_oz_per_unit, ce_factor FROM dim_product ORDER BY sku_id"
    ).fetchall()
    families = sorted({p[3] for p in products})

    doc.section("Supplier")
    supplier = SUPPLIER[SUPPLIER_ID]
    doc.add(supplier, RDF.type, BM.Supplier)
    doc.add(supplier, RDFS.label, Literal(SUPPLIER_LABEL))
    doc.add(supplier, RDFS.comment, Literal(SUPPLIER_COMMENT))
    for family in families:
        doc.add(supplier, BM.supplies, FAMILY[slug(family)])
    for (distributor_id,) in con.sql(
            "SELECT DISTINCT distributor_id FROM fact_shipments ORDER BY 1").fetchall():
        doc.add(supplier, BM.shipsTo, DISTRIBUTOR[distributor_id])

    doc.section("Brand families and brands (dim_product)")
    for family in families:
        doc.add(FAMILY[slug(family)], RDF.type, BM.BrandFamily)
        doc.add(FAMILY[slug(family)], RDFS.label, Literal(family))
    brands = sorted({(p[2], p[3]) for p in products})
    for brand, family in brands:
        doc.add(BRAND[slug(brand)], RDF.type, BM.Brand)
        doc.add(BRAND[slug(brand)], RDFS.label, Literal(brand))
        doc.add(BRAND[slug(brand)], BM.inBrandFamily, FAMILY[slug(family)])
    if len({b for b, _ in brands}) != len(brands):
        raise ValueError("a brand appears in more than one brand family")

    doc.section("SKUs (dim_product)")
    for sku_id, name, brand, _, package, pack_format, units, fl_oz, ce in products:
        s = SKU[sku_id]
        doc.add(s, RDF.type, BM.SKU)
        doc.add(s, RDFS.label, Literal(name))
        doc.add(s, BM.ofBrand, BRAND[slug(brand)])
        doc.add(s, BM.package, Literal(package))
        doc.add(s, BM.packFormat, Literal(pack_format))
        doc.add(s, BM.unitsPerCase, Literal(int(units)))
        doc.add(s, BM.flOzPerUnit, decimal(fl_oz))
        doc.add(s, BM.ceFactor, decimal(ce))

    # --- Distributors, states, channels -----------------------------------------
    doc.section("Distributors (dim_distributor; fictional)")
    for distributor_id, name, state_code in con.sql(
            "SELECT distributor_id, distributor_name, state_code FROM dim_distributor "
            "ORDER BY distributor_id").fetchall():
        s = DISTRIBUTOR[distributor_id]
        doc.add(s, RDF.type, BM.Distributor)
        doc.add(s, RDFS.label, Literal(name))
        doc.add(s, BM.operatesIn, STATE[state_code])

    doc.section("States (dim_geography)")
    for state_code, state_name, region in con.sql(
            "SELECT state_code, state_name, region FROM dim_geography ORDER BY state_code").fetchall():
        s = STATE[state_code]
        doc.add(s, RDF.type, BM.State)
        doc.add(s, RDFS.label, Literal(state_name))
        doc.add(s, BM.stateCode, Literal(state_code))
        doc.add(s, BM.region, Literal(region))

    doc.section("Retail channels (dim_channel)")
    for channel_id, premise_type, channel_type in con.sql(
            "SELECT channel_id, premise_type, channel_type FROM dim_channel ORDER BY channel_id").fetchall():
        s = CHANNEL[channel_id]
        doc.add(s, RDF.type, BM.RetailChannel)
        doc.add(s, RDFS.label, Literal(channel_type))
        doc.add(s, BM.premiseType, Literal(premise_type))

    # --- Fiscal periods ------------------------------------------------------------
    doc.section("Fiscal periods (dim_date)")
    for fy, label, start, end, days in con.sql(
            "SELECT fiscal_year, fiscal_year_label, MIN(date_key), MAX(date_key), COUNT(*) "
            "FROM dim_date GROUP BY ALL ORDER BY 1").fetchall():
        s = PERIOD[f"FY{fy}"]
        doc.add(s, RDF.type, BM.FiscalYear)
        doc.add(s, RDFS.label, Literal(label))
        doc.add(s, BM.fiscalYear, Literal(int(fy)))
        doc.add(s, BM.startDate, Literal(start))
        doc.add(s, BM.endDate, Literal(end))
        doc.add(s, BM.dayCount, Literal(int(days)))
    for fy, q, label, start, end, days in con.sql(
            "SELECT fiscal_year, fiscal_quarter, fiscal_quarter_label, MIN(date_key), MAX(date_key), "
            "COUNT(*) FROM dim_date GROUP BY ALL ORDER BY 1, 2").fetchall():
        s = PERIOD[f"FY{fy}_Q{q}"]
        doc.add(s, RDF.type, BM.FiscalQuarter)
        doc.add(s, RDFS.label, Literal(label))
        doc.add(s, BM.quarterNumber, Literal(int(q)))
        doc.add(s, BM.withinFiscalYear, PERIOD[f"FY{fy}"])
        doc.add(s, BM.startDate, Literal(start))
        doc.add(s, BM.endDate, Literal(end))
        doc.add(s, BM.dayCount, Literal(int(days)))
    for fy, w, start, end, days in con.sql(
            "SELECT fiscal_year, fiscal_week, MIN(date_key), MAX(date_key), COUNT(*) "
            "FROM dim_date GROUP BY ALL ORDER BY 1, 2").fetchall():
        s = PERIOD[f"FY{fy}_W{w:02d}"]
        doc.add(s, RDF.type, BM.FiscalWeek)
        doc.add(s, RDFS.label, Literal(f"FY{fy} week {w}"))
        doc.add(s, BM.weekNumber, Literal(int(w)))
        doc.add(s, BM.withinFiscalYear, PERIOD[f"FY{fy}"])
        doc.add(s, BM.startDate, Literal(start))
        doc.add(s, BM.endDate, Literal(end))
        doc.add(s, BM.dayCount, Literal(int(days)))
    con.close()

    header = "\n".join([
        "# Beer Metrics ontology",
        "#",
        "# GENERATED by ontology/build_ontology.py - do not edit by hand.",
        "# Sources: glossary/glossary.csv, glossary/metrics.yaml and the dimension",
        "# tables of data/output/synthetic_beer_metrics.duckdb.",
        "#",
        "# SYNTHETIC DATA: distributors and every transaction behind this file are",
        "# invented. Brand names are public brands. Portfolio project, not affiliated",
        "# with Constellation Brands.",
    ])
    return render(doc, header), doc


def validate(text: str, doc: Doc) -> None:
    parsed = Graph().parse(data=text, format="turtle")
    if not isomorphic(parsed, doc.graph):
        raise AssertionError("the written Turtle does not match the built graph")
    g = parsed
    q = lambda query: list(g.query(query, initNs={"bm": BM, "skos": SKOS, "rdfs": RDFS}))
    problems = []
    problems += [f"SKU without exactly one brand: {r[0]}" for r in q(
        "SELECT ?s WHERE { ?s a bm:SKU . OPTIONAL { ?s bm:ofBrand ?b } } "
        "GROUP BY ?s HAVING (COUNT(?b) != 1)")]
    problems += [f"brand without a family: {r[0]}" for r in q(
        "SELECT ?s WHERE { ?s a bm:Brand FILTER NOT EXISTS { ?s bm:inBrandFamily ?f } }")]
    problems += [f"distributor without a state: {r[0]}" for r in q(
        "SELECT ?s WHERE { ?s a bm:Distributor . "
        "FILTER NOT EXISTS { ?s bm:operatesIn ?x . ?x a bm:State } }")]
    problems += [f"term without label, definition or status: {r[0]}" for r in q(
        "SELECT ?s WHERE { ?s a bm:GlossaryTerm . FILTER NOT EXISTS { "
        "?s skos:prefLabel ?l ; skos:definition ?d ; bm:status ?st } }")]
    problems += [f"metric with neither a flow nor an input: {r[0]}" for r in q(
        "SELECT ?s WHERE { ?s a bm:Metric . FILTER NOT EXISTS { ?s bm:measuresFlow ?f } "
        "FILTER NOT EXISTS { ?s bm:derivedFrom ?x } }")]
    problems += [f"dangling reference: {r[0]} -> {r[1]}" for r in q(
        "SELECT ?s ?o WHERE { ?s bm:derivedFrom|bm:definedBy|bm:notToConfuseWith|bm:ofBrand|"
        "bm:inBrandFamily|bm:operatesIn|bm:withinFiscalYear ?o . "
        "FILTER NOT EXISTS { ?o a ?type } }")]
    if problems:
        raise AssertionError("ontology checks failed:\n  " + "\n  ".join(problems))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true",
                        help="exit 1 if ontology.ttl differs from a fresh build")
    args = parser.parse_args()
    text, doc = build()
    validate(text, doc)
    stats = (f"{len(doc.graph)} triples, "
             f"{sum(len(s) for _, s in doc.sections)} subjects")
    if args.check:
        current = OUTPUT.read_text(encoding="utf-8") if OUTPUT.exists() else ""
        if current != text:
            print(f"OUT OF DATE: {OUTPUT.name} differs from a fresh build; "
                  "run ontology/build_ontology.py")
            return 1
        print(f"ok: {OUTPUT.name} is current ({stats})")
        return 0
    OUTPUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {OUTPUT.relative_to(ROOT)} ({stats}, {len(text.encode()):,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
