-- metrics.sql - Beer Metrics Context Pack, Module B (DuckDB)
--
-- Standard SQL for the three core metrics defined in glossary/metrics.yaml.
-- SYNTHETIC DATA: every number these views return comes from data/generate.py.
--
--   shipments_volume_daily    metric shipments_volume   (glossary term shipments)
--   depletions_volume_daily   metric depletions_volume  (glossary term depletions)
--   days_of_inventory_daily   metric days_of_inventory  (terms distributor_inventory, days_of_inventory)
--   metrics_by_brand_quarter  the six Power BI measures at brand x fiscal quarter, the Phase 3 comparison grain
--   metrics_by_fiscal_week    national weekly series behind the site's first chart
--
-- Volumes are case equivalents (CE): physical cases x dim_product.ce_factor.
-- Physical cases are never added up across SKUs.

CREATE OR REPLACE VIEW shipments_volume_daily AS
SELECT f.date_key, f.distributor_id, f.sku_id,
       f.cases * p.ce_factor AS shipments_ce,
       f.net_sales_usd
FROM fact_shipments AS f
JOIN dim_product AS p ON p.sku_id = f.sku_id;

CREATE OR REPLACE VIEW depletions_volume_daily AS
SELECT f.date_key, f.distributor_id, f.sku_id, f.channel_id,
       f.cases * p.ce_factor AS depletions_ce
FROM fact_depletions AS f
JOIN dim_product AS p ON p.sku_id = f.sku_id;

-- One row per day x distributor x SKU, every day of dim_date, zero-flow days
-- included. Ending inventory = opening balance + cumulative (shipments -
-- depletions). Days of inventory = ending inventory / average daily depletions
-- over the trailing 28 calendar days, including the day itself. Both the
-- average and the ratio are NULL until the window holds 28 days; the ratio is
-- also NULL when the window has no depletions (metrics.yaml edge cases).
CREATE OR REPLACE VIEW days_of_inventory_daily AS
WITH ship AS (
    SELECT date_key, distributor_id, sku_id, SUM(shipments_ce) AS shipments_ce
    FROM shipments_volume_daily
    GROUP BY ALL
),
depl AS (
    SELECT date_key, distributor_id, sku_id, SUM(depletions_ce) AS depletions_ce
    FROM depletions_volume_daily
    GROUP BY ALL
),
daily AS (
    SELECT d.date_key, o.distributor_id, o.sku_id, o.opening_ce,
           COALESCE(s.shipments_ce, 0) AS shipments_ce,
           COALESCE(x.depletions_ce, 0) AS depletions_ce
    FROM dim_date AS d
    CROSS JOIN seed_opening_inventory AS o
    LEFT JOIN ship AS s
           ON s.date_key = d.date_key AND s.distributor_id = o.distributor_id AND s.sku_id = o.sku_id
    LEFT JOIN depl AS x
           ON x.date_key = d.date_key AND x.distributor_id = o.distributor_id AND x.sku_id = o.sku_id
),
inv AS (
    SELECT *,
           opening_ce + SUM(shipments_ce - depletions_ce) OVER w_cum AS ending_inventory_ce,
           SUM(depletions_ce) OVER w_28 AS depletions_28d_ce,
           COUNT(*) OVER w_28 AS days_in_window
    FROM daily
    WINDOW w_cum AS (PARTITION BY distributor_id, sku_id ORDER BY date_key
                     ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW),
           w_28  AS (PARTITION BY distributor_id, sku_id ORDER BY date_key
                     ROWS BETWEEN 27 PRECEDING AND CURRENT ROW)
)
SELECT date_key, distributor_id, sku_id, opening_ce, shipments_ce, depletions_ce,
       ending_inventory_ce,
       CASE WHEN days_in_window = 28 THEN depletions_28d_ce / 28.0 END AS avg_daily_depletions_28d,
       CASE WHEN days_in_window = 28 THEN ending_inventory_ce / NULLIF(depletions_28d_ce / 28.0, 0) END
           AS days_of_inventory
FROM inv;

-- The six Power BI measures (Phase 3) at brand x fiscal quarter, one row for
-- every brand in every quarter. Days of inventory for a quarter is taken on its
-- last day, summing inventory and average daily depletions across distributors
-- and SKUs before dividing (metrics.yaml, aggregation rule).
CREATE OR REPLACE VIEW metrics_by_brand_quarter AS
WITH quarters AS (
    SELECT fiscal_year, fiscal_quarter,
           MAX(date_key) AS quarter_end,
           COUNT(*) FILTER (WHERE is_selling_day) AS selling_days
    FROM dim_date
    GROUP BY ALL
),
brands AS (
    SELECT DISTINCT brand_family, brand FROM dim_product
),
ship AS (
    SELECT d.fiscal_year, d.fiscal_quarter, p.brand,
           SUM(s.shipments_ce) AS shipments_ce, SUM(s.net_sales_usd) AS net_sales_usd
    FROM shipments_volume_daily AS s
    JOIN dim_date AS d ON d.date_key = s.date_key
    JOIN dim_product AS p ON p.sku_id = s.sku_id
    GROUP BY ALL
),
depl AS (
    SELECT d.fiscal_year, d.fiscal_quarter, p.brand, SUM(x.depletions_ce) AS depletions_ce
    FROM depletions_volume_daily AS x
    JOIN dim_date AS d ON d.date_key = x.date_key
    JOIN dim_product AS p ON p.sku_id = x.sku_id
    GROUP BY ALL
),
inv AS (
    SELECT q.fiscal_year, q.fiscal_quarter, p.brand,
           SUM(i.ending_inventory_ce) AS ending_inventory_ce,
           SUM(i.avg_daily_depletions_28d) AS avg_daily_depletions_28d
    FROM quarters AS q
    JOIN days_of_inventory_daily AS i ON i.date_key = q.quarter_end
    JOIN dim_product AS p ON p.sku_id = i.sku_id
    GROUP BY ALL
),
cur AS (
    SELECT q.fiscal_year, q.fiscal_quarter, q.selling_days, b.brand_family, b.brand,
           COALESCE(s.shipments_ce, 0) AS shipments_ce,
           COALESCE(x.depletions_ce, 0) AS depletions_ce,
           COALESCE(s.net_sales_usd, 0) AS net_sales_usd,
           i.ending_inventory_ce, i.avg_daily_depletions_28d
    FROM quarters AS q
    CROSS JOIN brands AS b
    LEFT JOIN ship AS s ON s.fiscal_year = q.fiscal_year AND s.fiscal_quarter = q.fiscal_quarter AND s.brand = b.brand
    LEFT JOIN depl AS x ON x.fiscal_year = q.fiscal_year AND x.fiscal_quarter = q.fiscal_quarter AND x.brand = b.brand
    LEFT JOIN inv  AS i ON i.fiscal_year = q.fiscal_year AND i.fiscal_quarter = q.fiscal_quarter AND i.brand = b.brand
)
SELECT c.fiscal_year, c.fiscal_quarter, c.brand_family, c.brand,
       c.shipments_ce,                                                   -- measure Shipment Volume
       c.depletions_ce,                                                  -- measure Depletion Volume
       c.depletions_ce / NULLIF(p.depletions_ce, 0) - 1
           AS depletion_growth_yoy,                                      -- measure Depletion Growth % YoY
       (c.depletions_ce / c.selling_days) / NULLIF(p.depletions_ce / p.selling_days, 0) - 1
           AS depletion_growth_yoy_sda,                                  -- selling-day adjusted variant
       c.shipments_ce - c.depletions_ce AS ship_depletion_gap_ce,        -- measure Ship-Depletion Gap
       c.ending_inventory_ce,
       c.ending_inventory_ce / NULLIF(c.avg_daily_depletions_28d, 0)
           AS days_of_inventory,                                         -- measure Days of Inventory
       c.net_sales_usd,                                                  -- measure Net Sales
       c.selling_days
FROM cur AS c
LEFT JOIN cur AS p
       ON p.fiscal_year = c.fiscal_year - 1 AND p.fiscal_quarter = c.fiscal_quarter AND p.brand = c.brand;

-- National totals by fiscal week. Inventory and days of inventory are read on
-- the last day of the week. Week 53 is a 1-day stub: leave it out of weekly
-- charts and week-over-week comparisons (metrics.yaml, week_53).
CREATE OR REPLACE VIEW metrics_by_fiscal_week AS
WITH national AS (
    SELECT date_key,
           SUM(shipments_ce) AS shipments_ce,
           SUM(depletions_ce) AS depletions_ce,
           SUM(ending_inventory_ce) AS ending_inventory_ce,
           SUM(avg_daily_depletions_28d) AS avg_daily_depletions_28d
    FROM days_of_inventory_daily
    GROUP BY ALL
),
weeks AS (
    SELECT fiscal_year, fiscal_week,
           MIN(date_key) AS week_start, MAX(date_key) AS week_end,
           COUNT(*) AS calendar_days,
           COUNT(*) FILTER (WHERE is_selling_day) AS selling_days
    FROM dim_date
    GROUP BY ALL
),
flows AS (
    SELECT d.fiscal_year, d.fiscal_week,
           SUM(n.shipments_ce) AS shipments_ce, SUM(n.depletions_ce) AS depletions_ce
    FROM national AS n
    JOIN dim_date AS d ON d.date_key = n.date_key
    GROUP BY ALL
)
SELECT w.fiscal_year, w.fiscal_week, w.week_start, w.week_end, w.calendar_days, w.selling_days,
       f.shipments_ce, f.depletions_ce,
       f.shipments_ce - f.depletions_ce AS ship_depletion_gap_ce,
       e.ending_inventory_ce,
       e.ending_inventory_ce / NULLIF(e.avg_daily_depletions_28d, 0) AS days_of_inventory
FROM weeks AS w
JOIN flows AS f ON f.fiscal_year = w.fiscal_year AND f.fiscal_week = w.fiscal_week
JOIN national AS e ON e.date_key = w.week_end;
