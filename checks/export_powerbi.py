"""Export the Power BI side of the consistency checks (Windows, Power BI Desktop).

    1. Open semantic_model\\BeerMetrics.pbip in Power BI Desktop, click Refresh, save.
    2. .venv\\Scripts\\python.exe checks\\export_powerbi.py

Runs each DAX query in checks/powerbi/*.dax against the model open in Power BI
Desktop, through Desktop's local Analysis Services engine (run_dax.ps1), and
saves the results in checks/powerbi/evidence/ with export.json: when and from
which Power BI version they were exported, and the fingerprint of the model.
checks/run_checks.py then compares the evidence with the SQL views anywhere,
without Power BI, and fails if the model has changed since the export.

Refuses to export if the measures open in Power BI Desktop differ from the
TMDL files, so the evidence always describes the model in the repository.
SYNTHETIC DATA.
"""
from __future__ import annotations

import csv
import json
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "semantic_model"))
from tmdl import fingerprint, load_model  # noqa: E402

QUERIES = ROOT / "checks" / "powerbi"
EVIDENCE = QUERIES / "evidence"
OPEN_MEASURES = 'EVALUATE SELECTCOLUMNS ( INFO.MEASURES (), "name", [Name], "expression", [Expression] )'


def run_dax(query_file: Path, out: Path) -> dict:
    run = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                          "-File", str(QUERIES / "run_dax.ps1"), "-QueryFile", str(query_file), "-OutFile", str(out)],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    if run.returncode != 0:
        sys.exit(f"{query_file.name} failed:\n{(run.stderr or run.stdout).strip()}")
    return json.loads(run.stdout.strip().splitlines()[-1])


def norm(text: str | None) -> str:
    return " ".join((text or "").split())


def main() -> None:
    if sys.platform != "win32":
        sys.exit("export_powerbi.py needs Windows and Power BI Desktop; run_checks.py works anywhere from the evidence.")
    model = load_model()
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "open_measures.dax").write_text(OPEN_MEASURES, encoding="utf-8")
        run_dax(Path(tmp) / "open_measures.dax", Path(tmp) / "open_measures.csv")
        with open(Path(tmp) / "open_measures.csv", encoding="utf-8", newline="") as f:
            open_measures = {r["name"]: norm(r["expression"]) for r in csv.DictReader(f)}
    saved = {m.name: norm(m.value) for _, m in model.measures}
    differ = sorted(n for n in open_measures.keys() | saved.keys() if open_measures.get(n) != saved.get(n))
    if differ:
        sys.exit(f"The model open in Power BI Desktop differs from the TMDL files in these measures: {differ}. "
                 "Save it in Power BI Desktop (Ctrl+S), or reopen semantic_model\\BeerMetrics.pbip, then run again.")

    EVIDENCE.mkdir(parents=True, exist_ok=True)
    meta = {"exported_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "power_bi_desktop_version": None,
            "model_fingerprint": fingerprint(model),
            "queries": {}}
    for query in sorted(QUERIES.glob("*.dax")):
        out = EVIDENCE / f"{query.stem}.csv"
        info = run_dax(query, out)
        meta["power_bi_desktop_version"] = info["power_bi_version"]
        meta["queries"][query.stem] = {"query": query.relative_to(ROOT).as_posix(), "rows": info["rows"]}
        print(f"{query.name}: {info['rows']} rows -> {out.relative_to(ROOT).as_posix()}")
    (EVIDENCE / "export.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(f"model fingerprint {meta['model_fingerprint']}, Power BI Desktop {meta['power_bi_desktop_version']}; "
          "now run checks/run_checks.py")


if __name__ == "__main__":
    main()
