// Screen 2: searchable glossary cards from data/glossary.json
// (glossary/glossary.csv, glossary/metrics.yaml and glossary/open_questions.md).

import { $, el, clear, spell, statusIcon, statusBadge } from "./util.js";

const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const prettyKey = (k) => cap(k.replace(/_/g, " "));
const reduceMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

export function renderGlossary(G, ctx) {
  const terms = G.terms;
  const byId = new Map(terms.map((t) => [t.id, t]));
  const questions = new Map(G.open_questions.map((q) => [q.id, q]));
  const metricTerms = terms.filter((t) => t.metric);
  const state = { query: "", category: "All", status: "All" };
  const cards = new Map(); // id -> {article, head, body, built}

  // ------------------------------------------------------------- intro

  $("#glossary-intro").append(
    `${cap(spell(terms.length))} terms in ${spell(G.categories.length)} categories, each with one definition, a formula, a grain, `,
    "an owner and a source in the company's public filings. The fields follow the structure of an Atlan business glossary. ",
    `${cap(spell(metricTerms.length))} of the terms are computable metrics, with SQL, DAX, valid dimensions and edge cases in `,
    el("code", {}, "glossary/metrics.yaml"), ".");

  const legend = $("#status-legend");
  for (const [status, meaning] of Object.entries(G.statuses)) {
    const count = terms.filter((t) => t.status === status).length;
    legend.append(el("div", {}, statusBadge(status),
      el("span", {}, cap(meaning), el("span", { class: "nowrap" }, ` (${count} term${count === 1 ? "" : "s"})`))));
  }

  // ----------------------------------------------------------- filters

  function segmented(container, options, key) {
    for (const option of options) {
      const button = el("button", { type: "button", "aria-pressed": String(option.value === state[key]) },
        option.icon || null, option.label);
      button.addEventListener("click", () => {
        state[key] = option.value;
        for (const b of container.children) b.setAttribute("aria-pressed", String(b === button));
        apply();
      });
      container.append(button);
    }
  }
  segmented($("#glossary-categories"), [{ value: "All", label: "All" }, ...G.categories.map((c) => ({ value: c, label: c }))], "category");
  segmented($("#glossary-status"), [{ value: "All", label: "Any status" },
    ...Object.keys(G.statuses).map((s) => ({ value: s, label: s, icon: statusIcon(s === "Verified" ? "verified" : "draft") }))], "status");

  const search = $("#glossary-search");
  search.addEventListener("input", () => { state.query = search.value; apply(); });

  // ------------------------------------------------------------- cards

  const grid = $("#term-grid");
  const empty = el("p", { class: "empty", hidden: true }, "No term matches. Try a synonym, such as sell-in or STW.");
  for (const t of terms) {
    const bodyId = `term-body-${t.id}`;
    const more = el("span", { class: "term-more" }, "Definition, formula and source");
    const head = el("button", { class: "term-head", type: "button", "aria-expanded": "false", "aria-controls": bodyId },
      el("span", { class: "term-top" }, el("span", { class: "term-name" }, t.name), statusBadge(t.status)),
      el("span", { class: "term-cat" }, t.metric ? `${t.category} · metric` : t.category),
      el("span", { class: "term-def" }, t.definition),
      more);
    const body = el("div", { class: "term-body", id: bodyId });
    const article = el("article", { class: "card term-card", id: `term-${t.id}` }, head, body);
    head.addEventListener("click", () => toggle(t.id));
    cards.set(t.id, { article, head, body, more, built: false, haystack: haystack(t) });
    grid.append(article);
  }
  grid.after(empty);
  apply();

  function haystack(t) {
    const m = t.metric || {};
    return [t.id, t.name, t.category, t.status, t.definition, t.formula, t.grain, t.unit, t.owner, t.source, t.notes,
      ...t.synonyms, ...t.not_to_confuse_with.map((n) => byId.get(n.term_id)?.name || n.label),
      m.metric_id, m.label, m.description, m.sql, m.formula].filter(Boolean).join(" \n").toLowerCase();
  }

  function apply() {
    const tokens = state.query.toLowerCase().split(/\s+/).filter(Boolean);
    let shown = 0;
    for (const t of terms) {
      const card = cards.get(t.id);
      const ok = (state.category === "All" || t.category === state.category)
        && (state.status === "All" || t.status === state.status)
        && tokens.every((token) => card.haystack.includes(token));
      card.article.hidden = !ok;
      if (ok) shown += 1;
    }
    empty.hidden = shown > 0;
    $("#glossary-count").textContent = shown === terms.length ? `${terms.length} terms` : `${shown} of ${terms.length} terms`;
  }

  function toggle(id, force) {
    const card = cards.get(id);
    const open = force ?? !card.article.classList.contains("open");
    if (open && !card.built) { card.body.append(...body(byId.get(id))); card.built = true; }
    card.article.classList.toggle("open", open);
    card.head.setAttribute("aria-expanded", String(open));
    card.more.textContent = open ? "Hide details" : "Definition, formula and source";
  }

  function openTerm(id, scroll = true) {
    const card = cards.get(id);
    if (!card) return;
    if (card.article.hidden) {
      state.query = ""; search.value = "";
      state.category = "All"; state.status = "All";
      for (const group of [$("#glossary-categories"), $("#glossary-status")]) {
        [...group.children].forEach((b, i) => b.setAttribute("aria-pressed", String(i === 0)));
      }
      apply();
    }
    toggle(id, true);
    if (scroll) card.article.scrollIntoView({ behavior: reduceMotion() ? "auto" : "smooth", block: "start" });
    card.head.focus({ preventScroll: true });
  }
  ctx.openTerm = openTerm;
  ctx.termName = (id) => byId.get(id)?.name;

  // -------------------------------------------------------------- body

  function fact(title, ...content) {
    const items = content.flat().filter((x) => x != null && x !== "" && x !== false);
    if (!items.length) return null;
    return el("div", { class: "fact" }, el("h4", {}, title), ...items.map((x) => (typeof x === "string" ? el("p", {}, x) : x)));
  }

  const links = (sources) => sources.length
    ? el("p", { class: "small" }, sources.flatMap((s, i) => [i ? " · " : null,
      el("a", { href: s.url, target: "_blank", rel: "noopener" }, s.label)]))
    : null;

  function body(t) {
    const confuse = t.not_to_confuse_with.length
      ? el("ul", {}, t.not_to_confuse_with.map((n) => el("li", {},
        n.term_id && byId.has(n.term_id)
          ? el("button", { class: "linklike", type: "button", onclick: () => openTerm(n.term_id) }, byId.get(n.term_id).name)
          : n.label,
        n.note ? ` (${n.note})` : "")))
      : null;
    const openQs = t.open_questions.length
      ? el("ul", {}, t.open_questions.map((id) => {
        const q = questions.get(id);
        return el("li", {}, el("b", {}, id), " ", q ? q.question : "", q?.ask ? el("span", { class: "muted" }, ` Ask: ${q.ask}.`) : null);
      }))
      : null;
    const parts = [
      el("p", { class: "definition" }, t.definition),
      el("div", { class: "facts" },
        fact("Formula", t.formula ? el("pre", { class: "code" }, t.formula) : null),
        fact("Grain", t.grain),
        fact("Unit", t.unit),
        fact("Synonyms", t.synonyms.length ? el("p", {}, t.synonyms.map((s) => el("span", { class: "chip" }, s))) : null),
        fact("Not to confuse with", confuse),
        fact("Owner", t.owner),
        fact("Source", t.source, links(t.sources)),
        fact("Source excerpt", t.source_excerpt ? el("blockquote", { class: "excerpt" }, t.source_excerpt) : null),
        fact("Notes", t.notes),
        fact("Open questions", openQs),
      ),
    ];
    if (t.metric) parts.push(metricBox(t.metric));
    parts.push(el("p", { style: { marginTop: "16px" } },
      el("button", { class: "btn", type: "button", onclick: () => ctx.showNode?.(`term:${t.id}`) }, "Show this term in the ontology graph")));
    return parts;
  }

  function metricBox(m) {
    const time = m.time ? el("ul", {}, Object.entries(m.time).map(([k, v]) => el("li", {}, `${prettyKey(k)}: ${v}`))) : null;
    const components = m.components && Object.keys(m.components).length
      ? el("ul", {}, Object.entries(m.components).map(([k, v]) => el("li", {}, el("code", {}, k), `: ${v}`)))
      : null;
    const notValid = m.not_valid_dimensions?.length
      ? el("ul", {}, m.not_valid_dimensions.map((d) => el("li", {}, el("code", {}, d.dimension), `: ${d.why}`)))
      : null;
    const box = el("div", { class: "metric-box" },
      el("h4", { class: "metric-title" }, `Metric: ${m.label}`, statusBadge(m.status), el("code", { class: "muted small" }, m.metric_id)),
      el("p", {}, m.description),
      el("div", { class: "facts" },
        fact("Formula", m.formula ? el("pre", { class: "code" }, m.formula) : null),
        fact("Components", components),
        fact("Unit", m.unit),
        fact("Grain", m.grain),
        fact("Additivity", m.additivity),
        fact("Time", time),
        fact("Can be split by", m.valid_dimensions?.length ? el("p", {}, m.valid_dimensions.map((d) => el("span", { class: "chip" }, d))) : null),
        fact("Cannot be split by", notValid),
        fact("Standard SQL", m.standard_sql),
      ));
    if (m.sql) box.append(fact("SQL expression", el("pre", { class: "code" }, m.sql)));
    if (m.dax) box.append(el("details", { class: "inline" }, el("summary", {}, "DAX measure in the Power BI model"), el("pre", { class: "code" }, m.dax)));
    if (m.reference_sql) box.append(el("details", { class: "inline" }, el("summary", {}, "Reference SQL"), el("pre", { class: "code" }, m.reference_sql)));
    if (m.edge_cases?.length) {
      box.append(el("div", { class: "fact", style: { marginTop: "14px" } }, el("h4", {}, "Edge cases"),
        el("div", { class: "edge-cases" }, m.edge_cases.map((e) => el("div", { class: "edge-case" },
          el("b", {}, e.question), " ", e.rule, e.status ? el("span", { class: "muted" }, ` (${e.status})`) : null)))));
    }
    if (m.derived?.length) {
      box.append(el("div", { class: "fact", style: { marginTop: "14px" } }, el("h4", {}, "Derived"),
        el("ul", {}, m.derived.map((d) => el("li", {}, el("code", {}, d.id), " = ", el("code", {}, d.expression), d.meaning ? `: ${d.meaning}` : "")))));
    }
    return box;
  }
}
