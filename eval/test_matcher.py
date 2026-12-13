"""Check criterion 4's matcher (run_eval.py score_number) on hand-made results.

It must accept the gold numbers in the forms an answer may write them, and
reject the numbers that the wrong readings of each question give. Exits 1 if
any case fails. SYNTHETIC DATA.

    .venv\\Scripts\\python.exe eval\\test_matcher.py
"""

from __future__ import annotations

import sys
from decimal import Decimal

import run_eval

# (question, result rows, expected score, what the rows stand for)
ACCEPT = [
    ("A1", [(9657663.75,)], "depletions, unrounded"),
    ("A1", [(9658000,)], "depletions rounded to thousands"),
    ("A1", [("9,657,664 CE",)], "depletions as formatted text"),
    ("A1", [(Decimal("199978170.77"),)], "net sales as a DECIMAL"),
    ("A2", [(19512951.25,)], "depletions in CE"),
    ("A3", [(709896,)], "inventory rounded to a case"),
    ("B1", [(-0.0279,)], "depletion growth as a ratio"),
    ("B1", [(-2.79,)], "depletion growth in percent"),
    ("B1", [("-2.8%",)], "depletion growth as text"),
    ("B1", [(97.21,)], "depletion growth as an index"),
    ("B1", [(0.9721,)], "depletion growth as a ratio of levels"),
    ("B1", [(-5.13,)], "shipment growth in percent"),
    ("B1", [(3629389.0, 3733557.83)], "depletion levels of both quarters"),
    ("B2", [(5418601.08,)], "fiscal Q1 2026"),
    ("B3", [(2535665.17,)], "Corona family, fiscal Q3 and Q4"),
    ("C1", [("OFF_CONVENIENCE", 4308451.92), ("OFF_GROCERY", 5848009.25), ("OFF_LIQUOR", 3042309.0),
            ("OFF_MASS_CLUB", 3272919.42), ("ON_BAR_RESTAURANT", 2340112.92),
            ("ON_HOTEL_VENUE", 701148.75)], "depletions by channel"),
    ("C2", [(0.15586,)], "on-premise share as a ratio"),
    ("C2", [(15.59,)], "on-premise share in percent"),
    ("C2", [(15.6,)], "on-premise share rounded to 0.1 points"),
    ("C3", [("WA", 18.937), ("GA", 18.626), ("OR", 18.447)], "top three states"),
    ("C3", [("WA", 18.9), ("GA", 18.6), ("OR", 18.4)], "top three, rounded to 0.1 days"),
    ("D1", [(21.33,), (26.69,)], "days of inventory at both dates"),
    ("D1", [(21.3,), (26.7,)], "days of inventory rounded to 0.1"),
    ("D1", [(935347,), (1684257,)], "inventory at both dates"),
    ("D2", [(21.29, 16.51)], "days of inventory at both year ends"),
    ("D2", [(27629.33, 21689.33)], "inventory at both year ends"),
    ("D3", [(319266.92, 319865.33)], "week 52 of both years"),
    ("D3", [(-0.187,)], "week 52 growth in percent"),
]
REJECT = [
    ("A1", [(9700000,)], "depletions rounded too far (0.4% off)"),
    ("A1", [(9723181.5,)], "calendar 2025 depletions"),
    ("A1", [(8010741.75,)], "Modelo Especial only"),
    ("A1", [(200.0,)], "net sales in $ millions (the prompt asks for unformatted numbers)"),
    ("A2", [(20316884,)], "physical cases"),
    ("A3", [(16.6189,)], "days of inventory without the inventory"),
    ("B1", [(-3.04,)], "calendar Q4 2025 depletion growth, percent"),
    ("B1", [(-0.03041,)], "calendar Q4 2025 depletion growth, ratio"),
    ("B1", [(3959627.42, 4083818.5)], "calendar Q4 2025 and 2024 depletion levels"),
    ("B2", [(2351745.83,)], "calendar Q1 2026 (January and February)"),
    ("B2", [(3979295.0,)], "calendar Q1 2025"),
    ("B3", [(1707528.17,)], "Corona Extra only"),
    ("B3", [(3123146.17,)], "calendar second half of 2025"),
    ("C1", [("OFF_GROCERY", 5848009.25)], "one channel only"),
    ("C2", [(15.67,)], "fiscal 2025"),
    ("C2", [(0.15627,)], "all loaded years"),
    ("C2", [(0.1554,)], "net sales allocated by distributor and SKU depletion mix"),
    ("C3", [("WA", 18.82), ("GA", 18.68), ("OR", 18.45)], "average of SKU ratios per state"),
    ("C3", [("WA", 19.39), ("GA", 19.07), ("OR", 18.77)], "30-day window"),
    ("D1", [(21,), (27,)], "days of inventory rounded to whole days"),
    ("D1", [(18.81,), (20.45,)], "calendar Q1 2025"),
    ("D1", [(26.69,)], "end of the quarter only"),
    ("D2", [(-0.014, 0.001)], "flow growth only, without the inventory"),
    ("D3", [(65863.0, None)], "the stub week"),
]


def main() -> int:
    questions = {q["id"]: q for q in run_eval.load_questions()}
    failures = []
    for expected, cases in ((1, ACCEPT), (0, REJECT)):
        for qid, rows, note in cases:
            got, matched = run_eval.score_number(questions[qid], rows)
            if got != expected:
                failures.append(f"{qid} {note}: expected {expected}, got {got} {matched}".rstrip())
    for failure in failures:
        print(f"FAIL {failure}")
    if failures:
        return 1
    print(f"ok: criterion 4 accepts {len(ACCEPT)} forms of the gold numbers "
          f"and rejects {len(REJECT)} wrong readings")
    return 0


if __name__ == "__main__":
    sys.exit(main())
