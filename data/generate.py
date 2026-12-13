"""Generate the synthetic dataset for Beer Metrics Context Pack (Module B).

SYNTHETIC DATA. Brand names are Constellation Brands' public beer brands.
Every distributor, retailer, volume, price and transaction is invented; no
company data is used. data/README.md explains the rules in plain words.

Run from the repository root (one command):
    .venv\\Scripts\\python.exe data\\generate.py

Writes, replacing any earlier output:
    data/output/synthetic_beer_metrics.duckdb      tables (data/schema.sql) and views (data/metrics.sql)
    data/output/parquet/synthetic_<table>.parquet  one file per table, for Power BI
"""
from __future__ import annotations

import csv
import math
import random
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "output"
DB_PATH = OUT / "synthetic_beer_metrics.duckdb"
PARQUET_DIR = OUT / "parquet"

SEED = 20260228                                   # the last day of Fiscal 2026
START, END = date(2024, 3, 1), date(2026, 2, 28)  # Fiscal 2025 and Fiscal 2026
HORIZON = 63                                      # days past END that distributors plan for
DAYS = [START + timedelta(n) for n in range((END - START).days + 1)]
EXT = DAYS + [END + timedelta(n) for n in range(1, HORIZON + 1)]
N = len(DAYS)

ANNUAL_CE = 20_000_000   # rough national depletions per year; deliberately not the company's scale
DEPLETION_NOISE = 0.20   # lognormal sigma per distributor x SKU x channel x day
WEEKLY_SHOCK = 0.06      # lognormal sigma per distributor x week
PRICE_GROWTH = 0.015     # yearly increase in net price per case equivalent

rng = random.Random(SEED)

# ------------------------------------------------------------- reference data
STATES = [  # USPS code, name, U.S. Census Bureau region
    ("AL", "Alabama", "South"), ("AK", "Alaska", "West"), ("AZ", "Arizona", "West"),
    ("AR", "Arkansas", "South"), ("CA", "California", "West"), ("CO", "Colorado", "West"),
    ("CT", "Connecticut", "Northeast"), ("DE", "Delaware", "South"),
    ("DC", "District of Columbia", "South"), ("FL", "Florida", "South"), ("GA", "Georgia", "South"),
    ("HI", "Hawaii", "West"), ("ID", "Idaho", "West"), ("IL", "Illinois", "Midwest"),
    ("IN", "Indiana", "Midwest"), ("IA", "Iowa", "Midwest"), ("KS", "Kansas", "Midwest"),
    ("KY", "Kentucky", "South"), ("LA", "Louisiana", "South"), ("ME", "Maine", "Northeast"),
    ("MD", "Maryland", "South"), ("MA", "Massachusetts", "Northeast"), ("MI", "Michigan", "Midwest"),
    ("MN", "Minnesota", "Midwest"), ("MS", "Mississippi", "South"), ("MO", "Missouri", "Midwest"),
    ("MT", "Montana", "West"), ("NE", "Nebraska", "Midwest"), ("NV", "Nevada", "West"),
    ("NH", "New Hampshire", "Northeast"), ("NJ", "New Jersey", "Northeast"),
    ("NM", "New Mexico", "West"), ("NY", "New York", "Northeast"), ("NC", "North Carolina", "South"),
    ("ND", "North Dakota", "Midwest"), ("OH", "Ohio", "Midwest"), ("OK", "Oklahoma", "South"),
    ("OR", "Oregon", "West"), ("PA", "Pennsylvania", "Northeast"), ("RI", "Rhode Island", "Northeast"),
    ("SC", "South Carolina", "South"), ("SD", "South Dakota", "Midwest"), ("TN", "Tennessee", "South"),
    ("TX", "Texas", "South"), ("UT", "Utah", "West"), ("VT", "Vermont", "Northeast"),
    ("VA", "Virginia", "South"), ("WA", "Washington", "West"), ("WV", "West Virginia", "South"),
    ("WI", "Wisconsin", "Midwest"), ("WY", "Wyoming", "West"),
]

# sku_id, brand_family, brand, consumer package, pack format, units per shipping case,
# fl oz per unit, share of national volume, net price per case equivalent in FY2025 (USD).
# Brand names are real; packages, case configurations, shares and prices are invented.
PRODUCTS = [
    ("SKU01", "Modelo", "Modelo Especial", "12 oz bottle 12-pack", "multipack", 24, 12, 0.130, 20.50),
    ("SKU02", "Modelo", "Modelo Especial", "12 oz can 24-pack", "multipack", 24, 12, 0.120, 19.75),
    ("SKU03", "Modelo", "Modelo Especial", "12 oz can 18-pack", "multipack", 18, 12, 0.080, 20.00),
    ("SKU04", "Modelo", "Modelo Especial", "24 oz can", "single-serve", 12, 24, 0.060, 21.50),
    ("SKU05", "Modelo", "Modelo Negra", "12 oz bottle 12-pack", "multipack", 24, 12, 0.030, 21.00),
    ("SKU06", "Modelo", "Modelo Chelada", "Especial 24 oz can", "single-serve", 12, 24, 0.030, 23.50),
    ("SKU07", "Modelo", "Modelo Chelada", "Limon y Sal 24 oz can", "single-serve", 12, 24, 0.020, 23.50),
    ("SKU08", "Modelo", "Modelo Oro", "12 oz can 12-pack", "multipack", 24, 12, 0.020, 20.00),
    ("SKU09", "Corona", "Corona Extra", "12 oz bottle 12-pack", "multipack", 24, 12, 0.100, 20.25),
    ("SKU10", "Corona", "Corona Extra", "12 oz can 24-pack", "multipack", 24, 12, 0.070, 19.50),
    ("SKU11", "Corona", "Corona Extra", "7 oz bottle 24-pack", "multipack", 24, 7, 0.030, 24.00),
    ("SKU12", "Corona", "Corona Extra", "12 oz bottle 18-pack", "multipack", 18, 12, 0.040, 19.75),
    ("SKU13", "Corona", "Corona Premier", "12 oz bottle 12-pack", "multipack", 24, 12, 0.050, 21.50),
    ("SKU14", "Corona", "Corona Familiar", "32 oz bottle", "single-serve", 12, 32, 0.030, 18.50),
    ("SKU15", "Corona", "Corona Light", "12 oz bottle 12-pack", "multipack", 24, 12, 0.020, 19.50),
    ("SKU16", "Pacifico", "Pacifico", "12 oz bottle 12-pack", "multipack", 24, 12, 0.055, 21.00),
    ("SKU17", "Pacifico", "Pacifico", "24 oz can", "single-serve", 12, 24, 0.030, 21.50),
    ("SKU18", "Victoria", "Victoria", "12 oz bottle 12-pack", "multipack", 24, 12, 0.035, 18.25),
    ("SKU19", "Victoria", "Victoria", "32 oz bottle", "single-serve", 12, 32, 0.020, 17.75),
]

# Yearly depletion trend by brand. The directions resemble the company's public
# brand commentary so the data feels plausible; the sizes are invented and kept
# visibly different from any published figure.
BRAND_GROWTH = {
    "Modelo Especial": -0.045, "Modelo Negra": -0.01, "Modelo Chelada": 0.02, "Modelo Oro": -0.06,
    "Corona Extra": -0.095, "Corona Premier": -0.04, "Corona Familiar": 0.0, "Corona Light": -0.10,
    "Pacifico": 0.06, "Victoria": 0.07,
}

# channel_id, premise type, channel type, share of a multipack SKU's depletions,
# share of a single-serve SKU's depletions
CHANNELS = [
    ("OFF_GROCERY", "off-premise", "Grocery", 0.33, 0.18),
    ("OFF_CONVENIENCE", "off-premise", "Convenience & Gas", 0.15, 0.50),
    ("OFF_LIQUOR", "off-premise", "Liquor Store", 0.15, 0.18),
    ("OFF_MASS_CLUB", "off-premise", "Mass & Club", 0.20, 0.04),
    ("ON_BAR_RESTAURANT", "on-premise", "Bar & Restaurant", 0.13, 0.08),
    ("ON_HOTEL_VENUE", "on-premise", "Hotel & Venue", 0.04, 0.02),
]
SEASON_AMPLITUDE = {"off-premise": 0.24, "on-premise": 0.32}   # on-premise swings more with summer

# 30 fictional distributors, weighted toward the West and Southwest.
DISTRIBUTOR_STATES = (["CA"] * 5 + ["TX"] * 5 + ["FL"] * 3 + ["AZ"] * 2 + ["IL"] * 2 + ["NY"] * 2
                      + ["NV", "NM", "CO", "GA", "NC", "NJ", "WA", "OK", "TN", "PA", "OR"])
STATE_WEIGHT = {"CA": 1.6, "TX": 1.6, "AZ": 1.3, "NV": 1.2, "FL": 1.2, "NM": 1.1, "IL": 1.0, "NY": 1.0,
                "CO": 0.9, "NJ": 0.9, "GA": 0.8, "NC": 0.8, "WA": 0.8, "OR": 0.8, "PA": 0.8,
                "OK": 0.7, "TN": 0.7}
WEST = {"CA", "AZ", "NV", "NM", "CO", "WA", "OR"}
SHIP_PATTERNS = [(0, 3), (1, 4), (0, 2), (1, 3), (2, 4)]   # two delivery weekdays, 0 = Monday
DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


# ------------------------------------------------------------------ calendar
def fiscal_year(d: date) -> int:
    """Fiscal years run 1 March to the end of February, named for the year they end in."""
    return d.year + 1 if d.month >= 3 else d.year


def nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    return first + timedelta((weekday - first.weekday()) % 7 + 7 * (n - 1))


def last_weekday(year: int, month: int, weekday: int) -> date:
    last = date(year + month // 12, month % 12 + 1, 1) - timedelta(1)
    return last - timedelta((last.weekday() - weekday) % 7)


def observed(d: date) -> date:
    """A Saturday holiday is observed on Friday, a Sunday one on Monday."""
    return d + timedelta({5: -1, 6: 1}.get(d.weekday(), 0))


def federal_holidays(year: int) -> dict[date, str]:
    return {
        observed(date(year, 1, 1)): "New Year's Day",
        nth_weekday(year, 1, 0, 3): "Martin Luther King Jr. Day",
        nth_weekday(year, 2, 0, 3): "Washington's Birthday",
        last_weekday(year, 5, 0): "Memorial Day",
        observed(date(year, 6, 19)): "Juneteenth",
        observed(date(year, 7, 4)): "Independence Day",
        nth_weekday(year, 9, 0, 1): "Labor Day",
        nth_weekday(year, 10, 0, 2): "Columbus Day",
        observed(date(year, 11, 11)): "Veterans Day",
        nth_weekday(year, 11, 3, 4): "Thanksgiving Day",
        observed(date(year, 12, 25)): "Christmas Day",
    }


HOLIDAYS = {d: name for y in range(START.year - 1, END.year + 2) for d, name in federal_holidays(y).items()}


def is_selling_day(d: date) -> bool:
    """Project assumption: Monday-Friday, not a federal holiday (glossary selling_days, open question Q7)."""
    return d.weekday() < 5 and d not in HOLIDAYS


def dim_date_rows() -> list[tuple]:
    rows = []
    for d in DAYS:
        fy = fiscal_year(d)
        fy_start = date(fy - 1, 3, 1)
        day_of_fy = (d - fy_start).days + 1
        fiscal_month = (d.month - 3) % 12 + 1
        fiscal_quarter = (fiscal_month - 1) // 3 + 1
        fiscal_week = (day_of_fy - 1) // 7 + 1
        rows.append((d, d.year, d.month, d.isoweekday(), DAY_NAMES[d.weekday()],
                     fy, f"FY{fy}", fiscal_quarter, f"Q{fiscal_quarter} FY{fy}", fiscal_month,
                     fiscal_week, fy_start + timedelta(7 * (fiscal_week - 1)), day_of_fy,
                     HOLIDAYS.get(d), is_selling_day(d)))
    return rows


def product_rows() -> list[tuple]:
    return [(sku, f"{brand} {package}", brand, family, package, fmt, units, float(oz), units * oz / 288)
            for sku, family, brand, package, fmt, units, oz, _share, _price in PRODUCTS]


# -------------------------------------------------------------------- demand
def season(d: date, amplitude: float) -> float:
    """Smooth yearly curve: high in summer (peak about 1 July), low in winter."""
    return 1 + amplitude * math.cos(2 * math.pi * (d.timetuple().tm_yday - 182) / 365.25)


def occasions(year: int) -> dict[date, float]:
    """Consumer occasions, and the lift they give depletions in the 7 days before them."""
    return {
        date(year, 5, 5): 0.35,             # Cinco de Mayo
        last_weekday(year, 5, 0): 0.15,     # Memorial Day
        date(year, 7, 4): 0.25,             # Independence Day
        nth_weekday(year, 9, 0, 1): 0.12,   # Labor Day
        nth_weekday(year, 2, 6, 2): 0.10,   # Super Bowl Sunday
        date(year, 12, 31): 0.10,           # New Year's Eve
    }


def occasion_lift() -> list[float]:
    lift = {d: 1.0 for d in EXT}
    for y in range(START.year, END.year + 2):
        for day, up in occasions(y).items():
            for k in range(1, 8):
                t = day - timedelta(k)
                if t in lift:
                    lift[t] = max(lift[t], 1 + up)
    return [lift[d] for d in EXT]


def delivery_scale() -> list[float]:
    """Depletions happen on selling days only. Each selling day carries (days in
    the fiscal year / selling days in it) days of demand, so a year's volume
    matches demand while a period with fewer selling days gets less volume."""
    scale = {}
    for fy in range(fiscal_year(START), fiscal_year(EXT[-1]) + 1):
        first = date(fy - 1, 3, 1)
        days = [first + timedelta(n) for n in range((date(fy, 3, 1) - first).days)]
        scale[fy] = len(days) / sum(is_selling_day(d) for d in days)
    return [scale[fiscal_year(d)] if is_selling_day(d) else 0.0 for d in EXT]


def regional_tilt(state: str, brand: str) -> float:
    if brand == "Pacifico":
        return 1.6 if state in WEST else 0.75
    if brand == "Victoria":
        return 1.5 if state in {"TX", "OK", "CA", "AZ", "NM"} else 0.8
    return 1.0


# ---------------------------------------------------------- inventory policy
def interpolate(d: date, points: list[tuple[date, float]]) -> float:
    for (d0, v0), (d1, v1) in zip(points, points[1:]):
        if d0 <= d <= d1:
            return v0 + (v1 - v0) * (d - d0).days / (d1 - d0).days
    return points[0][1] if d < points[0][0] else points[-1][1]


# Normal days of forward demand a distributor holds: up a little over Fiscal
# 2025, cut over Fiscal 2026, so FY2026 shipments fall more than depletions.
BASE_DAYS_ON_HAND = [(date(2024, 3, 1), 17.0), (date(2025, 2, 28), 18.0), (date(2026, 2, 28), 14.0)]


def seasonal_build(d: date) -> float:
    """Extra days held for summer: built from 6 to 2 weeks before Memorial Day,
    held through Independence Day, drawn below normal after Labor Day."""
    y = d.year
    memorial, labor = last_weekday(y, 5, 0), nth_weekday(y, 9, 0, 1)
    points = [(memorial - timedelta(42), 0.0), (memorial - timedelta(14), 8.0), (date(y, 7, 4), 8.0),
              (labor + timedelta(14), -3.0), (date(y, 10, 31), 0.0)]
    return interpolate(d, points) if points[0][0] < d < points[-1][0] else 0.0


def target_days_on_hand(d: date) -> float:
    return interpolate(d, BASE_DAYS_ON_HAND) + seasonal_build(d)


# ---------------------------------------------------------------- simulation
def stochastic_round(x: float) -> int:
    """Round up with probability equal to the fraction, so small volumes keep their expected total."""
    whole = math.floor(x)
    return whole + (rng.random() < x - whole)


def simulate(tmp: Path) -> tuple[list[tuple], list[tuple], int]:
    """Simulate each distributor x SKU day by day: depletions follow demand,
    shipments follow the distributor's inventory policy. Facts go to CSV files
    in tmp; returns dim_distributor rows, seed rows and the stockout count."""
    occ, scale = occasion_lift(), delivery_scale()
    seas = {premise: [season(d, a) for d in EXT] for premise, a in SEASON_AMPLITUDE.items()}
    seas_mix = {fmt: [sum((multi if fmt == "multipack" else single) * seas[premise][i]
                          for _cid, premise, _ctype, multi, single in CHANNELS) for i in range(len(EXT))]
                for fmt in ("multipack", "single-serve")}
    target = [target_days_on_hand(d) for d in EXT]
    fy_price = {fy: (1 + PRICE_GROWTH) ** (fy - fiscal_year(START)) for fy in {fiscal_year(d) for d in DAYS}}

    distributors = [{"id": f"D{n:02d}", "name": f"Distributor {n:02d} ({state})", "state": state,
                     "size": STATE_WEIGHT[state] * rng.lognormvariate(0, 0.35),
                     "ship_days": rng.choice(SHIP_PATTERNS)}
                    for n, state in enumerate(DISTRIBUTOR_STATES, start=1)]
    size_total = sum(x["size"] for x in distributors)
    noise_mu = -DEPLETION_NOISE ** 2 / 2
    seed_rows, stockouts = [], 0

    with open(tmp / "fact_shipments.csv", "w", newline="") as fs, \
         open(tmp / "fact_depletions.csv", "w", newline="") as fd:
        ships, depls = csv.writer(fs), csv.writer(fd)
        ships.writerow(["date_key", "distributor_id", "sku_id", "cases", "net_sales_usd"])
        depls.writerow(["date_key", "distributor_id", "sku_id", "channel_id", "cases"])

        for x in distributors:
            daily_ce = ANNUAL_CE / 365 * x["size"] / size_total
            weights = {}
            for sku, _family, brand, _package, _fmt, _units, _oz, share, _price in PRODUCTS:
                if share >= 0.04 or rng.random() < 0.75:   # smaller SKUs are not carried everywhere
                    weights[sku] = share * regional_tilt(x["state"], brand) * rng.lognormvariate(0, 0.15)
            weight_total = sum(weights.values())
            shocks = [rng.lognormvariate(-WEEKLY_SHOCK ** 2 / 2, WEEKLY_SHOCK) for _ in range(len(EXT) // 7 + 1)]
            ship_idx = [i for i, d in enumerate(EXT) if is_selling_day(d) and d.weekday() in x["ship_days"]]
            next_ship = dict(zip(ship_idx, ship_idx[1:]))

            for sku, _family, brand, _package, fmt, units, oz, _share, price in PRODUCTS:
                if sku not in weights:
                    continue
                ce = units * oz / 288
                base = daily_ce * weights[sku] / weight_total / ce            # cases per calendar day
                growth = 1 + BRAND_GROWTH[brand]
                common = [base * occ[i] * scale[i] * growth ** (i / 365) for i in range(len(EXT))]
                expected = [[common[i] * (multi if fmt == "multipack" else single) * seas[premise][i]
                             for i in range(len(EXT))]
                            for _cid, premise, _ctype, multi, single in CHANNELS]
                prefix = [0.0]      # expected depletions, the distributor's day-by-day forecast
                for v in map(sum, zip(*expected)):
                    prefix.append(prefix[-1] + v)
                plan = [0.0]        # smooth demand per calendar day (no occasions, no weekends) for stock targets
                for i in range(len(EXT)):
                    plan.append(plan[-1] + base * growth ** (i / 365) * seas_mix[fmt][i])

                def planned_avg(i: int) -> float:
                    return (plan[i + 28] - plan[i]) / 28

                inventory = round(target[0] * planned_avg(0))
                seed_rows.append((x["id"], sku, inventory * ce))
                for i, d in enumerate(DAYS):
                    j = next_ship.get(i)
                    if j is not None:   # delivery day: cover demand until the next delivery, then reach target
                        need = prefix[j] - prefix[i] + target[j] * planned_avg(j) - inventory
                        if need > 0:
                            cases = math.ceil(need)
                            inventory += cases
                            net = cases * ce * price * fy_price[fiscal_year(d)]
                            ships.writerow([d.isoformat(), x["id"], sku, cases, f"{net:.2f}"])
                    if scale[i] > 0:    # selling day
                        shock = shocks[i // 7]
                        qty = [stochastic_round(col[i] * shock * rng.lognormvariate(noise_mu, DEPLETION_NOISE))
                               for col in expected]
                        total = sum(qty)
                        if total > inventory:   # cannot sell what is not in the warehouse
                            stockouts += 1
                            qty = [math.floor(q * inventory / total) for q in qty]
                            total = sum(qty)
                        inventory -= total
                        for (cid, *_rest), q in zip(CHANNELS, qty):
                            if q:
                                depls.writerow([d.isoformat(), x["id"], sku, cid, q])

    distributor_rows = [(x["id"], x["name"], x["state"]) for x in distributors]
    return distributor_rows, seed_rows, stockouts


# ------------------------------------------------------------------ database
TABLE_ORDER = {
    "dim_geography": "state_code",
    "dim_date": "date_key",
    "dim_product": "sku_id",
    "dim_distributor": "distributor_id",
    "dim_channel": "channel_id",
    "fact_shipments": "date_key, distributor_id, sku_id",
    "fact_depletions": "date_key, distributor_id, sku_id, channel_id",
    "seed_opening_inventory": "distributor_id, sku_id",
}


def build_database(tmp: Path, distributor_rows: list[tuple], seed_rows: list[tuple]) -> duckdb.DuckDBPyConnection:
    PARQUET_DIR.mkdir(parents=True, exist_ok=True)
    for stale in (DB_PATH, Path(f"{DB_PATH}.wal")):
        stale.unlink(missing_ok=True)
    con = duckdb.connect(str(DB_PATH))
    con.execute((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
    con.executemany("INSERT INTO dim_geography VALUES (?, ?, ?)", STATES)
    con.executemany(f"INSERT INTO dim_date VALUES ({', '.join(['?'] * 15)})", dim_date_rows())
    con.executemany("INSERT INTO dim_product VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", product_rows())
    con.executemany("INSERT INTO dim_distributor VALUES (?, ?, ?)", distributor_rows)
    con.executemany("INSERT INTO dim_channel VALUES (?, ?, ?)", [c[:3] for c in CHANNELS])
    con.executemany("INSERT INTO seed_opening_inventory VALUES (?, ?, ?)", seed_rows)
    for table in ("fact_shipments", "fact_depletions"):
        con.execute(f"COPY {table} FROM '{(tmp / f'{table}.csv').as_posix()}' (HEADER)")
    con.execute((ROOT / "data" / "metrics.sql").read_text(encoding="utf-8"))
    return con


def export_parquet(con: duckdb.DuckDBPyConnection) -> None:
    for table, order in TABLE_ORDER.items():
        path = (PARQUET_DIR / f"synthetic_{table}.parquet").as_posix()
        con.execute(f"COPY (SELECT * FROM {table} ORDER BY {order}) TO '{path}' "
                    "(FORMAT parquet, COMPRESSION zstd, KV_METADATA {synthetic_data: 'true', "
                    "note: 'SYNTHETIC DATA generated by data/generate.py - not Constellation Brands data'})")


def summarize(con: duckdb.DuckDBPyConnection, stockouts: int, seconds: float) -> None:
    print(f"SYNTHETIC DATA -> {DB_PATH.relative_to(ROOT)} and {PARQUET_DIR.relative_to(ROOT)}")
    for table in TABLE_ORDER:
        rows = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        print(f"  {table:<24}{rows:>12,} rows")
    years = con.execute("""
        SELECT fiscal_year, SUM(shipments_ce), SUM(depletions_ce), SUM(net_sales_usd)::DOUBLE
        FROM metrics_by_brand_quarter GROUP BY fiscal_year ORDER BY fiscal_year""").fetchall()
    for fy, ship, depl, sales in years:
        print(f"  FY{fy}: shipments {ship / 1e6:.2f}M CE, depletions {depl / 1e6:.2f}M CE, "
              f"net sales ${sales / 1e6:.1f}M")
    (fy0, s0, d0, n0), (fy1, s1, d1, n1) = years
    print(f"  FY{fy1} vs FY{fy0}: shipments {s1 / s0 - 1:+.1%}, depletions {d1 / d0 - 1:+.1%}, "
          f"net sales {n1 / n0 - 1:+.1%}")
    lo, hi = con.execute("SELECT MIN(days_of_inventory), MAX(days_of_inventory) "
                         "FROM metrics_by_fiscal_week WHERE fiscal_week <= 52").fetchone()
    print(f"  national days of inventory at week end: {lo:.1f} to {hi:.1f}; stockout days: {stockouts}")
    print(f"  finished in {seconds:.0f} s")


def main() -> None:
    started = time.time()
    with tempfile.TemporaryDirectory() as tmp:
        distributor_rows, seed_rows, stockouts = simulate(Path(tmp))
        con = build_database(Path(tmp), distributor_rows, seed_rows)
    export_parquet(con)
    summarize(con, stockouts, time.time() - started)
    con.close()


if __name__ == "__main__":
    main()
