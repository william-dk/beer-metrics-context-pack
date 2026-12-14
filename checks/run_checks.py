"""Run every Beer Metrics Context Pack check (one command).

    .venv\\Scripts\\python.exe checks\\run_checks.py

1. Data assertions (checks/assertions.sql). Each query returns the rows that
   break a rule, so an assertion passes when it returns nothing.
2. Contract checks. The database matches the logical model in
   glossary/metrics.yaml, every SQL snippet in metrics.yaml returns the same
   numbers as the standard views in data/metrics.sql, and every DAX snippet in
   metrics.yaml is the measure in the Power BI model.
3. Power BI consistency (powerbi_consistency). Every measure, as Power BI
   Desktop computed it, equals the standard SQL view at brand x fiscal quarter
   and national x fiscal week, and Power BI loaded every row. Reads the
   evidence that checks/export_powerbi.py saved, so it runs without Power BI,
   and fails if the model has changed since that export.
4. Ontology and eval. ontology/ontology.ttl is current with the glossary and
   the data, the six competency queries return what the source files say, and
   every gold answer of the AI eval still comes out of its SQL, and the
   eval's number matcher passes its tests. Runs each tool's own check.

Reads data/output/synthetic_beer_metrics.duckdb; build it first with
data/generate.py. Exits with status 1 if any check fails. SYNTHETIC DATA.
"""
from __future__ import annotations

import csv
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

import duckdb
import yaml

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "output" / "synthetic_beer_metrics.duckdb"
sys.path.insert(0, str(ROOT / "semantic_model"))
from tmdl import fingerprint, load_model  # noqa: E402

POWERBI = ROOT / "checks" / "powerbi"
# Each Power BI query (checks/powerbi/<name>.dax): its key columns and the SQL it must equal,
# column for column (the DAX names its columns after the view's).
POWERBI_CHECKS = {
    "row_counts": (["table_name"], "the DuckDB tables"),
    "brand_quarter": (["fiscal_year", "fiscal_quarter", "brand_family", "brand"], "metrics_by_brand_quarter"),
    "fiscal_week": (["fiscal_year", "fiscal_week"], "metrics_by_fiscal_week"),
}
# For a period with no rows (e.g. week 53 of FY2026, a single Saturday) DAX returns BLANK where the
# SQL views return 0. For sums the two mean the same, so the comparison reads BLANK as 0 for these
# columns only; for ratios and balances (days of inventory, YoY, inventory) BLANK must match NULL.
BLANK_IS_ZERO = {"shipments_ce", "depletions_ce", "ship_depletion_gap_ce", "net_sales_usd", "row_count"}
# Tools that check their own output; each exits 1 when it is out of date or wrong.
TOOL_CHECKS = [
    ("ontology: ontology.ttl is current with the glossary and the data",
     ["ontology/build_ontology.py", "--check"]),
    ("ontology: the six competency answers agree with the sources; README current",
     ["ontology/run_queries.py", "--check"]),
    ("eval: every gold SQL returns its frozen values; rubric.md current",
     ["eval/run_eval.py", "gold", "--check"]),
    ("eval: criterion 4 accepts the gold numbers and rejects wrong readings",
     ["eval/test_matcher.py"]),
    ("site: site/data is current with the glossary, the ontology, the data and the eval",
     ["site/build_site.py", "--check"]),
]
failures: list[str] = []


def report(name: str, passed: bool, detail: str = "") -> None:
    print(f"{'PASS' if passed else 'FAIL'}  {name}" + (f"  -> {detail}" if detail else ""))
    if not passed:
        failures.append(name)


def close(a: object, b: object) -> bool:
    if isinstance(a, float) or isinstance(b, float):
        if a is None or b is None:
            return a is b
        return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-9)
    return a == b


def same_rows(a: list[tuple], b: list[tuple]) -> bool:
    def key(row: tuple) -> tuple:
        return tuple(str(v) for v in row if not isinstance(v, float))
    if len(a) != len(b):
        return False
    return all(len(x) == len(y) and all(map(close, x, y))
               for x, y in zip(sorted(a, key=key), sorted(b, key=key)))


def run_assertions(con: duckdb.DuckDBPyConnection) -> list[str]:
    text = (ROOT / "checks" / "assertions.sql").read_text(encoding="utf-8")
    names = []
    for block in re.split(r"^-- name: ", text, flags=re.M)[1:]:
        name, _, sql = block.partition("\n")
        names.append(name.strip())
        rows = con.execute(sql).fetchall()
        report(name.strip(), not rows, f"{len(rows)} row(s) break the rule, e.g. {rows[:3]}" if rows else "")
    return names


def run_contract_checks(con: duckdb.DuckDBPyConnection, assertion_names: list[str]) -> None:
    spec = yaml.safe_load((ROOT / "glossary" / "metrics.yaml").read_text(encoding="utf-8"))
    implemented = set(assertion_names) | {"no_channel_on_shipments",   # a contract check below
                                          "powerbi_consistency"}       # run_powerbi_checks
    missing = [c["id"] for c in spec["checks"] if c["id"] not in implemented]
    report("contract: every check listed in metrics.yaml is implemented", not missing,
           f"no implementation for {missing}" if missing else "")
    columns: dict[str, list[str]] = {}
    for table, column in con.execute("""
            SELECT c.table_name, c.column_name
            FROM information_schema.columns AS c
            JOIN information_schema.tables AS t
              ON t.table_name = c.table_name AND t.table_schema = c.table_schema
            WHERE t.table_type = 'BASE TABLE'
            ORDER BY c.table_name, c.ordinal_position""").fetchall():
        columns.setdefault(table, []).append(column)
    model = {t: s["columns"] for t, s in spec["logical_model"].items()}
    diffs = [f"{t}: database {columns.get(t)} vs metrics.yaml {cols}" for t, cols in model.items()
             if columns.get(t) != cols]
    diffs += [f"{t}: in the database but not in metrics.yaml" for t in columns if t not in model]
    report("contract: tables and columns match metrics.yaml logical_model", not diffs, "; ".join(diffs))
    channel_cols = [c for c in columns.get("fact_shipments", []) if "channel" in c]
    report("contract: fact_shipments has no channel column (no_channel_on_shipments)", not channel_cols,
           str(channel_cols) if channel_cols else "")

    metrics = {m["metric_id"]: m for m in spec["metrics"]}
    standard = {
        "shipments_volume": """
            SELECT fiscal_year, fiscal_quarter, brand_family, SUM(shipments_ce)
            FROM metrics_by_brand_quarter GROUP BY ALL HAVING SUM(shipments_ce) <> 0""",
        "depletions_volume": """
            SELECT d.fiscal_year, d.fiscal_quarter, c.premise_type, SUM(x.depletions_ce)
            FROM depletions_volume_daily AS x
            JOIN dim_date AS d ON d.date_key = x.date_key
            JOIN dim_channel AS c ON c.channel_id = x.channel_id
            GROUP BY ALL""",
        "days_of_inventory": """
            SELECT date_key, distributor_id, sku_id, ending_inventory_ce, days_of_inventory
            FROM days_of_inventory_daily""",
    }
    totals = {
        "shipments_volume": "SELECT SUM(shipments_ce) FROM shipments_volume_daily",
        "depletions_volume": "SELECT SUM(depletions_ce) FROM depletions_volume_daily",
    }
    for metric_id, view_sql in standard.items():
        ref = con.execute(metrics[metric_id]["reference_sql"]).fetchall()
        std = con.execute(view_sql).fetchall()
        report(f"contract: {metric_id} reference_sql = data/metrics.sql views", same_rows(ref, std),
               f"{len(ref)} vs {len(std)} rows")
        expression = metrics[metric_id]["expression"].get("sql")
        if expression:
            fact = re.search(r"fact_\w+", expression).group(0)
            got = con.execute(f"SELECT {expression} FROM {fact} "
                              f"JOIN dim_product ON dim_product.sku_id = {fact}.sku_id").fetchone()[0]
            want = con.execute(totals[metric_id]).fetchone()[0]
            report(f"contract: {metric_id} expression.sql total = view total", close(got, want), f"{got} vs {want}")

    measures = {m.name: m.value for _, m in load_model().measures}
    for metric_id, metric in metrics.items():
        dax = metric["expression"].get("dax")
        same = dax is not None and " ".join(dax.split()) == " ".join((measures.get(metric["label"]) or "").split())
        report(f"contract: {metric_id} expression.dax = Power BI measure '{metric['label']}'", same,
               "" if same else "metrics.yaml and the TMDL measure differ")


def cell_value(value: object) -> float | None:
    return None if value is None or value == "" else float(value)


def run_powerbi_checks(con: duckdb.DuckDBPyConnection) -> None:
    evidence = POWERBI / "evidence"
    if not (evidence / "export.json").exists():
        report("powerbi: evidence exported from Power BI Desktop", False,
               "none yet: open semantic_model/BeerMetrics.pbip, refresh, then run checks/export_powerbi.py")
        return
    meta = json.loads((evidence / "export.json").read_text(encoding="utf-8"))
    now = fingerprint(load_model())
    report(f"powerbi: evidence ({meta['exported_at']}, Power BI Desktop {meta['power_bi_desktop_version']}) "
           "comes from the current model", meta["model_fingerprint"] == now,
           "" if meta["model_fingerprint"] == now else
           f"exported from model {meta['model_fingerprint']}, the TMDL is now {now}: run checks/export_powerbi.py again")
    for name, (keys, source) in POWERBI_CHECKS.items():
        with open(evidence / f"{name}.csv", encoding="utf-8", newline="") as f:
            got_rows = list(csv.DictReader(f))
        columns = list(got_rows[0]) if got_rows else keys
        values = [c for c in columns if c not in keys]
        if name == "row_counts":
            tables = [t for (t,) in con.execute("SELECT table_name FROM information_schema.tables "
                                                "WHERE table_type = 'BASE TABLE' ORDER BY 1").fetchall()]
            sql = " UNION ALL ".join(f"SELECT '{t}' AS table_name, COUNT(*) AS row_count FROM {t}" for t in tables)
        else:
            sql = f"SELECT {', '.join(columns)} FROM {source}"
        cur = con.execute(sql)
        names = [d[0] for d in cur.description]
        want = {tuple(str(row[names.index(k)]) for k in keys): dict(zip(names, row)) for row in cur.fetchall()}
        got = {tuple(row[k] for k in keys): row for row in got_rows}
        problems = [f"{k} only in SQL" for k in sorted(want.keys() - got.keys())]
        problems += [f"{k} only in Power BI" for k in sorted(got.keys() - want.keys())]
        for k in sorted(want.keys() & got.keys()):
            for c in values:
                a, b = cell_value(got[k][c]), cell_value(want[k][c])
                if c in BLANK_IS_ZERO:
                    a, b = a or 0.0, b or 0.0
                if not (a is None and b is None or a is not None and b is not None
                        and math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-6)):
                    problems.append(f"{k} {c}: Power BI {a} vs SQL {b}")
        report(f"powerbi_consistency: {name} ({len(got)} rows x {len(values)} values) = {source}", not problems,
               f"{len(problems)} difference(s), e.g. {problems[:3]}" if problems else "")


def run_tool_checks() -> None:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    for name, command in TOOL_CHECKS:
        result = subprocess.run([sys.executable, *command], cwd=ROOT, env=env, capture_output=True,
                                text=True, encoding="utf-8", errors="replace")
        lines = [line for line in (result.stdout + result.stderr).splitlines() if line.strip()]
        problems = [line for line in lines if line.startswith(("FAIL", "OUT OF DATE"))]
        detail = "" if result.returncode == 0 else ("; ".join(problems) or (lines[-1] if lines else ""))[:300]
        report(name, result.returncode == 0, detail)


def main() -> None:
    if not DB_PATH.exists():
        sys.exit(f"{DB_PATH.relative_to(ROOT)} not found: run data/generate.py first")
    con = duckdb.connect(str(DB_PATH), read_only=True)
    print(f"Checking {DB_PATH.relative_to(ROOT)} (SYNTHETIC DATA)")
    run_contract_checks(con, run_assertions(con))
    run_powerbi_checks(con)
    con.close()
    run_tool_checks()
    print(f"\n{len(failures)} check(s) failed: {', '.join(failures)}" if failures else "\nall checks passed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
