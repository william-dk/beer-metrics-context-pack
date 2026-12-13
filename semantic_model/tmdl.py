"""Read the Power BI semantic model from its TMDL files (plain text, no Power BI needed).

Used by generate_docs.py (model documentation) and by checks/ (the Power BI
consistency checks). Covers the parts of TMDL this project uses: tables,
columns, measures, partitions, relationships, expressions, descriptions
(/// lines), properties, flags and multi-line expressions.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

DEFINITION = Path(__file__).resolve().parent / "BeerMetrics.SemanticModel" / "definition"
OBJECT_KINDS = {"table", "column", "measure", "partition", "relationship", "expression", "hierarchy", "level",
                "annotation", "calculationGroup", "calculationItem", "changedProperty", "extendedProperty",
                "variation", "ref", "cultureInfo", "linguisticMetadata", "role", "perspective"}


@dataclass
class Obj:
    kind: str
    name: str
    value: str | None = None          # text after "=" (an expression), if any
    description: str = ""
    props: dict[str, str] = field(default_factory=dict)
    children: list["Obj"] = field(default_factory=list)


@dataclass
class Model:
    tables: list[Obj]
    relationships: list[Obj]
    expressions: list[Obj]
    measures: list[tuple[str, Obj]]          # (home table, measure)


def depth(line: str) -> int:
    return len(line) - len(line.lstrip("\t"))


def split_decl(text: str) -> tuple[str, str, str | None]:
    """"measure 'A b' = x" -> ("measure", "A b", "x"). Names may be quoted and contain "="."""
    kind, _, rest = text.partition(" ")
    m = re.match(r"'((?:[^']|'')*)'\s*(?:=\s*(.*))?$", rest)
    if m:
        return kind, m.group(1).replace("''", "'"), m.group(2)
    name, eq, value = rest.partition("=")
    return kind, name.strip(), value.strip() if eq else None


def read_block(lines: list[str], i: int, base: int) -> tuple[str, int]:
    """Read a multi-line expression starting at line i; its lines sit deeper than base + 1 (or in ``` fences)."""
    if i < len(lines) and lines[i].strip() == "```":
        body, i = [], i + 1
        while i < len(lines) and lines[i].strip() != "```":
            body.append(lines[i])
            i += 1
        i += 1
    else:
        body = []
        while i < len(lines) and (not lines[i].strip() or depth(lines[i]) >= base + 2):
            body.append(lines[i])
            i += 1
    while body and not body[-1].strip():
        body.pop()
    cut = min((depth(b) for b in body if b.strip()), default=0)
    return "\n".join(b[cut:] for b in body), i


def parse(text: str) -> list[Obj]:
    lines = text.replace("\r\n", "\n").split("\n")
    roots: list[Obj] = []
    stack: list[tuple[int, Obj]] = []
    doc: list[str] = []
    i = 0
    while i < len(lines):
        line, stripped = lines[i], lines[i].strip()
        i += 1
        if not stripped:
            continue
        d = depth(line)
        if stripped.startswith("///"):
            doc.append(stripped[3:].strip())
            continue
        while stack and stack[-1][0] >= d:
            stack.pop()
        parent = stack[-1][1] if stack else None
        key, colon, val = stripped.partition(":")
        if colon and " " not in key and "=" not in key and parent is not None:   # property: value
            parent.props[key] = val.strip()
            continue
        kind, name, value = split_decl(stripped)
        if value in ("", "```"):
            if value == "```":
                i -= 1
                lines[i] = "\t" * d + "```"
            value, i = read_block(lines, i, d)
        if parent is not None and kind not in OBJECT_KINDS:     # flag (isHidden) or "key = expression"
            parent.props[kind] = value if value is not None else "true"
            doc = []
            continue
        obj = Obj(kind, name, value, ("\n" if kind == "measure" else " ").join(doc))
        doc = []
        (parent.children if parent else roots).append(obj)
        stack.append((d, obj))
    return roots


def load_model(definition: Path = DEFINITION) -> Model:
    def read(path: Path) -> list[Obj]:
        return parse(path.read_text(encoding="utf-8")) if path.exists() else []
    tables = [o for f in sorted((definition / "tables").glob("*.tmdl")) for o in read(f) if o.kind == "table"]
    return Model(tables,
                 [o for o in read(definition / "relationships.tmdl") if o.kind == "relationship"],
                 [o for o in read(definition / "expressions.tmdl") if o.kind == "expression"],
                 [(t.name, c) for t in tables for c in t.children if c.kind == "measure"])


def dax_references(dax: str, model: Model) -> tuple[list[str], list[str], list[str]]:
    """Measures, columns and tables a DAX expression refers to."""
    code = re.sub(r'"(?:[^"]|"")*"', '""', dax)                       # drop string literals
    code = re.sub(r"//[^\n]*|--[^\n]*|/\*.*?\*/", "", code, flags=re.S)
    tables = {t.name for t in model.tables}
    measures = {m.name for _, m in model.measures}
    used_m, used_c, used_t = set(), set(), set()
    for table, col in re.findall(r"('(?:[^']|'')+'|\b[A-Za-z_]\w*)?\[([^\]]+)\]", code):
        table = table[1:-1].replace("''", "'") if table.startswith("'") else table
        if table:
            used_c.add(f"{table}[{col}]")
            used_t.add(table)
        elif col in measures:
            used_m.add(col)
    used_t |= {w for w in re.findall(r"(?<![\['\w])([A-Za-z_]\w*)(?![\w\[])", code) if w in tables}
    return sorted(used_m), sorted(used_c), sorted(used_t)


def fingerprint(model: Model) -> str:
    """Short hash of what decides the numbers: measures, relationships and table queries.

    Leaves out descriptions, formatting, lineage tags and the ParquetFolder
    parameter (a local path), so saving in Power BI Desktop or cloning to
    another folder does not change it.
    """
    def norm(text: str | None) -> str:
        return " ".join((text or "").split())
    parts = {
        "measures": sorted([home, m.name, norm(m.value)] for home, m in model.measures),
        "relationships": sorted(sorted((k, v) for k, v in r.props.items()) for r in model.relationships),
        "partitions": sorted([t.name, norm(p.value), norm(p.props.get("source"))]
                             for t in model.tables for p in t.children if p.kind == "partition"),
    }
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode("utf-8")).hexdigest()[:16]
