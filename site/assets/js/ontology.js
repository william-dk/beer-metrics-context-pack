// Screen 3: the ontology as a clickable graph (Cytoscape.js + fcose), drawn
// from data/ontology_graph.json, which site/build_site.py builds from
// ontology/ontology.ttl and ontology/competency_queries.sparql.
// The details panel, the relation table and the competency questions work
// as text even if Cytoscape fails to load.

import { $, $$, el, fill, fmt, spell, cssVar, mix, statusBadge, dataTable, tableToggle } from "./util.js";

const FONT = 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif';
const SEED = 20260228;
const reduceMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const coarse = () => window.matchMedia("(pointer: coarse)").matches;
const local = (curie) => curie.split(":").pop();
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const prettyKey = (k) => cap(k.replace(/([a-z])([A-Z])/g, "$1 $2").replace(/_/g, " ").toLowerCase());
const ATTRIBUTE_LABELS = { powerBIMeasure: "Power BI measure", tableName: "Table" };

// Small seeded generator so that fcose places the nodes the same way on every load.
function seeded(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function renderOntology(O, ctx) {
  const nodes = new Map(O.nodes.map((n) => [n.id, n]));
  const relations = new Map(O.relations.map((r) => [r.id, r]));
  const kinds = new Map(O.kinds.map((k) => [k.id, k]));
  const kindByClass = new Map(O.kinds.map((k) => [k.class, k]));
  const relLabel = (id) => relations.get(id)?.label || local(id);
  const nameOf = (id) => nodes.get(id)?.label || kindByClass.get(id)?.label || local(id);
  const panel = $("#graph-panel");
  // Filled in once Cytoscape is up; without it the text views still work.
  const graph = { selectNode: () => {}, selectEdge: () => {}, highlight: () => {}, reset: () => {} };

  $("#ontology-intro").append(
    `${O.nodes.length} nodes and ${O.edges.length} relations from `, el("code", {}, "ontology/ontology.ttl"),
    ` (${fmt.int(O.triples)} triples in RDFS, OWL and SKOS): the three-tier chain, the metrics with the flow each one measures `,
    "and the dimensions it can or cannot be split by, and the glossary terms with the terms people confuse them with. ",
    `Not drawn: ${O.left_out.charAt(0).toLowerCase()}${O.left_out.slice(1)} `,
    "Click a node or a line to read it; the table below lists the same relations as text.");

  buildLegend();
  buildTable();
  buildQueries();
  showHint();

  if (window.cytoscape) startGraph();

  // ============================================================== graph

  function startGraph() {
    if (window.cytoscapeFcose) cytoscape.use(window.cytoscapeFcose);

    const measurer = document.createElement("canvas").getContext("2d");
    function size(n) {
      const fontSize = n.kind === "candidate" ? 10 : 11;
      const weight = n.kind === "metric" || n.kind === "class" ? 600 : 400;
      measurer.font = `${weight} ${fontSize}px ${FONT}`;
      const maxWidth = 112;
      const lines = [];
      let line = "";
      for (const word of n.label.split(/\s+/)) {
        const test = line ? `${line} ${word}` : word;
        if (line && measurer.measureText(test).width > maxWidth) { lines.push(line); line = word; } else line = test;
      }
      if (line) lines.push(line);
      const textWidth = Math.max(...lines.map((l) => measurer.measureText(l).width));
      let w = Math.ceil(textWidth) + 22;
      let h = Math.ceil(lines.length * fontSize * 1.3) + 14;
      if (n.kind === "flow") { w += 34; h = Math.max(h + 12, 40); }
      if (n.kind === "dimension") w += 10;
      return { w, h, fontSize, weight, maxWidth: maxWidth + 4 };
    }

    const elements = [
      // Start on a grid: nodes stacked at (0, 0) give lines into the flow
      // diamonds no endpoints until the layout has run.
      ...O.nodes.map((n, i) => ({ data: { id: n.id, label: n.label, ...size(n) }, classes: n.kind, position: { x: (i % 8) * 160, y: Math.floor(i / 8) * 80 } })),
      ...O.edges.map((e) => ({
        data: { id: e.id, source: e.source, target: e.target, relation: e.relation, label: relLabel(e.relation) },
        classes: [`rel-${local(e.relation)}`, e.directed ? "directed" : "undirected"].join(" "),
      })),
    ];

    function style() {
      const c = (name) => cssVar(name);
      const ink = c("--text-primary"), muted = c("--text-secondary"), surface = c("--surface-1"), surface2 = c("--surface-2");
      const axis = c("--axis"), s1 = c("--series-1"), s2 = c("--series-2"), s3 = c("--series-3"), critical = c("--critical");
      const tint = (color, share) => mix(color, surface, share);
      return [
        { selector: "node", style: {
          label: "data(label)", "font-family": FONT, "font-size": "data(fontSize)", "font-weight": "data(weight)", color: ink,
          "text-valign": "center", "text-halign": "center", "text-wrap": "wrap", "text-max-width": "data(maxWidth)",
          width: "data(w)", height: "data(h)", shape: "round-rectangle",
          "background-color": surface, "border-width": 1.5, "border-color": axis,
        } },
        { selector: "node.metric", style: { "background-color": tint(s1, 0.16), "border-color": s1 } },
        { selector: "node.term", style: { "background-color": tint(s2, 0.16), "border-color": s2, shape: "round-tag" } },
        { selector: "node.candidate", style: { "background-color": surface, "border-color": s2, "border-style": "dashed", color: muted, shape: "round-tag" } },
        { selector: "node.dimension", style: { "background-color": tint(s3, 0.16), "border-color": s3, shape: "cut-rectangle" } },
        { selector: "node.class", style: { "background-color": surface2, "border-color": muted, shape: "rectangle" } },
        { selector: "node.flow", style: { "background-color": surface, "border-color": ink, shape: "diamond", "font-style": "italic" } },
        { selector: "edge", style: {
          width: 1.5, "line-color": axis, "curve-style": "bezier", "target-arrow-shape": "none", "arrow-scale": 0.85,
          "font-family": FONT, "font-size": 10, color: muted, "text-rotation": "autorotate",
          "text-background-color": surface, "text-background-opacity": 1, "text-background-padding": 2,
        } },
        { selector: "edge.directed", style: { "target-arrow-shape": "triangle", "target-arrow-color": axis } },
        { selector: "edge.rel-notToConfuseWith", style: { "line-style": "dotted", width: 2, "line-color": tint(s2, 0.75), "target-arrow-shape": "none" } },
        { selector: "edge.rel-validFor", style: { "line-color": tint(s3, 0.65), "target-arrow-color": tint(s3, 0.65) } },
        { selector: "edge.rel-notValidFor", style: {
          "line-style": "dashed", "line-dash-pattern": [6, 4], width: 2, "line-color": critical, "target-arrow-color": critical,
          "target-arrow-shape": "tee", label: "data(label)", color: ink,
        } },
        { selector: "edge.rel-shipsTo, edge.rel-sellsTo, edge.rel-measuresFlow", style: { width: 2, "line-color": muted, "target-arrow-color": muted } },
        { selector: "edge.show-label", style: { label: "data(label)", color: ink } },
        { selector: ".hidden", style: { display: "none" } },
        { selector: ".faded", style: { opacity: 0.12 } },
        { selector: "node.lit", style: { "underlay-color": ink, "underlay-opacity": 0.1, "underlay-padding": 7 } },
        { selector: "node:selected", style: { "border-width": 3, "border-color": ink } },
        { selector: "edge:selected", style: { width: 3, label: "data(label)", color: ink } },
      ];
    }

    const cy = cytoscape({
      container: $("#cy"),
      elements,
      style: style(),
      layout: { name: "preset" },
      minZoom: 0.25,
      maxZoom: 3,
      userZoomingEnabled: false, // the mouse wheel keeps scrolling the page; zoom with the buttons
      userPanningEnabled: !coarse(),
      autoungrabify: coarse(),
      boxSelectionEnabled: false,
      selectionType: "single",
    });

    // One force layout over everything pushes the small vocabulary islands far
    // apart and leaves the core too small to read. So each connected part gets
    // its own seeded layout, and pack() then sets the parts out in rows that
    // fit the box. Parts follow the links on show, so a toggle lays the graph
    // out again.
    const PAD = 28;
    let parts = [];
    function layoutParts() {
      const shown = cy.nodes().filter((n) => !n.hasClass("hidden"));
      const links = cy.edges().filter((e) => !e.hasClass("hidden") && shown.contains(e.source()) && shown.contains(e.target()));
      const root = new Map(shown.map((n) => [n.id(), n.id()]));
      const rootOf = (id) => { while (root.get(id) !== id) { root.set(id, root.get(root.get(id))); id = root.get(id); } return id; };
      links.forEach((e) => { const a = rootOf(e.source().id()), b = rootOf(e.target().id()); if (a !== b) root.set(a, b); });
      const groups = new Map();
      shown.forEach((n) => { const r = rootOf(n.id()); if (!groups.has(r)) groups.set(r, []); groups.get(r).push(n); });
      parts = [...groups.values()].map((members) => cy.collection(members));
      for (const part of parts) if (part.length > 1) layoutPart(part);
      pack();
    }
    // A force layout can tangle: try three fixed seeds, keep the placement with
    // the fewest overlapping nodes and the smallest area, then push apart any
    // nodes that still touch. The graph looks the same on every load.
    function layoutPart(part) {
      // edgesWith keeps hidden "can be split by" links inside the part: they
      // pull each dimension toward the metrics it splits.
      const eles = part.union(part.edgesWith(part));
      let best = null;
      for (let attempt = 0; attempt < 3; attempt++) {
        const random = Math.random;
        Math.random = seeded(SEED + attempt);
        try {
          eles.layout({
            name: window.cytoscapeFcose ? "fcose" : "cose",
            quality: "proof", randomize: true, animate: false, fit: false,
            nodeSeparation: 55, nodeRepulsion: () => 5000,
            idealEdgeLength: (edge) => (edge.hasClass("rel-validFor") ? 80 : edge.hasClass("rel-notToConfuseWith") ? 40 : 50),
            edgeElasticity: (edge) => (edge.hasClass("rel-validFor") ? 0.1 : 0.45),
            gravity: 2.5, numIter: 5000,
          }).run();
        } finally {
          Math.random = random;
        }
        const bb = part.boundingBox();
        const score = overlapCount(part) * 1e9 + bb.w * bb.h;
        if (!best || score < best.score) best = { score, at: new Map(part.map((n) => [n.id(), { ...n.position() }])) };
      }
      part.positions((n) => best.at.get(n.id()));
      separate(part);
    }
    // How far two nodes overlap along x and y, counting a margin around each.
    const MARGIN = 8;
    function overlapOf(a, b) {
      const pa = a.position(), pb = b.position();
      return {
        x: (a.data("w") + b.data("w")) / 2 + MARGIN - Math.abs(pa.x - pb.x),
        y: (a.data("h") + b.data("h")) / 2 + MARGIN - Math.abs(pa.y - pb.y),
      };
    }
    function overlapCount(part) {
      const list = part.toArray();
      let count = 0;
      for (let i = 0; i < list.length; i++) {
        for (let j = i + 1; j < list.length; j++) {
          const o = overlapOf(list[i], list[j]);
          if (o.x > 0 && o.y > 0) count++;
        }
      }
      return count;
    }
    function separate(part) {
      const list = part.toArray();
      for (let round = 0; round < 50; round++) {
        let moved = false;
        for (let i = 0; i < list.length; i++) {
          for (let j = i + 1; j < list.length; j++) {
            const o = overlapOf(list[i], list[j]);
            if (o.x <= 0 || o.y <= 0) continue;
            moved = true;
            const pa = list[i].position(), pb = list[j].position();
            if (o.x < o.y) {
              const d = (pa.x <= pb.x ? -1 : 1) * (o.x / 2 + 0.5);
              list[i].position({ x: pa.x + d, y: pa.y });
              list[j].position({ x: pb.x - d, y: pb.y });
            } else {
              const d = (pa.y <= pb.y ? -1 : 1) * (o.y / 2 + 0.5);
              list[i].position({ x: pa.x, y: pa.y + d });
              list[j].position({ x: pb.x, y: pb.y - d });
            }
          }
        }
        if (!moved) break;
      }
    }
    // Shelf packing, tallest part first; tries every row width and keeps the
    // one that lets the whole graph show at the largest zoom.
    function pack() {
      if (!parts.length) return;
      const gap = 36;
      const boxes = parts.map((part) => ({ part, bb: part.boundingBox() })).sort((a, b) => b.bb.h - a.bb.h || b.bb.w - a.bb.w);
      const room = { w: Math.max(cy.width() - 2 * PAD, 80), h: Math.max(cy.height() - 2 * PAD, 80) };
      const shelve = (limit) => {
        let x = 0, y = 0, rowHeight = 0, width = 0;
        const spots = boxes.map(({ bb }) => {
          if (x > 0 && x + bb.w > limit) { x = 0; y += rowHeight + gap; rowHeight = 0; }
          const spot = { x, y };
          x += bb.w + gap;
          width = Math.max(width, x - gap);
          rowHeight = Math.max(rowHeight, bb.h);
          return spot;
        });
        return { spots, zoom: Math.min(room.w / width, room.h / (y + rowHeight)) };
      };
      const widest = Math.max(...boxes.map(({ bb }) => bb.w));
      const total = boxes.reduce((sum, { bb }) => sum + bb.w + gap, 0);
      let best = shelve(widest);
      for (let limit = widest + 10; limit <= total; limit += 10) {
        const option = shelve(limit);
        if (option.zoom > best.zoom + 1e-6) best = option;
      }
      boxes.forEach(({ part, bb }, i) => {
        const dx = best.spots[i].x - bb.x1, dy = best.spots[i].y - bb.y1;
        part.positions((n) => ({ x: n.position("x") + dx, y: n.position("y") + dy }));
      });
    }

    const validToggle = $("#toggle-valid");
    const candidateToggle = $("#toggle-candidates");
    const applyToggles = () => {
      cy.edges(".rel-validFor").toggleClass("hidden", !validToggle.checked);
      cy.nodes(".candidate").toggleClass("hidden", !candidateToggle.checked);
      layoutParts();
    };
    // After a toggle, keep showing what was in focus, or else the whole graph.
    const refit = () => {
      const focused = cy.$(".faded").length > 0;
      cy.fit(focused ? cy.elements(":visible").not(".faded") : cy.elements(":visible"), focused ? 70 : PAD);
    };
    validToggle.addEventListener("change", () => { applyToggles(); refit(); });
    candidateToggle.addEventListener("change", () => { applyToggles(); refit(); });
    applyToggles();
    cy.fit(cy.elements(":visible"), PAD);

    const clearFocus = () => cy.elements().removeClass("faded lit show-label");
    const focusOn = (collection) => {
      clearFocus();
      cy.elements().not(collection).addClass("faded");
      collection.nodes().addClass("lit");
      collection.edges().addClass("show-label");
    };
    const fitTo = (eles, padding = 60) => {
      if (reduceMotion()) cy.fit(eles, padding);
      else cy.animate({ fit: { eles, padding } }, { duration: 350 });
    };

    graph.selectNode = (id, { center = true } = {}) => {
      const node = cy.getElementById(id);
      if (!node.length) return;
      if (node.hasClass("candidate") && !candidateToggle.checked) { candidateToggle.checked = true; applyToggles(); }
      cy.elements().unselect();
      node.select();
      // Only lines on show count: a hidden "can be split by" link lights nothing.
      const lines = node.connectedEdges().filter((e) => !e.hasClass("hidden") && !e.source().hasClass("hidden") && !e.target().hasClass("hidden"));
      const neighborhood = node.union(lines).union(lines.connectedNodes());
      focusOn(neighborhood);
      if (center) fitTo(neighborhood, 80);
      showNode(id);
      pressQuery(null);
    };
    graph.selectEdge = (id) => {
      const edge = cy.getElementById(id);
      if (!edge.length) return;
      if (edge.hasClass("rel-validFor") && !validToggle.checked) { validToggle.checked = true; applyToggles(); }
      cy.elements().unselect();
      edge.select();
      focusOn(edge.union(edge.connectedNodes()));
      showEdge(id);
      pressQuery(null);
    };
    graph.highlight = (ids) => {
      const set = cy.collection(ids.map((id) => cy.getElementById(id)).filter((e) => e.length));
      if (!set.length) return;
      const edges = set.edgesWith(set);
      if (edges.some((e) => e.hasClass("rel-validFor")) && !validToggle.checked) { validToggle.checked = true; applyToggles(); }
      if (set.some((n) => n.hasClass("candidate")) && !candidateToggle.checked) { candidateToggle.checked = true; applyToggles(); }
      cy.elements().unselect();
      focusOn(set.union(edges.filter((e) => !e.hasClass("hidden"))));
      fitTo(set, 70);
    };
    graph.reset = (refit = true) => {
      cy.elements().unselect();
      clearFocus();
      if (refit) fitTo(cy.elements(":visible"), PAD);
    };

    cy.on("tap", "node", (event) => graph.selectNode(event.target.id(), { center: false }));
    cy.on("tap", "edge", (event) => graph.selectEdge(event.target.id()));
    cy.on("tap", (event) => { if (event.target === cy) reset(false); });
    cy.on("mouseover", "node", (event) => { $("#cy").style.cursor = "pointer"; event.target.connectedEdges().addClass("show-label"); });
    cy.on("mouseover", "edge", () => { $("#cy").style.cursor = "pointer"; });
    cy.on("mouseout", "node, edge", (event) => {
      $("#cy").style.cursor = "";
      if (event.target.isNode() && !event.target.selected() && !cy.$(":selected").length && !cy.$(".faded").length) {
        event.target.connectedEdges().removeClass("show-label");
      }
    });

    const zoomBy = (factor) => {
      const level = Math.min(cy.maxZoom(), Math.max(cy.minZoom(), cy.zoom() * factor));
      cy.zoom({ level, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } });
    };
    $("#graph-reset").before(
      el("button", { class: "btn", type: "button", "aria-label": "Zoom in", title: "Zoom in", onclick: () => zoomBy(1.25) }, "+"),
      el("button", { class: "btn", type: "button", "aria-label": "Zoom out", title: "Zoom out", onclick: () => zoomBy(0.8) }, "−"));

    // Touch screens: over the overview a swipe scrolls the page; once zoomed
    // in (with the buttons, or by picking a node) a swipe pans the graph.
    if (coarse()) {
      const overviewZoom = () => {
        const bb = cy.elements(":visible").boundingBox();
        return Math.min((cy.width() - 2 * PAD) / bb.w, (cy.height() - 2 * PAD) / bb.h);
      };
      cy.on("zoom", () => cy.userPanningEnabled(cy.zoom() > overviewZoom() * 1.05));
    }

    document.addEventListener("themechange", () => cy.style(style()));
    let lastSize = `${cy.width()}x${cy.height()}`;
    new ResizeObserver(() => {
      const now = `${$("#cy").clientWidth}x${$("#cy").clientHeight}`;
      if (now === lastSize) return;
      lastSize = now;
      cy.resize();
      if (!cy.$(":selected").length && !cy.$(".faded").length) { pack(); cy.fit(cy.elements(":visible"), PAD); }
    }).observe($("#cy"));
    ctx.cy = cy;
  }

  // ----------------------------------------------------- find and reset

  const find = $("#graph-find");
  const list = $("#graph-node-list");
  for (const n of [...O.nodes].sort((a, b) => a.label.localeCompare(b.label))) list.append(el("option", { value: n.label }));
  const lookup = (text) => {
    const q = text.trim().toLowerCase();
    if (!q) return null;
    return O.nodes.find((n) => n.label.toLowerCase() === q)
      || O.nodes.find((n) => n.label.toLowerCase().startsWith(q))
      || O.nodes.find((n) => n.label.toLowerCase().includes(q) || n.id.toLowerCase().includes(q));
  };
  const findNow = () => {
    const n = lookup(find.value);
    if (n) { graph.selectNode(n.id); showNode(n.id); }
  };
  find.addEventListener("change", findNow);
  find.addEventListener("keydown", (event) => { if (event.key === "Enter") { findNow(); event.preventDefault(); } });

  function reset(refit = true) {
    graph.reset(refit);
    pressQuery(null);
    $("#cq-result").hidden = true;
    showHint();
  }
  $("#graph-reset").addEventListener("click", () => reset(true));

  ctx.showNode = (id) => {
    $("#ontology").scrollIntoView({ behavior: reduceMotion() ? "auto" : "smooth", block: "start" });
    graph.selectNode(id);
    showNode(id);
  };

  // ============================================================== panel

  function nodeButton(id) {
    return el("button", { class: "linklike", type: "button", onclick: () => { graph.selectNode(id); showNode(id); } }, nameOf(id));
  }
  function swatch(kind) {
    return el("span", { class: `node-swatch k-${kind}`, "aria-hidden": "true" });
  }

  function dl(pairs) {
    const rows = pairs.filter(Boolean).filter(([, v]) => v != null && v !== "");
    if (!rows.length) return null;
    return el("dl", {}, rows.flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v)]));
  }

  function showHint() {
    const governed = O.nodes.filter((n) => n.kind === "metric" && n.status);
    fill(panel, 
      el("h3", {}, "Read the graph"),
      el("p", { class: "panel-hint" },
        "Click a node to see its definition and every relation it takes part in, or click a line to read the relation. ",
        "Dashed lines labelled “cannot be split by” mark the splits that make no sense, with the reason."),
      el("h4", {}, "Start with"),
      el("ul", { class: "rel-list" }, governed.map((n) => el("li", {}, swatch(n.kind), nodeButton(n.id)))),
    );
  }

  function relationItems(id) {
    const items = [];
    for (const e of O.edges) {
      if (e.source !== id && e.target !== id) continue;
      const outgoing = e.source === id;
      const other = outgoing ? e.target : e.source;
      const reason = e.reason ? el("span", { class: "muted small", style: { flexBasis: "100%" } }, e.reason) : null;
      if (!e.directed || outgoing) {
        items.push({ order: `${relLabel(e.relation)} ${nameOf(other)}`, li: el("li", {}, el("span", { class: "rel-name" }, relLabel(e.relation)), nodeButton(other), reason) });
      } else {
        items.push({ order: `~${relLabel(e.relation)} ${nameOf(other)}`, li: el("li", {}, nodeButton(other), el("span", { class: "rel-name" }, `${relLabel(e.relation)} this`), reason) });
      }
    }
    return items.sort((a, b) => a.order.localeCompare(b.order)).map((x) => x.li);
  }

  function hostLabel(url) {
    try {
      const u = new URL(url);
      return `${u.hostname.replace(/^www\./, "")} · ${u.pathname.split("/").pop()}`;
    } catch { return url; }
  }

  function showNode(id) {
    const n = nodes.get(id);
    if (!n) return;
    const kind = kinds.get(n.kind);
    const attributes = Object.entries(n.attributes || {}).map(([k, v]) => [ATTRIBUTE_LABELS[k] || prettyKey(k), v]);
    const rels = relationItems(id);
    fill(panel, 
      el("div", { class: "eyebrow", style: { marginBottom: "4px" } }, swatch(n.kind), kind ? kind.label : n.kind),
      el("h3", {}, n.label),
      el("div", { class: "curie" }, n.id),
      n.status ? el("p", { style: { margin: "8px 0 0" } }, statusBadge(n.status)) : null,
      n.comment ? el("p", { style: { marginTop: "10px" } }, n.comment) : null,
      dl([
        ...attributes,
        n.category ? ["Category", n.category] : null,
        n.kind === "class" && n.instances != null ? ["Instances", `${fmt.int(n.instances)} in the synthetic data (not drawn)`] : null,
        n.subclass_of ? ["Subclass of", nameOf(n.subclass_of)] : null,
        n.domain ? ["From", nameOf(n.domain)] : null,
        n.range ? ["To", nameOf(n.range)] : null,
        n.grain_dimensions?.length ? ["Grain (hasGrain)", n.grain_dimensions.map(nameOf).join(", ")] : null,
      ]),
      n.synonyms?.length ? el("div", {}, el("h4", {}, "Synonyms"), el("p", {}, n.synonyms.map((s) => el("span", { class: "chip" }, s)))) : null,
      rels.length ? el("div", {}, el("h4", {}, `Relations (${rels.length})`), el("ul", { class: "rel-list" }, rels)) : el("p", { class: "muted small" }, "No drawn relations."),
      n.links?.length ? el("div", {}, el("h4", {}, "Source"), el("p", { class: "small" },
        n.links.flatMap((url, i) => [i ? " · " : null, el("a", { href: url, target: "_blank", rel: "noopener" }, hostLabel(url))]))) : null,
      n.kind === "term" && ctx.openTerm
        ? el("p", { style: { marginTop: "12px" } }, el("button", { class: "btn", type: "button", onclick: () => ctx.openTerm(local(id)) }, "Open in the glossary"))
        : null,
    );
  }

  function showEdge(id) {
    const e = O.edges.find((x) => x.id === id);
    if (!e) return;
    const r = relations.get(e.relation);
    fill(panel, 
      el("div", { class: "eyebrow", style: { marginBottom: "4px" } }, "Relation"),
      el("h3", {}, r?.label || local(e.relation)),
      el("div", { class: "curie" }, e.relation),
      el("p", { style: { marginTop: "10px" } }, nodeButton(e.source), e.directed ? " → " : " ↔ ", nodeButton(e.target)),
      e.reason ? el("p", {}, el("strong", {}, "Why: "), e.reason) : null,
      r?.comment ? el("p", { class: "muted small" }, r.comment) : null,
      dl([r?.domain ? ["Domain", nameOf(r.domain)] : null, r?.range ? ["Range", nameOf(r.range)] : null]),
    );
  }

  // ======================================================= legend, table

  function buildLegend() {
    const box = $("#graph-legend");
    for (const k of O.kinds) {
      const note = k.id === "candidate" ? ", switch on above" : "";
      box.append(el("span", { class: "legend-item", title: k.comment || "" }, swatch(k.id), `${k.label} (${k.count}${note})`));
    }
    const edge = (cls, text) => el("span", { class: "legend-item" }, el("span", { class: `edge-swatch ${cls}`, "aria-hidden": "true" }), text);
    box.append(
      edge("", "relation (arrow points to the object)"),
      edge("dotted", relLabel("bm:notToConfuseWith")),
      edge("dashed", relLabel("bm:notValidFor")),
      edge("valid", `${relLabel("bm:validFor")} (switch on above)`),
    );
  }

  function buildTable() {
    const toggle = $("#ontology .table-toggle");
    const kindLabel = (id) => kinds.get(nodes.get(id)?.kind)?.label || "";
    const rows = [...O.edges].sort((a, b) => relLabel(a.relation).localeCompare(relLabel(b.relation)) || nameOf(a.source).localeCompare(nameOf(b.source)));
    tableToggle(toggle, $("#graph-table"), () => dataTable([
      { label: "Subject", value: (e) => nameOf(e.source) },
      { label: "Kind", value: (e) => kindLabel(e.source) },
      { label: "Relation", value: (e) => relLabel(e.relation) },
      { label: "Object", value: (e) => nameOf(e.target) },
      { label: "Kind", value: (e) => kindLabel(e.target) },
      { label: "Reason", value: (e) => e.reason || "" },
    ], rows, { caption: "Every relation drawn in the ontology graph" }), ["Show every relation as a table", "Hide the relation table"]);
  }

  // ================================================ competency questions

  function pressQuery(button) {
    for (const b of $$("#cq-list .cq-btn")) b.setAttribute("aria-pressed", String(b === button));
  }

  function buildQueries() {
    $("#cq-intro").append(
      `${cap(spell(O.queries.length))} questions the ontology was built to answer. `,
      el("code", {}, "ontology/run_queries.py"),
      " runs each one as SPARQL over the Turtle file. Pick one to see its answer here and the nodes it touches in the graph.");
    const box = $("#cq-list");
    for (const q of O.queries) {
      const button = el("button", { class: "cq-btn", type: "button", "aria-pressed": "false", "aria-controls": "cq-result" },
        el("span", { class: "cq-id" }, q.id), el("span", {}, q.question));
      button.addEventListener("click", () => openQuery(q, button));
      box.append(button);
    }
  }

  function openQuery(q, button) {
    pressQuery(button);
    const cell = (value) => (typeof value === "string" && nodes.has(value)
      ? el("span", { class: "cell-node" }, nodeButton(value))
      : String(value ?? ""));
    const result = $("#cq-result");
    result.hidden = false;
    fill(result, 
      el("h3", {}, el("span", { class: "cq-id" }, q.id), " ", q.question),
      q.notes ? el("p", { class: "muted small", style: { marginTop: "6px" } }, q.notes) : null,
      el("div", { class: "table-scroll", style: { maxHeight: "none" } },
        dataTable(q.columns.map((c, i) => ({ label: c, value: (row) => cell(row[i]) })), q.rows, { caption: `Answer to ${q.id}` })),
      el("p", { class: "small muted", style: { marginTop: "8px" } },
        `${q.rows.length} row${q.rows.length === 1 ? "" : "s"}. `,
        el("button", { class: "linklike", type: "button", onclick: () => $("#ontology .graph-layout").scrollIntoView({ behavior: reduceMotion() ? "auto" : "smooth" }) },
          "See the highlighted nodes in the graph")),
      el("details", { class: "inline" }, el("summary", {}, "SPARQL query"), el("pre", { class: "code" }, q.sparql)),
    );
    graph.highlight(q.highlight);
  }
}
