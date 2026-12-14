// Screen 1: shipments vs depletions by fiscal week, with distributor days of
// inventory below on its own axis (two charts, one shared crosshair).
// Every number comes from data/synthetic_weekly_volume.json.

import { $, el, fill, fmt, spell, dataTable, tableToggle, cssVar } from "./util.js";

const DAY = 864e5;
const utc = (iso) => { const [y, m, d] = iso.split("-").map(Number); return new Date(Date.UTC(y, m - 1, d)); };
const MARGIN = { right: 14, bottom: 36, left: 50 };
const TOP = { volume: 30, doi: 14 };

export function renderHero(W, ctx) {
  const latest = W.latest_fiscal_year;
  const prior = W.prior_fiscal_year;
  const totalOf = (fy) => W.totals.find((t) => t.fiscal_year === fy);
  const weeks = W.weeks.map((w) => ({ ...w, mid: new Date(utc(w.start).getTime() + (w.calendar_days * DAY) / 2) }));
  const charted = weeks.filter((w) => w.in_chart);
  const weekOf = (ref) => charted.find((w) => w.fiscal_year === ref.fiscal_year && w.fiscal_week === ref.fiscal_week);
  const hl = (fy, key) => weekOf(W.highlights[fy][key]);
  const seasons = W.seasons.map((s) => ({ ...s, x1: utc(s.start), x2: new Date(utc(s.end).getTime() + DAY) }));
  const fyStarts = W.totals.map((t) => ({ fy: t.fiscal_year, x: utc(t.start) }));
  const domain = [utc(W.totals[0].start), new Date(utc(W.totals.at(-1).end).getTime() + DAY)];
  const quarterStarts = [...W.fiscal_quarters.map((q) => utc(q.start)), domain[1]];
  const label = { shipments: "Shipments (sell-in)", depletions: "Depletions (sell-through)", doi: "Days of inventory" };

  renderTiles();
  renderLegend();
  const weekNumbers = charted.map((w) => w.fiscal_week);
  const stubs = weeks.filter((w) => !w.in_chart);
  const stubDays = Math.max(0, ...stubs.map((w) => w.calendar_days));
  $("#hero-chart-subtitle").textContent =
    `National total, ${W.unit_label} per fiscal week, weeks ${Math.min(...weekNumbers)}–${Math.max(...weekNumbers)} of each fiscal year.` +
    (stubs.length ? ` Week ${[...new Set(stubs.map((w) => w.fiscal_week))].join(", ")} (${spell(stubDays)} day${stubDays === 1 ? "" : "s"}) counts only in yearly totals.` : "");
  $("#doi-subtitle").textContent =
    `Ending distributor inventory divided by average daily depletions over the ${W.days_of_inventory_window}, at each week's end. ` +
    (W.days_of_inventory_window_rule.split(/(?<=\.)\s+/).find((s) => /^Ahead of/i.test(s)) || "");

  // ------------------------------------------------------------- charts

  const volumeWrap = $("#volume-plot");
  const doiWrap = $("#doi-plot");
  const tip = $("#hero-tip");
  const charts = []; // {wrap, svg, x, y, top, crosshair, dots}
  let lastWidth = 0;
  let active = charted.indexOf(hl(latest, "peak_build"));
  let shown = false;

  function xTicks(width) {
    return width < 560 ? quarterStarts.filter((d) => d.getUTCMonth() % 6 === 2) : quarterStarts;
  }
  const tickFormat = (d) => {
    const month = d.toLocaleDateString("en-US", { month: "short", timeZone: "UTC" });
    return d.getUTCMonth() === 2 ? `${month}\n${d.getUTCFullYear()}` : month;
  };
  const halo = { stroke: "var(--surface-1)", strokeWidth: 4, paintOrder: "stroke" };

  function commonMarks(width, yTicks, yFormat, withLabels) {
    return [
      Plot.rect(seasons, { x1: "x1", x2: "x2", fill: "var(--band)" }),
      Plot.gridY(yTicks, { stroke: "var(--grid)", strokeOpacity: 1 }),
      Plot.ruleX(fyStarts.slice(1), { x: "x", stroke: "var(--text-secondary)", strokeWidth: 1.5, strokeDasharray: "4 4" }),
      Plot.axisY(yTicks, { tickSize: 0, tickPadding: 8, tickFormat: yFormat, label: null, fill: "var(--text-secondary)" }),
      Plot.axisX(xTicks(width), { tickSize: 4, tickPadding: 4, stroke: "var(--axis)", tickFormat, label: null, fill: "var(--text-secondary)" }),
      withLabels ? Plot.text(fyStarts, { x: "x", text: (d) => fmt.fy(d.fy), frameAnchor: "top", dy: -16, dx: 6, textAnchor: "start", fill: "var(--text-primary)", fontWeight: 650 }) : null,
      withLabels && width >= 560 ? Plot.text(seasons, {
        x: (d) => new Date((d.x1.getTime() + d.x2.getTime()) / 2), text: () => "Summer", frameAnchor: "top", dy: -16, fill: "var(--text-secondary)",
      }) : null,
    ];
  }

  function plotOptions(width, height, top, yDomain, marks) {
    return {
      width, height,
      marginTop: top, marginRight: MARGIN.right, marginBottom: MARGIN.bottom, marginLeft: MARGIN.left,
      style: { fontFamily: "inherit", fontSize: "12px", color: "var(--text-secondary)", background: "transparent", overflow: "visible" },
      x: { type: "utc", domain },
      y: { domain: yDomain },
      marks,
    };
  }

  function volumeChart(width) {
    const narrow = width < 560;
    const yScale = d3.scaleLinear().domain([0, d3.max(charted, (d) => Math.max(d.shipments_ce, d.depletions_ce))]).nice(4);
    const yTicks = yScale.ticks(4);
    const height = narrow ? 260 : 320;
    const build = hl(latest, "peak_build");
    const labelWeek = calmDrawdownWeek(prior);
    const marks = [
      ...commonMarks(width, yTicks, (d) => fmt.compact(d), true),
      Plot.differenceY(charted, {
        x: "mid", y1: "depletions_ce", y2: "shipments_ce",
        positiveFill: "var(--series-1)", negativeFill: "var(--series-2)",
        fillOpacity: Number(cssVar("--area-opacity")) || 0.16, stroke: "none",
      }),
      Plot.lineY(charted, { x: "mid", y: "depletions_ce", stroke: "var(--series-2)", strokeWidth: 2, strokeLinejoin: "round" }),
      Plot.lineY(charted, { x: "mid", y: "shipments_ce", stroke: "var(--series-1)", strokeWidth: 2, strokeLinejoin: "round" }),
      Plot.ruleY([0], { stroke: "var(--axis)" }),
      // Direct labels where the two lines sit well apart (prior year's summer drawdown).
      Plot.text([labelWeek], { x: "mid", y: "depletions_ce", text: () => "Depletions", dy: -12, fill: "var(--text-primary)", fontWeight: 600, ...halo }),
      Plot.text([labelWeek], { x: "mid", y: "shipments_ce", text: () => "Shipments", dy: 14, fill: "var(--text-primary)", fontWeight: 600, ...halo }),
      // The latest year's biggest build: a bracket between the lines and its size.
      Plot.link([build], {
        x1: "mid", x2: "mid", y1: "depletions_ce", y2: "shipments_ce",
        stroke: "var(--text-primary)", strokeWidth: 1.5, markerStart: "tick", markerEnd: "tick",
      }),
      Plot.text([build], {
        x: "mid", y: "shipments_ce", dx: -6, dy: -30, textAnchor: "end", lineHeight: 1.25,
        text: (d) => `${fmt.signedSig(d.gap_ce)} CE build\nweek of ${fmt.date(d.start, { month: "short", day: "numeric" })}`,
        fill: "var(--text-primary)", fontWeight: 600, ...halo,
      }),
    ];
    return { plot: Plot.plot(plotOptions(width, height, TOP.volume, [0, yTicks.at(-1)], marks)), height, top: TOP.volume };
  }

  function doiChart(width) {
    const yScale = d3.scaleLinear().domain([0, d3.max(charted, (d) => d.days_of_inventory ?? 0)]).nice(3);
    const yTicks = yScale.ticks(3);
    const height = width < 560 ? 190 : 210;
    const peak = hl(latest, "peak_days_of_inventory");
    const low = hl(latest, "low_days_of_inventory");
    const marks = [
      ...commonMarks(width, yTicks, (d) => fmt.int(d), false),
      Plot.lineY(charted, { x: "mid", y: "days_of_inventory", stroke: "var(--series-3)", strokeWidth: 2, strokeLinejoin: "round" }),
      Plot.ruleY([0], { stroke: "var(--axis)" }),
      Plot.dot([peak, low], { x: "mid", y: "days_of_inventory", r: 4.5, fill: "var(--series-3)", stroke: "var(--surface-1)", strokeWidth: 2 }),
      Plot.text([peak], { x: "mid", y: "days_of_inventory", dy: -14, text: (d) => `${fmt.days(d.days_of_inventory)} days`, fill: "var(--text-primary)", fontWeight: 600, ...halo }),
      Plot.text([low], { x: "mid", y: "days_of_inventory", dy: 16, text: (d) => `${fmt.days(d.days_of_inventory)} days`, fill: "var(--text-primary)", fontWeight: 600, ...halo }),
    ];
    return { plot: Plot.plot(plotOptions(width, height, TOP.doi, [0, yTicks.at(-1)], marks)), height, top: TOP.doi };
  }

  // The summer week of a fiscal year where depletions lead shipments most steadily
  // (three-week average), so the two series labels sit clear of the lines.
  function calmDrawdownWeek(fy) {
    const season = seasons.find((s) => s.fiscal_year === fy);
    const list = charted.filter((w) => w.fiscal_year === fy);
    let best = list[0], bestScore = Infinity;
    list.forEach((w, i) => {
      if (i === 0 || i === list.length - 1 || w.mid < season.x1 || w.mid > season.x2) return;
      const avg = (list[i - 1].gap_ce + w.gap_ce + list[i + 1].gap_ce) / 3;
      const spread = Math.abs(list[i - 1].gap_ce - list[i + 1].gap_ce);
      const score = avg + spread / 2;
      if (score < bestScore) { best = w; bestScore = score; }
    });
    return best;
  }

  function draw() {
    const width = Math.max(300, Math.round(volumeWrap.clientWidth));
    lastWidth = width;
    charts.length = 0;
    for (const [wrap, make, series] of [
      [volumeWrap, volumeChart, [["shipments_ce", "--series-1"], ["depletions_ce", "--series-2"]]],
      [doiWrap, doiChart, [["days_of_inventory", "--series-3"]]],
    ]) {
      const { plot, height, top } = make(width);
      fill(wrap, plot);
      const crosshair = el("div", { class: "crosshair", style: { top: `${top}px`, height: `${height - top - MARGIN.bottom}px` } });
      wrap.append(crosshair);
      const layer = el("g", { svg: true, class: "hover-dots" });
      const dots = series.map(([key, color]) => {
        const c = el("circle", { svg: true, r: 4.5, fill: `var(${color})`, stroke: "var(--surface-1)", "stroke-width": 2, visibility: "hidden" });
        layer.append(c);
        return { key, c };
      });
      plot.append(layer);
      charts.push({ wrap, svg: plot, x: plot.scale("x"), y: plot.scale("y"), top, crosshair, dots });
    }
    if (shown) show(active);
  }

  function show(index, anchorWrap) {
    active = Math.max(0, Math.min(charted.length - 1, index));
    shown = true;
    const w = charted[active];
    let px = 0;
    for (const chart of charts) {
      px = chart.x.apply(w.mid);
      chart.crosshair.style.left = `${px}px`;
      chart.crosshair.style.display = "block";
      for (const { key, c } of chart.dots) {
        if (w[key] == null) { c.setAttribute("visibility", "hidden"); continue; }
        c.setAttribute("cx", px);
        c.setAttribute("cy", chart.y.apply(w[key]));
        c.setAttribute("visibility", "visible");
      }
    }
    fillTip(w);
    const host = anchorWrap || volumeWrap;
    const hostChart = charts.find((c) => c.wrap === host) || charts[0];
    const figure = $("#hero-chart");
    tip.style.display = "block";
    const left = host.offsetLeft + px;
    const room = figure.clientWidth - left - 16;
    tip.style.left = `${room > tip.offsetWidth + 16 ? left + 14 : Math.max(8, left - tip.offsetWidth - 14)}px`;
    tip.style.top = `${host.offsetTop + hostChart.top}px`;
  }

  function hide() {
    shown = false;
    tip.style.display = "none";
    for (const chart of charts) {
      chart.crosshair.style.display = "none";
      for (const { c } of chart.dots) c.setAttribute("visibility", "hidden");
    }
  }

  function fillTip(w) {
    const row = (color, value, text) => el("div", { class: "tip-row" },
      color ? el("span", { class: "key-line", style: { color: `var(${color})` } }) : el("span"),
      el("span", {}, el("span", { class: "tip-value" }, value), el("span", { class: "tip-label" }, text)));
    const season = seasons.find((s) => w.mid >= s.x1 && w.mid < s.x2);
    const gapText = w.gap_ce >= 0 ? "CE build (shipments above depletions)" : "CE drawdown (depletions above shipments)";
    fill(tip, 
      el("div", { class: "tip-title" }, `${fmt.fy(w.fiscal_year)}, week ${w.fiscal_week}`),
      el("div", { class: "tip-sub" }, fmt.range(w.start, w.end), season ? ` · ${season.from} to ${season.to}` : ""),
      row("--series-1", fmt.int(w.shipments_ce), "CE shipped"),
      row("--series-2", fmt.int(w.depletions_ce), "CE depleted"),
      row(null, fmt.signedInt(w.gap_ce), gapText),
      row("--series-3", w.days_of_inventory == null ? "n/a" : fmt.days(w.days_of_inventory), w.days_of_inventory == null ? "days of inventory (window not yet full)" : "days of inventory"),
    );
  }

  const nearest = (date) => {
    const t = date.getTime();
    let lo = 0, hi = charted.length - 1;
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (charted[mid].mid.getTime() < t) lo = mid; else hi = mid;
    }
    return Math.abs(charted[lo].mid - t) <= Math.abs(charted[hi].mid - t) ? lo : hi;
  };

  for (const wrap of [volumeWrap, doiWrap]) {
    wrap.addEventListener("pointermove", (event) => {
      const chart = charts.find((c) => c.wrap === wrap);
      if (!chart) return;
      const box = chart.svg.getBoundingClientRect();
      const px = event.clientX - box.left;
      const [x0, x1] = chart.x.range;
      if (px < x0 - 10 || px > x1 + 10) { hide(); return; }
      show(nearest(chart.x.invert(Math.max(x0, Math.min(x1, px)))), wrap);
    });
    wrap.addEventListener("pointerleave", hide);
    wrap.addEventListener("focus", () => show(active, wrap));
    wrap.addEventListener("blur", hide);
    wrap.addEventListener("keydown", (event) => {
      const step = { ArrowLeft: -1, ArrowRight: 1, PageUp: -4, PageDown: 4 }[event.key];
      if (step) { show(active + step, wrap); event.preventDefault(); }
      else if (event.key === "Home") { show(0, wrap); event.preventDefault(); }
      else if (event.key === "End") { show(charted.length - 1, wrap); event.preventDefault(); }
      else if (event.key === "Escape") hide();
    });
  }

  const observer = new ResizeObserver(() => {
    const width = Math.round(volumeWrap.clientWidth);
    if (Math.abs(width - lastWidth) < 2) return;
    lastWidth = width;
    requestAnimationFrame(draw);
  });
  if (window.Plot && window.d3) {
    observer.observe(volumeWrap);
    document.addEventListener("themechange", () => requestAnimationFrame(draw));
  }

  // --------------------------------------------------------- table view

  const toggle = $("#hero-chart figcaption .table-toggle");
  tableToggle(toggle, $("#hero-table"), () => {
    const table = dataTable([
      { label: "Fiscal year", value: (w) => fmt.fy(w.fiscal_year) },
      { label: "Week", num: true, value: (w) => (w.in_chart ? String(w.fiscal_week) : `${w.fiscal_week} (stub)`) },
      { label: "Dates", value: (w) => fmt.range(w.start, w.end) },
      { label: "Selling days", num: true, value: (w) => String(w.selling_days) },
      { label: "Shipments (CE)", num: true, value: (w) => fmt.int(w.shipments_ce) },
      { label: "Depletions (CE)", num: true, value: (w) => fmt.int(w.depletions_ce) },
      { label: "Shipments − depletions (CE)", num: true, value: (w) => fmt.signedInt(w.gap_ce) },
      { label: "Ending inventory (CE)", num: true, value: (w) => fmt.int(w.ending_inventory_ce) },
      { label: "Days of inventory", num: true, value: (w) => (w.days_of_inventory == null ? "n/a" : fmt.days(w.days_of_inventory)) },
    ], weeks, { rowClass: (w) => (w.in_chart ? null : "stub"), caption: "Weekly shipments, depletions and days of inventory (synthetic data)" });
    return [el("p", { class: "muted small", style: { margin: "10px 12px" } }, W.week_53_rule), table];
  }, ["Show the weekly numbers", "Hide the weekly numbers"]);

  // ------------------------------------------------------- tiles, legend

  function renderTiles() {
    const box = $("#hero-tiles");
    const cur = totalOf(latest), prev = totalOf(prior);
    const tile = (color, labelText, value, unit, delta) => el("div", { class: "card tile" },
      el("div", { class: "tile-label" }, el("span", { class: "key-line", style: { color: `var(${color})` } }), labelText),
      el("div", { class: "tile-value" }, value, el("small", {}, unit)),
      el("div", { class: "tile-delta" }, delta));
    box.append(
      tile("--series-1", `Shipments, ${fmt.fy(latest)}`, fmt.sig(cur.shipments_ce), "CE",
        `${fmt.pct(W.growth.shipments_ce)} vs ${fmt.fy(prior)} (${fmt.sig(prev.shipments_ce)})`),
      tile("--series-2", `Depletions, ${fmt.fy(latest)}`, fmt.sig(cur.depletions_ce), "CE",
        `${fmt.pct(W.growth.depletions_ce)} vs ${fmt.fy(prior)} (${fmt.sig(prev.depletions_ce)})`),
      tile("--series-3", `Days of inventory, end of ${fmt.fy(latest)}`, fmt.days(cur.ending_days_of_inventory), "days",
        `${fmt.days(prev.ending_days_of_inventory)} days at the end of ${fmt.fy(prior)}`),
    );
    box.after(el("p", { class: "muted small" },
      `${fmt.fy(latest)} runs from ${fmt.date(cur.start)} to ${fmt.date(cur.end)}. `,
      `Volumes are in case equivalents (CE): ${W.unit_label.replace(/^case equivalents\s*/, "").replace(/^\(|\)$/g, "")}. `,
      "All figures are synthetic."));
  }

  function renderLegend() {
    const item = (swatch, text) => el("span", { class: "legend-item" }, swatch, text);
    $("#hero-legend").append(
      item(el("span", { class: "swatch-line", style: { borderColor: "var(--series-1)" } }), label.shipments),
      item(el("span", { class: "swatch-line", style: { borderColor: "var(--series-2)" } }), label.depletions),
      item(el("span", { class: "swatch-area build" }), "Build: shipments above depletions"),
      item(el("span", { class: "swatch-area drawdown" }), "Drawdown: depletions above shipments"),
      item(el("span", { class: "swatch-band" }), `${W.seasons[0].from} to ${W.seasons[0].to}`),
    );
  }

  // ------------------------------------------------------------ takeaway

  const cur = totalOf(latest);
  const build = hl(latest, "peak_build");
  const season = seasons.find((s) => s.fiscal_year === latest);
  const weeksBefore = Math.round((season.x1 - utc(build.start)) / (7 * DAY));
  const doiPeak = hl(latest, "peak_days_of_inventory");
  const doiLow = hl(latest, "low_days_of_inventory");
  const yearGap = cur.depletions_ce - cur.shipments_ce;
  const short = (iso) => fmt.date(iso, { month: "short", day: "numeric" });
  $("#hero-takeaway").append(
    el("p", {},
      el("strong", {}, "Both answers are right. "),
      `In ${fmt.fy(latest)} distributors bought ${fmt.sig(cur.shipments_ce)} CE from the supplier (shipments) and sold `,
      `${fmt.sig(cur.depletions_ce)} CE on to retailers (depletions). Over the year the two differ by ${fmt.sig(Math.abs(yearGap))} CE, `,
      `${fmt.pct(Math.abs(yearGap) / cur.depletions_ce).replace("+", "")}; week by week they differ far more. `,
      `In the week of ${fmt.date(build.start)}, ${weeksBefore > 0 ? `about ${spell(weeksBefore)} weeks before ${season.from}, ` : ""}`,
      `shipments ran ${fmt.sig(build.gap_ce)} CE (${fmt.pct(build.gap_ce / build.depletions_ce, 0).replace("+", "")}) above depletions as distributors stocked up, `,
      `and over the summer depletions ran ahead while that stock was sold through. `,
      `Days of inventory peaked at ${fmt.days(doiPeak.days_of_inventory)} days in the week of ${short(doiPeak.start)} `,
      `and fell to ${fmt.days(doiLow.days_of_inventory)} by the week of ${short(doiLow.start)}.`),
    el("p", {},
      "So a question about what “we sold” has to say which number it means. The glossary below defines each one once, with its source, and the AI eval further down tests what that does for an assistant's answers."),
  );

  if (window.Plot && window.d3) draw();
  ctx.heroReady = true;
}
