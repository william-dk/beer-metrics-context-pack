-- assertions.sql - Beer Metrics Context Pack, data checks
--
-- Each block is one assertion: a query that returns the rows breaking a rule.
-- An assertion passes when its query returns no rows. checks/run_checks.py
-- runs them all against data/output/synthetic_beer_metrics.duckdb.
-- Phase 3 adds the Power BI consistency check (each measure equals its SQL at
-- brand x fiscal quarter) once the semantic model exists.

-- name: pk_unique
-- rule: Each fact table has at most one row per declared grain (no duplicate keys). The database does
--       not enforce the fact keys (data/schema.sql), so this check is what guarantees them.
SELECT 'fact_shipments' AS fact_table, date_key, distributor_id, sku_id, NULL AS channel_id, COUNT(*) AS row_count
FROM fact_shipments
GROUP BY date_key, distributor_id, sku_id
HAVING COUNT(*) > 1
UNION ALL
SELECT 'fact_depletions', date_key, distributor_id, sku_id, channel_id, COUNT(*)
FROM fact_depletions
GROUP BY date_key, distributor_id, sku_id, channel_id
HAVING COUNT(*) > 1;

-- name: fk_complete
-- rule: Every key in the fact and seed tables, and every distributor's state, exists in its dimension.
--       The fact tables' references are not enforced by the database; the seed and dimension ones are.
SELECT 'fact_shipments.date_key' AS foreign_key, CAST(f.date_key AS VARCHAR) AS missing_value
FROM fact_shipments AS f LEFT JOIN dim_date AS d ON d.date_key = f.date_key WHERE d.date_key IS NULL
UNION ALL
SELECT 'fact_shipments.distributor_id', f.distributor_id
FROM fact_shipments AS f LEFT JOIN dim_distributor AS d ON d.distributor_id = f.distributor_id WHERE d.distributor_id IS NULL
UNION ALL
SELECT 'fact_shipments.sku_id', f.sku_id
FROM fact_shipments AS f LEFT JOIN dim_product AS p ON p.sku_id = f.sku_id WHERE p.sku_id IS NULL
UNION ALL
SELECT 'fact_depletions.date_key', CAST(f.date_key AS VARCHAR)
FROM fact_depletions AS f LEFT JOIN dim_date AS d ON d.date_key = f.date_key WHERE d.date_key IS NULL
UNION ALL
SELECT 'fact_depletions.distributor_id', f.distributor_id
FROM fact_depletions AS f LEFT JOIN dim_distributor AS d ON d.distributor_id = f.distributor_id WHERE d.distributor_id IS NULL
UNION ALL
SELECT 'fact_depletions.sku_id', f.sku_id
FROM fact_depletions AS f LEFT JOIN dim_product AS p ON p.sku_id = f.sku_id WHERE p.sku_id IS NULL
UNION ALL
SELECT 'fact_depletions.channel_id', f.channel_id
FROM fact_depletions AS f LEFT JOIN dim_channel AS c ON c.channel_id = f.channel_id WHERE c.channel_id IS NULL
UNION ALL
SELECT 'seed_opening_inventory.distributor_id', o.distributor_id
FROM seed_opening_inventory AS o LEFT JOIN dim_distributor AS d ON d.distributor_id = o.distributor_id WHERE d.distributor_id IS NULL
UNION ALL
SELECT 'seed_opening_inventory.sku_id', o.sku_id
FROM seed_opening_inventory AS o LEFT JOIN dim_product AS p ON p.sku_id = o.sku_id WHERE p.sku_id IS NULL
UNION ALL
SELECT 'dim_distributor.state_code', x.state_code
FROM dim_distributor AS x LEFT JOIN dim_geography AS g ON g.state_code = x.state_code WHERE g.state_code IS NULL;

-- name: fiscal_calendar
-- rule: Every fiscal year starts on 1 March and has four complete quarters (Mar-May, Jun-Aug, Sep-Nov,
--       Dec-Feb); fiscal year, month, week and day numbers follow from the date; Q4 FY2026 has 61 selling
--       days, the figure glossary.csv uses for selling_days.
WITH q AS (
    SELECT fiscal_year, fiscal_quarter,
           MIN(date_key) AS first_day, MAX(date_key) AS last_day, COUNT(*) AS days,
           COUNT(*) FILTER (WHERE is_selling_day) AS selling_days
    FROM dim_date
    GROUP BY ALL
),
expected AS (
    SELECT *,
           make_date(fiscal_year - 1, 3 * fiscal_quarter, 1) AS expected_first,
           CAST(make_date(fiscal_year - 1, 3 * fiscal_quarter, 1) + INTERVAL 3 MONTH - INTERVAL 1 DAY AS DATE)
               AS expected_last
    FROM q
)
SELECT 'quarter boundary' AS problem, fiscal_year, fiscal_quarter,
       CAST(first_day AS VARCHAR) || ' to ' || CAST(last_day AS VARCHAR) AS detail
FROM expected
WHERE first_day <> expected_first OR last_day <> expected_last OR days <> last_day - first_day + 1
UNION ALL
SELECT 'incomplete fiscal year', fiscal_year, NULL, CAST(COUNT(*) AS VARCHAR) || ' quarters'
FROM q
GROUP BY fiscal_year
HAVING COUNT(*) <> 4
UNION ALL
SELECT 'selling days in Q4 FY2026', fiscal_year, fiscal_quarter, CAST(selling_days AS VARCHAR)
FROM q
WHERE fiscal_year = 2026 AND fiscal_quarter = 4 AND selling_days <> 61
UNION ALL
SELECT 'fiscal year, month, week or day number', fiscal_year, fiscal_quarter, CAST(date_key AS VARCHAR)
FROM dim_date
WHERE fiscal_year <> CASE WHEN month(date_key) >= 3 THEN year(date_key) + 1 ELSE year(date_key) END
   OR fiscal_month <> (month(date_key) + 9) % 12 + 1
   OR day_of_fiscal_year <> date_key - make_date(fiscal_year - 1, 3, 1) + 1
   OR fiscal_week <> (day_of_fiscal_year - 1) // 7 + 1;

-- name: inventory_identity
-- rule: Opening inventory + cumulative shipments - cumulative depletions = ending inventory for every
--       distributor x SKU at every fiscal month end. Recomputed here from monthly totals and compared with
--       days_of_inventory_daily, which uses daily running sums. Phase 3 adds the Power BI side.
WITH month_end AS (
    SELECT fiscal_year, fiscal_month, MAX(date_key) AS date_key
    FROM dim_date
    GROUP BY ALL
),
flows AS (
    SELECT d.fiscal_year, d.fiscal_month, f.distributor_id, f.sku_id, SUM(f.cases * p.ce_factor) AS net_ce
    FROM fact_shipments AS f
    JOIN dim_date AS d ON d.date_key = f.date_key
    JOIN dim_product AS p ON p.sku_id = f.sku_id
    GROUP BY ALL
    UNION ALL
    SELECT d.fiscal_year, d.fiscal_month, f.distributor_id, f.sku_id, -SUM(f.cases * p.ce_factor)
    FROM fact_depletions AS f
    JOIN dim_date AS d ON d.date_key = f.date_key
    JOIN dim_product AS p ON p.sku_id = f.sku_id
    GROUP BY ALL
),
monthly AS (
    SELECT m.date_key, o.distributor_id, o.sku_id, o.opening_ce, COALESCE(SUM(fl.net_ce), 0) AS net_ce
    FROM month_end AS m
    CROSS JOIN seed_opening_inventory AS o
    LEFT JOIN flows AS fl
           ON fl.fiscal_year = m.fiscal_year AND fl.fiscal_month = m.fiscal_month
          AND fl.distributor_id = o.distributor_id AND fl.sku_id = o.sku_id
    GROUP BY ALL
),
expected AS (
    SELECT date_key, distributor_id, sku_id,
           opening_ce + SUM(net_ce) OVER (PARTITION BY distributor_id, sku_id ORDER BY date_key) AS expected_ce
    FROM monthly
)
SELECT e.date_key, e.distributor_id, e.sku_id, e.expected_ce, i.ending_inventory_ce
FROM expected AS e
LEFT JOIN days_of_inventory_daily AS i
       ON i.date_key = e.date_key AND i.distributor_id = e.distributor_id AND i.sku_id = e.sku_id
WHERE i.ending_inventory_ce IS NULL OR ABS(e.expected_ce - i.ending_inventory_ce) > 1e-6;

-- name: no_negative_inventory
-- rule: Ending distributor inventory is never negative (metrics.yaml edge case negative_inventory).
SELECT date_key, distributor_id, sku_id, ending_inventory_ce
FROM days_of_inventory_daily
WHERE ending_inventory_ce < -1e-9;

-- name: seed_covers_facts
-- rule: Every distributor x SKU pair in either fact table has an opening balance.
SELECT DISTINCT 'fact_shipments' AS fact_table, f.distributor_id, f.sku_id
FROM fact_shipments AS f
LEFT JOIN seed_opening_inventory AS o ON o.distributor_id = f.distributor_id AND o.sku_id = f.sku_id
WHERE o.sku_id IS NULL
UNION ALL
SELECT DISTINCT 'fact_depletions', f.distributor_id, f.sku_id
FROM fact_depletions AS f
LEFT JOIN seed_opening_inventory AS o ON o.distributor_id = f.distributor_id AND o.sku_id = f.sku_id
WHERE o.sku_id IS NULL;

-- name: unit_conversion
-- rule: Every SKU has ce_factor > 0, equal to units_per_case * fl_oz_per_unit / 288 (glossary case_equivalent).
SELECT sku_id, units_per_case, fl_oz_per_unit, ce_factor
FROM dim_product
WHERE ce_factor <= 0 OR ABS(ce_factor - units_per_case * fl_oz_per_unit / 288.0) > 1e-12;
