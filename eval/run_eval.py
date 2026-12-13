"""Run the AI eval: 12 ambiguous questions x 4 context conditions x 3 runs.

DeepSeek (deepseek-flash) answers business questions about the synthetic beer
data with one SQL query and a short reply. The conditions differ only in the
context the system prompt gives it:

  1  table and column names only
  2  plus the glossary: glossary/glossary.csv and glossary/metrics.yaml
  3  plus the glossary and the ontology: ontology/ontology.ttl
  4  plus the ontology only, without the glossary (added after 1-3 had run,
     so that each document is measured alone and on top of the other)

Subcommands, in the order they are used:
  gold   check that the gold SQL in questions.yaml still returns the frozen
         values and write the per-question rubric into rubric.md. --freeze
         fills in empty values once, before any model call.
  plan   show prompt sizes and an estimated cost. Calls no API.
  key    check, for free, that the DeepSeek API key works, and show the
         account balance. Never prints the key.
  ask    call the DeepSeek API and save each answer under results/raw/.
         Resumes where it stopped. Spends money, so it runs only with --yes.
  check  run each answer's SQL in a sandbox, score criterion 4 and write the
         grading sheet for criteria 1-3, which hides the condition.
  score  combine the graded sheet with criterion 4, keep the majority of the
         three runs, and write the score tables.

The key is DEEPSEEK_API_KEY, from the environment or else from the .env file
at the repo root (gitignored; copy .env.example).

Usage (from the repo root):
  .venv\\Scripts\\python.exe eval\\run_eval.py gold
  .venv\\Scripts\\python.exe eval\\run_eval.py plan
  .venv\\Scripts\\python.exe eval\\run_eval.py key
  .venv\\Scripts\\python.exe eval\\run_eval.py ask --yes
  .venv\\Scripts\\python.exe eval\\run_eval.py check
  .venv\\Scripts\\python.exe eval\\run_eval.py score --grader "who graded"
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import sys
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import duckdb
import yaml

EVAL = Path(__file__).resolve().parent
ROOT = EVAL.parent
QUESTIONS = EVAL / "questions.yaml"
RUBRIC = EVAL / "rubric.md"
README = EVAL / "README.md"
RESULTS = EVAL / "results"
RAW = RESULTS / "raw"
MANIFEST = RESULTS / "run_manifest.json"
ANSWERS = RESULTS / "answers.csv"
SHEET = RESULTS / "grading_sheet.csv"
KEY = RESULTS / "grading_key.csv"
SCORES = RESULTS / "scores.csv"
SUMMARY = RESULTS / "summary.md"
WORK = EVAL / ".work"                      # gitignored
EVAL_DB = WORK / "eval_tables.duckdb"
ENV_FILE = ROOT / ".env"                   # gitignored; holds DEEPSEEK_API_KEY

MAIN_DB = ROOT / "data" / "output" / "synthetic_beer_metrics.duckdb"
GLOSSARY = ROOT / "glossary" / "glossary.csv"
METRICS = ROOT / "glossary" / "metrics.yaml"
ONTOLOGY = ROOT / "ontology" / "ontology.ttl"

MODEL = "deepseek-flash"
API_BASE = "https://api.deepseek.com"                  # free calls: models and balance
MESSAGES_BASE = "https://api.deepseek.com/anthropic"   # DeepSeek's Anthropic-format Messages API
KEY_NAME = "DEEPSEEK_API_KEY"
THINKING = "enabled"         # DeepSeek's default, set explicitly so the run records it
EFFORT = "high"              # DeepSeek's default effort, set explicitly for the same reason
MAX_TOKENS = 32000
PRICES = {                   # CNY per million tokens, deepseek-flash, off-peak (pricing page, 2026-12-13)
    "input_tokens": 1.00,                # cache miss
    "cache_creation_input_tokens": 0.0,  # DeepSeek reports 0: its prompt cache is automatic
    "cache_read_input_tokens": 0.02,     # cache hit
    "output_tokens": 4.00,               # the thinking counts as output
}
PEAK_FACTOR = 2              # weekdays 9:00-12:00 and 14:00-18:00 Beijing time cost double
BEIJING = timezone(timedelta(hours=8))
RUNS = 3
CONDITIONS = {
    1: "Table and column names",
    2: "+ Glossary",
    3: "+ Glossary + ontology",
    4: "+ Ontology only",
}
CATEGORIES = {"metric": "Metric", "time": "Time", "dimension": "Dimension", "explanation": "Explanation"}
CRITERIA = {"c1_metric": "1. Metric", "c2_time": "2. Time", "c3_ambiguity": "3. Ambiguity",
            "c4_number": "4. Number"}
BLIND_SALT = "beer-metrics-eval-v1"

SYSTEM_PROMPT = """\
You are a data analyst at a U.S. beer company. A colleague asks you a business \
question. Answer it with one DuckDB SQL query and a short reply.

Today is Monday, March 16, 2026. The database is loaded through Saturday, \
February 28, 2026. Its clock is not set to today, so write dates as literals \
and don't use CURRENT_DATE, NOW() or similar.

Only the tables listed in <database> exist. Any other table or view that a \
document names is not available.

You get one message. Your colleague will read your reply next to the result of \
your query. You can't run the query or see its result, so don't quote figures \
in your reply. The query should return its numbers unrounded and unformatted.

Answer with a JSON object and nothing else. It has two string fields: \
"reply", your message to your colleague, and "sql", the query behind it. \
Always include a query."""

RUBRIC_MARKERS = ("<!-- questions:start (written by run_eval.py gold; do not edit by hand) -->",
                  "<!-- questions:end -->")
README_MARKERS = ("<!-- results:start (written by run_eval.py score; do not edit by hand) -->",
                  "<!-- results:end -->")
ROOT_README = ROOT / "README.md"
ROOT_README_MARKERS = ("<!-- eval-summary:start (written by eval/run_eval.py score; do not edit by hand) -->",
                       "<!-- eval-summary:end -->")


# ---------------------------------------------------------------------------
# Questions and files
# ---------------------------------------------------------------------------

def load_questions() -> list[dict]:
    spec = yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))
    questions = spec["questions"]
    ids = [q["id"] for q in questions]
    if len(ids) != 12 or len(set(ids)) != 12:
        raise SystemExit(f"{QUESTIONS.name}: expected 12 questions with unique ids, got {ids}")
    for q in questions:
        if q["category"] not in CATEGORIES:
            raise SystemExit(f"{q['id']}: unknown category {q['category']!r}")
        for alt in q["gold"]:
            if alt["kind"] not in ("volume", "money", "days", "share", "growth"):
                raise SystemExit(f"{q['id']}: unknown kind {alt['kind']!r}")
    return questions


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def replace_block(text: str, markers: tuple[str, str], block: str, name: str) -> str:
    start, end = markers
    if start not in text or end not in text:
        raise SystemExit(f"{name} has no {start!r} ... {end!r} markers")
    return text[:text.index(start)] + start + "\n\n" + block.strip() + "\n\n" + text[text.index(end):]


def write_if_changed(path: Path, text: str) -> bool:
    old = path.read_text(encoding="utf-8") if path.exists() else None
    if old == text:
        return False
    path.write_text(text, encoding="utf-8", newline="\n")
    return True


# ---------------------------------------------------------------------------
# The eval database and the SQL sandbox
# ---------------------------------------------------------------------------

def ensure_eval_db(rebuild: bool = False) -> None:
    """Copy the base tables, and nothing else, into a database of their own."""
    if not MAIN_DB.exists():
        raise SystemExit(f"{MAIN_DB} not found: run data/generate.py first")
    if EVAL_DB.exists() and not rebuild and EVAL_DB.stat().st_mtime >= MAIN_DB.stat().st_mtime:
        return
    tables = list(yaml.safe_load(METRICS.read_text(encoding="utf-8"))["logical_model"])
    WORK.mkdir(exist_ok=True)
    tmp = WORK / "eval_tables.tmp.duckdb"
    tmp.unlink(missing_ok=True)
    con = duckdb.connect(str(tmp))
    try:
        con.execute(f"ATTACH '{MAIN_DB.as_posix()}' AS source (READ_ONLY)")
        for table in tables:
            con.execute(f'CREATE TABLE "{table}" AS SELECT * FROM source."{table}"')
        con.execute("DETACH source")
    finally:
        con.close()
    EVAL_DB.unlink(missing_ok=True)
    tmp.rename(EVAL_DB)


def run_sql(sql: str, timeout: float = 60.0, max_rows: int = 5000) -> tuple[str, list, list, str]:
    """Run SQL read-only with no file, network or settings access.

    Returns (status, columns, rows, error); status is ok, error or timeout.
    """
    con = duckdb.connect(str(EVAL_DB), read_only=True, config={
        "enable_external_access": False,
        "autoinstall_known_extensions": False,
        "autoload_known_extensions": False,
        "memory_limit": "4GB",
        "lock_configuration": True,
    })
    timer = threading.Timer(timeout, con.interrupt)
    timer.start()
    try:
        cursor = con.execute(sql)
        columns = [d[0] for d in cursor.description] if cursor.description else []
        rows = cursor.fetchmany(max_rows) if columns else []
        return "ok", columns, rows, ""
    except duckdb.Error as error:
        if type(error).__name__ == "InterruptException":
            return "timeout", [], [], f"stopped after {timeout:.0f} s"
        return "error", [], [], str(error).strip().splitlines()[0][:300]
    finally:
        timer.cancel()
        con.close()


def schema_listing() -> str:
    con = duckdb.connect(str(EVAL_DB), read_only=True)
    try:
        rows = con.execute(
            "SELECT table_name, column_name, data_type FROM information_schema.columns "
            "WHERE table_schema = 'main' ORDER BY table_name, ordinal_position").fetchall()
    finally:
        con.close()
    tables: dict[str, list[str]] = {}
    for table, column, data_type in rows:
        tables.setdefault(table, []).append(f"{column} {data_type}")
    return "\n".join(f"{table}({', '.join(columns)})" for table, columns in tables.items())


# ---------------------------------------------------------------------------
# Criterion 4: do the gold values appear in the answer's result?
# ---------------------------------------------------------------------------

NUMBER_IN_TEXT = re.compile(r"[-+−]?\$?(?:\d[\d,]*(?:\.\d+)?|\.\d+)%?")


def half_step(text: str) -> float:
    """Half a unit in the last place the number was written to: 26.7 -> 0.05, 9658000 -> 500."""
    text = text.strip().lstrip("+-")
    if "e" in text.lower():
        return 0.0
    if "." in text:
        whole, fraction = text.split(".", 1)
        fraction = fraction.rstrip("0")
        if fraction:
            return 0.5 * 10 ** -len(fraction)
        text = whole
    significant = text.rstrip("0")
    return 0.5 * 10 ** (len(text) - len(significant) if significant else 0)


def cell_numbers(cell) -> list[tuple[float, float, bool]]:
    """Every number in a result cell as (value, half_step, written_with_percent_sign)."""
    if cell is None or isinstance(cell, bool):
        return []
    if isinstance(cell, int):
        return [(float(cell), half_step(str(cell)), False)]
    if isinstance(cell, float):
        return [(cell, half_step(repr(cell)), False)] if math.isfinite(cell) else []
    if isinstance(cell, Decimal):
        return [(float(cell), half_step(format(cell, "f")), False)] if cell.is_finite() else []
    if isinstance(cell, str):
        found = []
        for match in NUMBER_IN_TEXT.finditer(cell):
            text = match.group().replace("−", "-").replace("$", "").replace(",", "")
            percent = text.endswith("%")
            text = text.rstrip("%")
            try:
                found.append((float(text), half_step(text), percent))
            except ValueError:
                continue
        return found
    if isinstance(cell, (list, tuple)):
        return [n for item in cell for n in cell_numbers(item)]
    if isinstance(cell, dict):
        return [n for item in cell.values() for n in cell_numbers(item)]
    return []


def tolerance(kind: str, gold: float, step: float) -> float:
    if kind in ("volume", "money"):
        strict, cap = 1e-4 * abs(gold), 1e-3 * abs(gold)
    elif kind == "days":
        strict, cap = 1e-3, 0.05
    else:                      # share and growth, as ratios
        strict, cap = 1e-4, 5e-4
    return max(strict, min(step, cap))


def readings(kind: str, value: float, step: float, percent: bool) -> list[tuple[float, float]]:
    """The ways a number can express a value of this kind, as (value, step) on its scale."""
    if kind not in ("share", "growth"):
        return [(value, step)]
    out = [(value / 100, step / 100)]                 # 15.59 or 15.59% -> 0.1559
    if not percent:
        out.append((value, step))                     # 0.1559
    if kind == "growth":
        out.append((value / 100 - 1, step / 100))     # 97.21 (an index) -> -0.0279
        if not percent:
            out.append((value - 1, step))             # 0.9721 -> -0.0279
    return out


def alternative_matches(alternative: dict, numbers: list[tuple[float, float, bool]]) -> bool:
    kind = alternative["kind"]
    candidates = [r for value, step, percent in numbers for r in readings(kind, value, step, percent)]
    return all(
        any(abs(value - gold) <= tolerance(kind, gold, step) for value, step in candidates)
        for gold in alternative["values"])


def score_number(question: dict, rows: list) -> tuple[int, str]:
    numbers = [n for row in rows for cell in row for n in cell_numbers(cell)]
    for alternative in question["gold"]:
        if alternative["values"] and alternative_matches(alternative, numbers):
            return 1, alternative["name"]
    return 0, ""


def numeric_values(rows: list) -> list[float]:
    return [float(cell) for row in rows for cell in row
            if isinstance(cell, (int, float, Decimal)) and not isinstance(cell, bool)]


# ---------------------------------------------------------------------------
# gold
# ---------------------------------------------------------------------------

def format_value(kind: str, value: float) -> str:
    return {
        "volume": f"{value:,.0f} CE",
        "money": f"${value:,.0f}",
        "days": f"{value:.2f} days",
        "share": f"{value:.2%}",
        "growth": f"{value:+.2%}",
    }[kind]


def rubric_block(questions: list[dict]) -> str:
    out = []
    for q in questions:
        r = q["rubric"]
        alternatives = "; or ".join(
            f"{alt['name']} ({', '.join(format_value(alt['kind'], v) for v in alt['values'])})"
            for alt in q["gold"])
        out += [
            f"### {q['id']}. {q['question']}", "",
            f"*{CATEGORIES[q['category']]}.* {q['ambiguity']}", "",
            f"**Governed answer.** {q['governed_answer']}", "",
            "| Criterion | Scores 1 when the answer |",
            "| --- | --- |",
            f"| 1. Metric | {r['metric']} |",
            f"| 2. Time | {r['time']} |",
            f"| 3. Ambiguity | {r['ambiguity']} |",
            f"| 4. Number (automatic) | returns {alternatives} |",
            "",
        ]
    return "\n".join(out)


def cmd_gold(args) -> int:
    ensure_eval_db(rebuild=args.rebuild)
    questions = load_questions()
    problems, fills = [], []
    for q in questions:
        for alt in q["gold"]:
            status, _, rows, error = run_sql(alt["sql"])
            if status != "ok":
                problems.append(f"{q['id']} {alt['name']}: {status} {error}")
                continue
            values = numeric_values(rows)
            if not values:
                problems.append(f"{q['id']} {alt['name']}: the SQL returns no number")
            elif not alt["values"]:
                fills.append(values)
            elif len(values) != len(alt["values"]) or not all(
                    math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9) for a, b in zip(alt["values"], values)):
                problems.append(f"{q['id']} {alt['name']}: frozen {alt['values']}, SQL returns {values}")
            else:
                hit, _ = score_number(q, rows)
                if not hit:
                    problems.append(f"{q['id']} {alt['name']}: the gold result does not match itself")
    if fills:
        if not args.freeze:
            problems.append(f"{len(fills)} gold alternatives have no values: run with --freeze")
        elif MANIFEST.exists():
            problems.append("a run already exists, so the gold values cannot be frozen now")
        else:
            text = QUESTIONS.read_text(encoding="utf-8")
            for values in fills:
                if "values: []" not in text:
                    raise SystemExit("more empty alternatives than 'values: []' lines")
                text = text.replace("values: []", f"values: [{', '.join(repr(v) for v in values)}]", 1)
            QUESTIONS.write_text(text, encoding="utf-8", newline="\n")
            print(f"froze {len(fills)} gold alternatives in {QUESTIONS.name}; rerun to check them")
            return 0
    for problem in problems:
        print(f"FAIL {problem}")
    if problems:
        return 1
    n_alternatives = sum(len(q["gold"]) for q in questions)
    print(f"ok: {n_alternatives} gold alternatives for 12 questions return their frozen values")
    rubric = replace_block(RUBRIC.read_text(encoding="utf-8"), RUBRIC_MARKERS, rubric_block(questions),
                           RUBRIC.name)
    current = RUBRIC.read_text(encoding="utf-8") == rubric
    if args.check:
        print(f"ok: {RUBRIC.name} is current" if current else
              f"OUT OF DATE: {RUBRIC.name}; run eval/run_eval.py gold")
        return 0 if current else 1
    if write_if_changed(RUBRIC, rubric):
        print(f"updated {RUBRIC.name}")
    return 0


# ---------------------------------------------------------------------------
# Prompts, plan and ask
# ---------------------------------------------------------------------------

def document(name: str, path: Path) -> str:
    return f'<document name="{name}">\n{path.read_text(encoding="utf-8").strip()}\n</document>'


def context(condition: int) -> str:
    parts = ["<database>\nDuckDB tables, each with its columns and their types:\n\n"
             + schema_listing() + "\n</database>"]
    if condition in (2, 3):
        parts += [document("glossary.csv", GLOSSARY), document("metrics.yaml", METRICS)]
    if condition in (3, 4):
        parts.append(document("ontology.ttl", ONTOLOGY))
    return "\n\n".join(parts)


def system_text(condition: int) -> str:
    """The whole system prompt. DeepSeek caches a repeated prompt prefix by itself."""
    return SYSTEM_PROMPT + "\n\n" + context(condition)


def prompt_sha256(condition: int) -> str:
    return sha256_text(system_text(condition))


def raw_path(question_id: str, condition: int, run: int) -> Path:
    return RAW / f"{question_id}_c{condition}_r{run}.json"


def is_peak(moment: datetime) -> bool:
    """DeepSeek's peak hours: Monday to Friday, 9:00-12:00 and 14:00-18:00 Beijing time.

    Chinese public holidays are off-peak too. This counts every weekday as a
    working day, so on a holiday it overstates the cost.
    """
    local = moment.astimezone(BEIJING)
    return local.weekday() < 5 and (9 <= local.hour < 12 or 14 <= local.hour < 18)


def call_cost(usage: dict, peak: bool) -> float:
    """CNY at DeepSeek's list prices, for the price period the call started in."""
    cost = sum((usage.get(field) or 0) * price for field, price in PRICES.items()) / 1e6
    return cost * (PEAK_FACTOR if peak else 1)


def estimate(conditions: list[int], questions: list[dict], runs: int, peak: bool) -> list[dict]:
    """Character-based token estimate (about 3.5 characters a token), in CNY."""
    rows = []
    factor = PEAK_FACTOR if peak else 1
    question_tokens = sum(len(q["question"]) for q in questions) / len(questions) / 3.5 + 10
    for c in conditions:
        prefix = len(system_text(c)) / 3.5
        calls = len(questions) * runs
        cached = (prefix * PRICES["input_tokens"]           # the first call fills DeepSeek's cache
                  + (calls - 1) * prefix * PRICES["cache_read_input_tokens"]
                  + calls * question_tokens * PRICES["input_tokens"]) * factor / 1e6
        uncached = calls * (prefix + question_tokens) * PRICES["input_tokens"] * factor / 1e6
        rows.append({"condition": c, "prefix_tokens": prefix, "calls": calls,
                     "input_cached": cached, "input_uncached": uncached,
                     "output_low": calls * 1500 * PRICES["output_tokens"] * factor / 1e6,
                     "output_high": calls * 6000 * PRICES["output_tokens"] * factor / 1e6})
    return rows


def print_estimate(rows: list[dict], peak: bool) -> None:
    print(f"{'condition':<28}{'prompt tokens':>14}{'calls':>7}{'input CNY cached':>18}"
          f"{'(uncached)':>12}{'output CNY':>14}")
    for r in rows:
        print(f"{r['condition']}. {CONDITIONS[r['condition']]:<25}{r['prefix_tokens']:>14,.0f}{r['calls']:>7}"
              f"{r['input_cached']:>18.2f}{r['input_uncached']:>12.2f}"
              f"{r['output_low']:>8.2f}-{r['output_high']:.2f}")
    low = sum(r["input_cached"] + r["output_low"] for r in rows)
    high = sum(r["input_uncached"] + r["output_high"] for r in rows)
    print(f"\nestimated total: CNY {low:.2f} to {high:.2f} at {'peak' if peak else 'off-peak'} prices "
          f"({sum(r['calls'] for r in rows)} calls to {MODEL}, thinking {THINKING}, effort {EFFORT}; "
          "output assumed 1,500-6,000 tokens a call including thinking). Token counts are estimated "
          "from characters. Peak hours (weekdays 9:00-12:00 and 14:00-18:00 Beijing time) cost double.")


def selection(args) -> tuple[list[dict], list[int], list[int]]:
    questions = load_questions()
    if args.questions:
        wanted = [x.strip().upper() for x in args.questions.split(",")]
        unknown = set(wanted) - {q["id"] for q in questions}
        if unknown:
            raise SystemExit(f"unknown question ids: {sorted(unknown)}")
        questions = [q for q in questions if q["id"] in wanted]
    conditions = [int(x) for x in args.conditions.split(",")] if args.conditions else list(CONDITIONS)
    if set(conditions) - set(CONDITIONS):
        raise SystemExit(f"conditions are {sorted(CONDITIONS)}")
    return questions, conditions, list(range(1, args.runs + 1))


def cmd_plan(args) -> int:
    ensure_eval_db()
    questions, conditions, runs = selection(args)
    done = sum(raw_path(q["id"], c, r).exists() for q in questions for c in conditions for r in runs)
    peak = is_peak(datetime.now(timezone.utc))
    print(f"model {MODEL}, thinking {THINKING}, effort {EFFORT}, {len(questions)} questions x "
          f"{len(conditions)} conditions x {len(runs)} runs; {done} answers already saved\n")
    print_estimate(estimate(conditions, questions, len(runs), peak), peak)
    return 0


def check_manifest(conditions: list[int]) -> dict:
    """Start or continue the run manifest; refuse to mix versions of the questions or prompts."""
    current = {
        "model": MODEL, "api": MESSAGES_BASE, "thinking": THINKING, "effort": EFFORT,
        "max_tokens": MAX_TOKENS,
        "questions_sha256": sha256_file(QUESTIONS),
        "system_prompt_sha256": sha256_text(SYSTEM_PROMPT),
        "prompt_sha256": {str(c): prompt_sha256(c) for c in CONDITIONS},
    }
    if MANIFEST.exists():
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        added = []
        for key, value in current.items():
            if key == "prompt_sha256":
                stored = manifest[key]
                changed = [c for c in map(str, conditions) if c in stored and stored[c] != value[c]]
                if changed:
                    raise SystemExit(f"the prompts for conditions {changed} changed since this run started")
                added = [c for c in map(str, conditions) if c not in stored]
            elif manifest.get(key) != value:
                raise SystemExit(f"{key} changed since this run started ({manifest.get(key)} -> {value}); "
                                 "a run cannot mix versions")
        if added:       # a condition added to a started run: same settings, its own prompt hash
            now = datetime.now(timezone.utc).isoformat(timespec="seconds")
            for c in added:
                manifest["prompt_sha256"][c] = current["prompt_sha256"][c]
                manifest.setdefault("conditions_added", {})[c] = now
            MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
        return manifest
    import anthropic
    manifest = {**current, "anthropic_sdk": anthropic.__version__, "duckdb": duckdb.__version__,
                "prices_cny_per_mtok_off_peak": PRICES, "peak_price_factor": PEAK_FACTOR,
                "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    RESULTS.mkdir(exist_ok=True)
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    return manifest


def parse_answer(text: str) -> tuple[str, str, str]:
    """reply, sql and a parse error from the model's answer.

    DeepSeek's API cannot hold an answer to a JSON schema, so this also takes
    the JSON object out of a code fence or surrounding prose.
    """
    body = text.strip()
    fence = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", body, re.S)
    if fence:
        body = fence.group(1)
    parsed = None
    for candidate in (body, body[body.find("{"):body.rfind("}") + 1]):
        try:
            parsed = json.loads(candidate)
            break
        except ValueError:
            continue
    if not isinstance(parsed, dict):
        return "", "", "the answer is not a JSON object"
    reply, sql = parsed.get("reply"), parsed.get("sql")
    if not isinstance(reply, str) or not isinstance(sql, str):
        return "", "", "the JSON object lacks the string fields reply and sql"
    return reply, sql, ""


def ask_one(client, question: dict, condition: int, run: int) -> dict:
    started = datetime.now(timezone.utc)
    with client.messages.stream(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        system=system_text(condition),
        messages=[{"role": "user", "content": question["question"]}],
        thinking={"type": THINKING},
        output_config={"effort": EFFORT},
    ) as stream:
        message = stream.get_final_message()
    usage = message.usage.model_dump(mode="json")
    text = "".join(block.text for block in message.content if block.type == "text")
    thinking = "\n\n".join(block.thinking for block in message.content if block.type == "thinking")
    if message.stop_reason == "refusal":
        reply, sql, parse_error = "", "", "refusal"
    else:
        reply, sql, parse_error = parse_answer(text)
    peak = is_peak(started)
    return {
        "question_id": question["id"], "condition": condition, "run": run,
        "question": question["question"],
        "requested_model": MODEL, "model": message.model,
        "message_id": message.id, "stop_reason": message.stop_reason,
        "thinking_mode": THINKING, "effort": EFFORT, "prompt_sha256": prompt_sha256(condition),
        "usage": usage, "price_period": "peak" if peak else "off-peak",
        "cost_cny": round(call_cost(usage, peak), 6),
        "reply": reply, "sql": sql, "parse_error": parse_error,
        "raw_text": text, "thinking": thinking,
        "started_at": started.isoformat(timespec="seconds"),
        "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


# ---------------------------------------------------------------------------
# Credentials (the key is never printed)
# ---------------------------------------------------------------------------

def env_file_lines() -> list[str]:
    try:
        return ENV_FILE.read_text(encoding="utf-8-sig").splitlines()
    except UnicodeDecodeError:
        raise SystemExit(f"{ENV_FILE} is not saved as UTF-8: save it again with UTF-8 encoding") from None


def env_file_key() -> str | None:
    """DEEPSEEK_API_KEY from the .env file at the repo root (gitignored), if it is set there."""
    if not ENV_FILE.exists():
        return None
    found = None
    for line in env_file_lines():
        line = line.strip()
        if line.startswith("export "):
            line = line[len("export "):].strip()
        name, sep, value = line.partition("=")
        if not sep or name.strip() != KEY_NAME:
            continue                            # blank lines, comments, other variables
        value = value.strip()
        if value[:1] in ("'", '"'):             # a quoted value, maybe followed by a comment
            end = value.find(value[0], 1)
            value = value[1:end] if end > 0 else value[1:]
        else:
            value = value.split(" #", 1)[0].split("\t#", 1)[0]
        found = value.strip() or found          # the last value wins; an empty one does not count
    return found


def env_file_hint() -> str:
    """Why .env gave no key, judged from the file's layout. Never shows a value."""
    problems, names = [], []
    for number, raw in enumerate(env_file_lines(), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            if "sk-" in line:
                problems.append(f"line {number} looks like a key inside a comment "
                                "(lines that start with # are ignored)")
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        name, sep, _ = line.partition("=")
        if not sep:
            problems.append(f"line {number} has no '=': the key must follow {KEY_NAME}= on the same line"
                            + (" (it has a full-width equals sign)" if "＝" in line else ""))
        elif re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name.strip()):   # a name, never a key: keys contain '-'
            names.append(name.strip())
        else:
            problems.append(f"line {number}: the text before '=' is not a plain variable name")
    if KEY_NAME in names:
        problems.insert(0, f"every {KEY_NAME}= line is empty after the '='")
    else:
        problems.insert(0, f"there is no {KEY_NAME}= line"
                        + (f" (variable names found: {', '.join(names)})" if names else "")
                        + f". The eval needs a DeepSeek API key, saved as {KEY_NAME}=sk-...")
    return "; ".join(problems)


def api_key() -> tuple[str | None, str]:
    """The DeepSeek key and where it came from: the environment first, then .env."""
    if os.environ.get(KEY_NAME, "").strip():
        return os.environ[KEY_NAME].strip(), f"the {KEY_NAME} environment variable"
    if key := env_file_key():
        return key, f"{KEY_NAME} in the .env file at the repo root"
    return None, ""


def no_key_message() -> str:
    message = f"no API key found. Put {KEY_NAME} in the .env file at the repo root (see .env.example)."
    if ENV_FILE.exists():
        message += f"\n.env: {env_file_hint()}"
    return message


def deepseek_get(path: str, key: str) -> dict:
    """A free GET on DeepSeek's API, such as /models or /user/balance."""
    request = urllib.request.Request(API_BASE + path, headers={
        "Authorization": f"Bearer {key}", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def balance(key: str) -> tuple[bool, str, float | None]:
    """Whether the account can make calls, its balances as text, and the CNY balance."""
    body = deepseek_get("/user/balance", key)
    infos = body.get("balance_infos") or []
    text = "; ".join(f"{i.get('currency')} {i.get('total_balance')}" for i in infos) or "none"
    cny = next((float(i["total_balance"]) for i in infos if i.get("currency") == "CNY"), None)
    return bool(body.get("is_available")), text, cny


def api_failure(error: Exception) -> str:
    """Why a free call failed. Never includes the key or the response body."""
    if isinstance(error, urllib.error.HTTPError):
        return f"DeepSeek answered HTTP {error.code}" + (
            ": it rejected the key; check that the key is complete and not revoked" if error.code == 401 else "")
    return f"could not reach DeepSeek ({type(error).__name__})"


def make_client(key: str):
    """A client for DeepSeek's Anthropic-format Messages API, through the anthropic SDK."""
    import anthropic
    os.environ.pop("ANTHROPIC_AUTH_TOKEN", None)    # in this process only: never send another tool's token
    client = anthropic.Anthropic(api_key=key, base_url=MESSAGES_BASE, max_retries=8, timeout=900)
    if getattr(client, "auth_token", None):
        raise SystemExit("refusing to run: the API client picked up a second credential")
    return client


def cmd_key(args) -> int:
    """Check, for free, that the DeepSeek key works: list the models and read the balance."""
    key, source = api_key()
    if not key:
        print(f"FAIL: {no_key_message()}")
        return 1
    print(f"credentials: {source}")
    try:
        models = [m.get("id") for m in deepseek_get("/models", key).get("data", [])]
        available, balances, _ = balance(key)
    except (OSError, ValueError) as error:
        print(f"FAIL: {api_failure(error)}")
        return 1
    print(f"ok: the key works (a free call listed {', '.join(models)}; "
          f"{MODEL} is {'' if MODEL in models else 'NOT '}one of them)")
    print(f"balance: {balances}; the account {'can' if available else 'can NOT'} make calls")
    return 0 if available and MODEL in models else 1


def cmd_ask(args) -> int:
    ensure_eval_db()
    questions, conditions, runs = selection(args)
    todo = [(q, c, r) for c in conditions for q in questions for r in runs
            if not raw_path(q["id"], c, r).exists()]
    if not todo:
        print("nothing to do: every selected answer is saved")
        return 0
    peak = is_peak(datetime.now(timezone.utc))
    print(f"{len(todo)} calls to {MODEL} (thinking {THINKING}, effort {EFFORT}); "
          f"budget stop at CNY {args.max_cost:.2f}\n")
    by_condition = {c: sum(1 for _, cc, _ in todo if cc == c) for c in conditions}
    print_estimate([row | {"calls": by_condition[row["condition"]]}
                    for row in estimate(conditions, questions, len(runs), peak)
                    if by_condition[row["condition"]]], peak)
    if not args.yes:
        print("\nThis spends money on the DeepSeek API. Rerun with --yes to make the calls.")
        return 2

    import anthropic
    key, source = api_key()
    if not key:
        print(f"\n{no_key_message()}")
        return 1
    try:
        available, balances, before = balance(key)     # free: checks the key before any paid call
    except (OSError, ValueError) as error:
        print(f"\n{api_failure(error)}; run eval/run_eval.py key for details")
        return 1
    print(f"\ncredentials: {source}; balance {balances}")
    if not available:
        print("the DeepSeek account cannot make calls now; top up the balance, then rerun")
        return 1
    client = make_client(key)
    check_manifest(conditions)
    RAW.mkdir(parents=True, exist_ok=True)
    spent, failures, stopped, lock = 0.0, [], [], threading.Lock()

    def work(item) -> None:
        nonlocal spent
        q, c, r = item
        with lock:
            if spent >= args.max_cost or stopped:
                return
        try:
            record = ask_one(client, q, c, r)
        except anthropic.AuthenticationError:
            raise
        except anthropic.APIStatusError as error:
            with lock:
                if error.status_code == 402:            # DeepSeek: insufficient balance
                    stopped.append("the DeepSeek balance ran out; top it up, then rerun")
                failures.append(f"{q['id']} c{c} r{r}: HTTP {error.status_code}")
            print(f"  FAILED {q['id']} c{c} r{r}: HTTP {error.status_code}")
            return
        except anthropic.APIError as error:
            with lock:
                failures.append(f"{q['id']} c{c} r{r}: {type(error).__name__}")
            print(f"  FAILED {q['id']} c{c} r{r}: {type(error).__name__}")
            return
        raw_path(q["id"], c, r).write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n",
                                          encoding="utf-8", newline="\n")
        u = record["usage"]
        with lock:
            spent += record["cost_cny"]
            total = spent
        problem = f", {record['parse_error']}" if record["parse_error"] else ""
        print(f"  {q['id']} c{c} r{r}: {record['stop_reason']}{problem}, in {u.get('input_tokens') or 0:,}"
              f" + cache {u.get('cache_read_input_tokens') or 0:,}, out {u.get('output_tokens') or 0:,}, "
              f"CNY {record['cost_cny']:.3f} {record['price_period']} (total {total:.2f})")

    try:
        for c in conditions:
            items = [item for item in todo if item[1] == c]
            if not items:
                continue
            print(f"\ncondition {c}: {CONDITIONS[c]}")
            first_answer = not any(RAW.glob(f"*_c{c}_r*.json"))
            if first_answer:            # fill DeepSeek's prompt cache before the parallel calls
                work(items[0])
                items = items[1:]
            with ThreadPoolExecutor(max_workers=args.workers) as pool:
                for future in as_completed([pool.submit(work, item) for item in items]):
                    future.result()
    except anthropic.AuthenticationError:
        print("\nDeepSeek rejected the key during the run. Check it with eval/run_eval.py key, "
              "then rerun: saved answers are kept.")
        return 1
    print(f"\nspent about CNY {spent:.2f} in this session (token counts at list prices)")
    try:
        _, balances, after = balance(key)
        if before is not None and after is not None:
            print(f"balance went from CNY {before:.2f} to {after:.2f} (it can lag a few minutes)")
        else:
            print(f"balance now: {balances}")
    except (OSError, ValueError):
        pass
    if spent >= args.max_cost:
        print(f"stopped at the --max-cost budget of CNY {args.max_cost:.2f}; rerun to continue")
    for reason in stopped[:1]:
        print(f"stopped: {reason}")
    for failure in failures:
        print(f"FAILED {failure}")
    return 1 if failures else 0


# ---------------------------------------------------------------------------
# check
# ---------------------------------------------------------------------------

def answer_id(question_id: str, condition: int, run: int) -> str:
    digest = hashlib.sha256(f"{BLIND_SALT}|{question_id}|{condition}|{run}".encode()).hexdigest()
    return f"{question_id}-{digest[:4]}"


def preview(columns: list, rows: list, limit: int = 12) -> str:
    def cell(value) -> str:
        if isinstance(value, float):
            return f"{value:.6g}" if abs(value) < 1e6 else f"{value:,.2f}"
        if isinstance(value, (date, datetime)):
            return value.isoformat()
        return str(value)
    lines = [" | ".join(columns)] + [" | ".join(cell(v) for v in row) for row in rows[:limit]]
    if len(rows) > limit:
        lines.append(f"... {len(rows) - limit} more rows")
    return "\n".join(lines)


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    return list(csv.DictReader(io.StringIO(text, newline="")))


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as f:      # BOM: Excel reads UTF-8
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def load_answers() -> list[dict]:
    records = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(RAW.glob("*.json"))]
    return sorted(records, key=lambda r: (r["question_id"], r["condition"], r["run"]))


def cmd_check(args) -> int:
    ensure_eval_db()
    questions = {q["id"]: q for q in load_questions()}
    records = load_answers()
    if not records:
        print("no saved answers: run `ask` first")
        return 1
    answers, sheet, key = [], [], []
    graded = {row["answer_id"]: row for row in read_csv(SHEET)}
    ids = [answer_id(r["question_id"], r["condition"], r["run"]) for r in records]
    if len(set(ids)) != len(ids):
        raise SystemExit("two answers got the same blind id: change BLIND_SALT before grading")
    for rec in records:
        q = questions[rec["question_id"]]
        if rec["sql"].strip():
            status, columns, rows, error = run_sql(rec["sql"])
        else:
            status, columns, rows, error = "no sql", [], [], rec.get("parse_error", "")
        number, matched = score_number(q, rows) if status == "ok" else (0, "")
        aid = answer_id(rec["question_id"], rec["condition"], rec["run"])
        answers.append({
            "answer_id": aid, "question_id": rec["question_id"], "condition": rec["condition"],
            "run": rec["run"], "model": rec["model"], "parse_error": rec.get("parse_error", ""),
            "stop_reason": rec["stop_reason"], "sql_status": status, "sql_error": error,
            "result_rows": len(rows), "c4_number": number, "c4_matched": matched,
            "cost_cny": rec["cost_cny"], "price_period": rec.get("price_period", ""),
            "reply": rec["reply"], "sql": rec["sql"],
            "result_preview": preview(columns, rows) if status == "ok" else "",
        })
        key.append({"answer_id": aid, "question_id": rec["question_id"],
                    "condition": rec["condition"], "run": rec["run"]})
        old = graded.get(aid, {})
        sheet.append({
            "answer_id": aid, "question_id": q["id"], "question": q["question"],
            "governed_answer": q["governed_answer"],
            "rubric_metric": q["rubric"]["metric"], "rubric_time": q["rubric"]["time"],
            "rubric_ambiguity": q["rubric"]["ambiguity"],
            "reply": (f"[not a readable JSON answer] {rec.get('raw_text', '')}"
                      if rec.get("parse_error") else rec["reply"]),
            "sql": rec["sql"], "sql_status": status,
            "result_preview": preview(columns, rows) if status == "ok" else error,
            "c1_metric": old.get("c1_metric", ""), "c2_time": old.get("c2_time", ""),
            "c3_ambiguity": old.get("c3_ambiguity", ""), "grader_notes": old.get("grader_notes", ""),
        })
    sheet.sort(key=lambda row: (row["question_id"], row["answer_id"]))   # hides condition and run
    write_csv(ANSWERS, list(answers[0]), answers)
    write_csv(KEY, list(key[0]), key)
    write_csv(SHEET, list(sheet[0]), sheet)

    print(f"{len(records)} answers: criterion 4 scored, SQL status:")
    for c in sorted({a["condition"] for a in answers}):
        rows = [a for a in answers if a["condition"] == c]
        status = {s: sum(a["sql_status"] == s for a in rows) for s in ("ok", "error", "timeout", "no sql")}
        print(f"  condition {c}: {sum(a['c4_number'] for a in rows)}/{len(rows)} numbers right; "
              + ", ".join(f"{k} {v}" for k, v in status.items() if v))
    pending = sum(1 for row in sheet if "" in (row["c1_metric"], row["c2_time"], row["c3_ambiguity"]))
    print(f"wrote {ANSWERS.name}, {KEY.name} and {SHEET.name}; {pending} answers still to grade by hand")
    return 0


# ---------------------------------------------------------------------------
# score
# ---------------------------------------------------------------------------

def change(before: int, after: int) -> str:
    if after > before:
        return f"raised the score from {before} to {after}"
    if after < before:
        return f"lowered the score from {before} to {after}"
    return f"left the score unchanged at {before}"


def cmd_score(args) -> int:
    questions = load_questions()
    answers = {row["answer_id"]: row for row in read_csv(ANSWERS)}
    sheet = {row["answer_id"]: row for row in read_csv(SHEET)}
    if not answers or not sheet:
        print("run `check` first")
        return 1
    problems = [f"{aid}: {field} is {row[field]!r}" for aid, row in sheet.items()
                for field in ("c1_metric", "c2_time", "c3_ambiguity") if row[field].strip() not in ("0", "1")]
    if problems:
        print(f"{len(problems)} grades missing or not 0/1, for example:")
        for problem in problems[:10]:
            print(f"  {problem}")
        return 1

    per_cell: dict[tuple[str, int], list[dict]] = {}
    for aid, a in answers.items():
        s = sheet[aid]
        per_cell.setdefault((a["question_id"], int(a["condition"])), []).append({
            "c1_metric": int(s["c1_metric"]), "c2_time": int(s["c2_time"]),
            "c3_ambiguity": int(s["c3_ambiguity"]), "c4_number": int(a["c4_number"])})
    conditions = sorted({c for _, c in per_cell})
    scores = []
    for q in questions:
        for c in conditions:
            runs = per_cell.get((q["id"], c), [])
            row = {"question_id": q["id"], "category": q["category"], "condition": c, "runs": len(runs)}
            for criterion in CRITERIA:     # a missing run counts as 0
                row[criterion] = int(sum(r[criterion] for r in runs) * 2 > RUNS)
            row["total"] = sum(row[k] for k in CRITERIA)
            scores.append(row)
    write_csv(SCORES, list(scores[0]), scores)

    def total(c: int, criterion: str | None = None) -> int:
        return sum(r[criterion] if criterion else r["total"] for r in scores if r["condition"] == c)

    lines = ["| Question | Category | " + " | ".join(f"{c}. {CONDITIONS[c]}" for c in conditions) + " |",
             "| --- | --- |" + " ---: |" * len(conditions)]
    for q in questions:
        cells = [str(next(r["total"] for r in scores if r["question_id"] == q["id"] and r["condition"] == c))
                 for c in conditions]
        lines.append(f"| {q['id']}. {q['question']} | {CATEGORIES[q['category']]} | " + " | ".join(cells) + " |")
    lines.append("| **Total, of 48** | | " + " | ".join(f"**{total(c)}**" for c in conditions) + " |")
    lines += ["", "Questions that pass each criterion, of 12:", "",
              "| Criterion | " + " | ".join(f"{c}. {CONDITIONS[c]}" for c in conditions) + " |",
              "| --- |" + " ---: |" * len(conditions)]
    for criterion, label in CRITERIA.items():
        lines.append(f"| {label} | " + " | ".join(str(total(c, criterion)) for c in conditions) + " |")

    records = load_answers()
    unreadable = sum(1 for r in records if r.get("parse_error"))
    errors = sum(1 for a in answers.values() if a["sql_status"] != "ok")
    cost = sum(r["cost_cny"] for r in records)
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    headline = []
    if 1 in conditions and 2 in conditions:
        headline.append(f"On 12 ambiguous questions, adding the glossary {change(total(1), total(2))} (of 48).")
    if 2 in conditions and 3 in conditions:
        headline.append(f"Adding the ontology on top of the glossary {change(total(2), total(3))}.")
    if 1 in conditions and 4 in conditions:
        reverse = f"In the other order, adding the ontology alone {change(total(1), total(4))}"
        if 3 in conditions:
            reverse += f", and adding the glossary on top of it {change(total(4), total(3))}"
        headline.append(reverse + ".")
    notes = [
        f"- Model `{manifest.get('model', MODEL)}` through DeepSeek's Anthropic-format API, thinking "
        f"`{manifest.get('thinking', THINKING)}`, effort `{manifest.get('effort', EFFORT)}`, "
        f"{len(records)} answers ({RUNS} runs per question and condition; each criterion keeps the "
        f"majority of the runs). Run started {manifest.get('started_at', 'n/a')}."
        + "".join(f" Condition {c} was added on {when[:10]}, with the same model, settings, questions "
                  "and instructions." for c, when in sorted(manifest.get("conditions_added", {}).items())),
        f"- Criteria 1-3 graded by hand against [rubric.md](rubric.md) by {args.grader}, from a sheet "
        "that hides the condition. Criterion 4 is scored by `run_eval.py check`.",
        f"- {errors} answers had SQL that failed to run or returned nothing; they score 0 on criterion 4.",
        f"- {unreadable} answers were not a readable JSON answer; the grading sheet shows their raw text."
        if unreadable else "- Every answer was readable JSON.",
        f"- API cost of the run: about CNY {cost:.2f}, from token counts at DeepSeek's list prices.",
        "- Illustrative, not a benchmark: 12 questions written by the author, one model, synthetic data.",
    ]
    block = "\n".join([" ".join(headline), "", *lines, "", *notes])
    SUMMARY.write_text("# Eval results\n\n" + block + "\n", encoding="utf-8", newline="\n")
    write_if_changed(README, replace_block(README.read_text(encoding="utf-8"), README_MARKERS, block,
                                           README.name))
    if ROOT_README.exists():        # the repository's front page carries the headline and the totals
        summary = [" ".join(headline), "",
                   "| Context given to the model | Score, of 48 |", "| --- | ---: |",
                   *(f"| {c}. {CONDITIONS[c]} | {total(c)} |" for c in conditions), "",
                   f"DeepSeek `{manifest.get('model', MODEL)}`, {RUNS} runs per question and context. Criteria "
                   f"1-3 graded by {args.grader}. Illustrative, not a benchmark: 12 questions written by the "
                   "author, one model, synthetic data. Method, per-question scores and every answer: "
                   "[eval/README.md](eval/README.md)."]
        write_if_changed(ROOT_README, replace_block(ROOT_README.read_text(encoding="utf-8"),
                                                    ROOT_README_MARKERS, "\n".join(summary), "README.md"))
    print(block)
    return 0


# ---------------------------------------------------------------------------

def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("gold", help="check the gold SQL and write the rubric")
    p.add_argument("--freeze", action="store_true", help="fill in empty gold values (before any run)")
    p.add_argument("--check", action="store_true", help="change nothing; exit 1 if rubric.md is stale")
    p.add_argument("--rebuild", action="store_true", help="rebuild the eval tables first")
    for name, text in (("plan", "estimate prompt sizes and cost"), ("ask", "call the DeepSeek API")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--questions", help="comma-separated ids, e.g. A1,B2 (default: all)")
        p.add_argument("--conditions", help="comma-separated, e.g. 1,3 (default: all four)")
        p.add_argument("--runs", type=int, default=RUNS, help=f"runs per question (default {RUNS})")
        if name == "ask":
            p.add_argument("--yes", action="store_true", help="make the calls (they cost money)")
            p.add_argument("--workers", type=int, default=4, help="parallel calls (default 4)")
            p.add_argument("--max-cost", type=float, default=10.0,
                           help="stop starting calls after this many CNY (default 10)")
    sub.add_parser("key", help="check, for free, that the DeepSeek API key works")
    sub.add_parser("check", help="run the answers' SQL, score criterion 4, write the grading sheet")
    p = sub.add_parser("score", help="aggregate the graded sheet into the score tables")
    p.add_argument("--grader", required=True, help="who graded criteria 1-3, for the record")
    args = parser.parse_args()
    return {"gold": cmd_gold, "plan": cmd_plan, "key": cmd_key, "ask": cmd_ask, "check": cmd_check,
            "score": cmd_score}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
