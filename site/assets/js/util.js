// Shared helpers. Every string from the data files goes into the DOM through
// textContent (el() below), never through innerHTML.

export const $ = (selector, root = document) => root.querySelector(selector);
export const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

/** el("p", {class: "x"}, "text", child) - attributes, then children (strings become text nodes). */
export function el(tag, attrs = {}, ...children) {
  const node = document.createElementNS(
    attrs.svg ? "http://www.w3.org/2000/svg" : "http://www.w3.org/1999/xhtml", tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value == null || value === false || key === "svg") continue;
    if (key === "class") node.setAttribute("class", value);
    else if (key === "style" && typeof value === "object") Object.assign(node.style, value);
    else if (key.startsWith("on") && typeof value === "function") node.addEventListener(key.slice(2), value);
    else if (key === "dataset") Object.assign(node.dataset, value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  append(node, children);
  return node;
}

export function append(node, children) {
  for (const child of children.flat(Infinity)) {
    if (child == null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

export function clear(node) {
  while (node.firstChild) node.firstChild.remove();
  return node;
}

/** Empty a node and fill it again; like append(), skips null and false children. */
export function fill(node, ...children) {
  return append(clear(node), children);
}

// ------------------------------------------------------------------ numbers

const MINUS = "−";
const nf = (opts) => new Intl.NumberFormat("en-US", opts);
const intFmt = nf({ maximumFractionDigits: 0 });
const compactFmt = nf({ notation: "compact", maximumFractionDigits: 1 });
const compact3 = nf({ notation: "compact", maximumSignificantDigits: 3 });

const signed = (text, value) => (value < 0 ? MINUS + text.replace("-", "") : (value > 0 ? "+" + text : text));

export const fmt = {
  int: (v) => (v == null ? "n/a" : intFmt.format(Math.round(v)).replace("-", MINUS)),
  compact: (v) => (v == null ? "n/a" : compactFmt.format(v).replace("-", MINUS)),
  /** three significant digits, compact: 19.3M, 162K */
  sig: (v) => (v == null ? "n/a" : compact3.format(v).replace("-", MINUS)),
  signedSig: (v) => (v == null ? "n/a" : signed(compact3.format(Math.abs(v)), v)),
  signedInt: (v) => (v == null ? "n/a" : signed(intFmt.format(Math.abs(Math.round(v))), v)),
  pct: (v, digits = 1) => (v == null ? "n/a" : signed((Math.abs(v) * 100).toFixed(digits) + "%", v)),
  days: (v, digits = 1) => (v == null ? "n/a" : Number(v).toFixed(digits)),
  /** "Apr 19, 2025" from "2025-04-19" (read as a local date, never shifted by time zone) */
  date: (iso, opts = { month: "short", day: "numeric", year: "numeric" }) =>
    parseDate(iso).toLocaleDateString("en-US", opts),
  /** "Apr 19–25, 2025", "Apr 26–May 2, 2025", "Dec 27, 2025–Jan 2, 2026" */
  range: (startIso, endIso) => {
    const a = parseDate(startIso), b = parseDate(endIso);
    const md = (d) => d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
    if (a.getTime() === b.getTime()) return `${md(a)}, ${a.getFullYear()}`;
    if (a.getFullYear() !== b.getFullYear()) return `${md(a)}, ${a.getFullYear()}–${md(b)}, ${b.getFullYear()}`;
    if (a.getMonth() === b.getMonth()) return `${md(a)}–${b.getDate()}, ${b.getFullYear()}`;
    return `${md(a)}–${md(b)}, ${b.getFullYear()}`;
  },
  list: (items) => new Intl.ListFormat("en", { style: "long", type: "conjunction" }).format(items.map(String)),
  fy: (year) => `FY${year}`,
};

export function parseDate(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d);
}

/** "five", "twelve" for small counts in prose; digits above twelve. */
export function spell(n) {
  const words = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"];
  return Number.isInteger(n) && n >= 0 && n < words.length ? words[n] : fmt.int(n);
}

// ------------------------------------------------------------------- colors

export function cssVar(name, root = document.documentElement) {
  return getComputedStyle(root).getPropertyValue(name).trim();
}

/** Mix two hex colors; t = share of the first. Used where a canvas renderer cannot read CSS. */
export function mix(hexA, hexB, t) {
  const a = toRgb(hexA), b = toRgb(hexB);
  const c = a.map((v, i) => Math.round(v * t + b[i] * (1 - t)));
  return `rgb(${c[0]}, ${c[1]}, ${c[2]})`;
}

export function toRgb(color) {
  const m = color.match(/^#([0-9a-f]{6})$/i);
  if (m) return [0, 2, 4].map((i) => parseInt(m[1].slice(i, i + 2), 16));
  const r = color.match(/rgba?\(([^)]+)\)/);
  if (r) return r[1].split(",").slice(0, 3).map((x) => Number(x.trim()));
  return [128, 128, 128];
}

/** WCAG relative luminance, to pick a readable ink for a filled cell. */
export function luminance(color) {
  const [r, g, b] = toRgb(color).map((v) => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function inkOn(fill) {
  const L = luminance(fill);
  const white = (1.05) / (L + 0.05), black = (L + 0.05) / (0.0047 + 0.05); // #0b0b0b
  return white >= black ? "#ffffff" : "#0b0b0b";
}

// -------------------------------------------------------------------- icons

const ICONS = {
  check: "M3.5 8.5l3 3 6-7",
  cross: "M4.5 4.5l7 7M11.5 4.5l-7 7",
  draft: null,
  info: null,
};

/** Status icon: a filled disc in the status color with a white glyph. Always paired with a text label. */
export function statusIcon(kind, title) {
  const svg = el("svg", { svg: true, class: "icon", viewBox: "0 0 16 16", "aria-hidden": "true" });
  if (kind === "pass" || kind === "verified") {
    svg.append(el("circle", { svg: true, cx: 8, cy: 8, r: 8, fill: "var(--good)" }));
    svg.append(el("path", { svg: true, d: ICONS.check, fill: "none", stroke: "#fff", "stroke-width": 2, "stroke-linecap": "round", "stroke-linejoin": "round" }));
  } else if (kind === "fail") {
    svg.append(el("circle", { svg: true, cx: 8, cy: 8, r: 8, fill: "var(--critical)" }));
    svg.append(el("path", { svg: true, d: ICONS.cross, fill: "none", stroke: "#fff", "stroke-width": 2, "stroke-linecap": "round" }));
  } else if (kind === "draft") {
    svg.append(el("circle", { svg: true, cx: 8, cy: 8, r: 6.5, fill: "none", stroke: "var(--warning)", "stroke-width": 2.5, "stroke-dasharray": "3 2.2" }));
  } else if (kind === "pending") {
    svg.append(el("circle", { svg: true, cx: 8, cy: 8, r: 8, fill: "var(--warning)" }));
    svg.append(el("path", { svg: true, d: "M8 4v5", stroke: "#0b0b0b", "stroke-width": 2, "stroke-linecap": "round" }));
    svg.append(el("circle", { svg: true, cx: 8, cy: 12, r: 1.2, fill: "#0b0b0b" }));
  }
  if (title) svg.append(el("title", { svg: true }, title));
  return svg;
}

export function statusBadge(status) {
  const kind = status === "Verified" ? "verified" : status === "Draft" ? "draft" : null;
  return el("span", { class: "badge" }, kind ? statusIcon(kind) : null, status);
}

/** A button that shows and hides a table view; builds the table the first time. */
export function tableToggle(button, container, build, labels) {
  button.addEventListener("click", () => {
    const open = button.getAttribute("aria-expanded") === "true";
    if (!open && !container.firstChild) append(container, [build()]);
    container.hidden = open;
    button.setAttribute("aria-expanded", String(!open));
    button.textContent = open ? labels[0] : labels[1];
  });
}

export function dataTable(columns, rows, opts = {}) {
  const table = el("table", { class: "data" });
  table.append(el("thead", {}, el("tr", {}, columns.map((c) => el("th", { class: c.num ? "num" : null, scope: "col" }, c.label)))));
  const body = el("tbody");
  for (const row of rows) {
    const tr = el("tr", { class: opts.rowClass ? opts.rowClass(row) : null });
    for (const c of columns) tr.append(el("td", { class: c.num ? "num" : null }, c.value(row)));
    body.append(tr);
  }
  table.append(body);
  if (opts.caption) table.prepend(el("caption", { class: "sr-only" }, opts.caption));
  return table;
}

/** Report a section that failed to render without taking the rest of the page down. */
export function sectionError(container, error) {
  console.error(error);
  container.append(el("div", { class: "load-error" }, "This part of the page could not be drawn: ", String(error.message || error)));
}
