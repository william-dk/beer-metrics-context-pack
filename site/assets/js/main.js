// Entry point: load the JSON that site/build_site.py exports, then draw each screen.
// A screen that fails is reported in place; the others still render.

import { $, $$, el, sectionError } from "./util.js";
import { renderHero } from "./hero.js";
import { renderGlossary } from "./glossary.js";
import { renderOntology } from "./ontology.js";
import { renderEval } from "./eval.js";
import { renderMethod } from "./method.js";

const FILES = {
  weekly: "data/synthetic_weekly_volume.json",
  glossary: "data/glossary.json",
  graph: "data/ontology_graph.json",
  evals: "data/synthetic_eval_results.json",
  meta: "data/site_meta.json",
};

async function loadAll() {
  const pairs = await Promise.all(Object.entries(FILES).map(async ([key, url]) => {
    const response = await fetch(url, { cache: "no-cache" });
    if (!response.ok) throw new Error(`${url} returned HTTP ${response.status}`);
    return [key, await response.json()];
  }));
  return Object.fromEntries(pairs);
}

function showLoadError(error) {
  const box = $("#load-error");
  box.hidden = false;
  const viaFile = location.protocol === "file:";
  box.append(el("div", { class: "load-error" },
    el("strong", {}, "The page could not load its data. "),
    viaFile
      ? "Browsers block data files on pages opened straight from disk. Serve the site folder over HTTP instead, for example with "
      : "Reload the page; if this persists, rebuild the data files with ",
    el("code", {}, viaFile ? "python -m http.server -d site" : "python site/build_site.py"),
    ". ",
    el("span", { class: "muted" }, `(${error.message})`)));
}

// ------------------------------------------------------------------ theme

const media = window.matchMedia("(prefers-color-scheme: dark)");
const currentTheme = () => document.documentElement.dataset.theme || (media.matches ? "dark" : "light");

function setupTheme() {
  const button = $("#theme-toggle");
  const label = () => {
    const next = currentTheme() === "dark" ? "light" : "dark";
    button.textContent = next === "dark" ? "Dark theme" : "Light theme";
    button.setAttribute("aria-label", `Switch to the ${next} theme`);
  };
  label();
  button.addEventListener("click", () => {
    const next = currentTheme() === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("bmcp-theme", next); } catch (e) { /* private mode */ }
    label();
    document.dispatchEvent(new CustomEvent("themechange"));
  });
  media.addEventListener("change", () => {
    if (document.documentElement.dataset.theme) return;
    label();
    document.dispatchEvent(new CustomEvent("themechange"));
  });
}

// ---------------------------------------------------------- nav highlight

function setupNav() {
  const links = new Map($$(".site-nav a").map((a) => [a.getAttribute("href").slice(1), a]));
  const observer = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      for (const a of links.values()) a.removeAttribute("aria-current");
      const link = links.get(entry.target.id);
      if (!link) continue;
      link.setAttribute("aria-current", "true");
      // On a narrow screen the nav scrolls sideways: keep the current link in view.
      const nav = link.parentElement;
      if (nav.scrollWidth > nav.clientWidth) {
        const offset = link.getBoundingClientRect().left - nav.getBoundingClientRect().left;
        nav.scrollBy({ left: offset - 24, behavior: "smooth" });
      }
    }
  }, { rootMargin: "-45% 0px -50% 0px" });
  for (const id of links.keys()) {
    const section = document.getElementById(id);
    if (section) observer.observe(section);
  }
}

// ------------------------------------------------------------------- main

function run(name, container, fn) {
  try {
    fn();
  } catch (error) {
    sectionError(container, error);
    console.error(`${name} failed`, error);
  }
}

function missingLibrary(container, name) {
  container.append(el("div", { class: "load-error" },
    `${name} did not load from the CDN, so this part of the page cannot be drawn. The table view below still works.`));
}

async function main() {
  setupTheme();
  setupNav();
  let data;
  try {
    data = await loadAll();
  } catch (error) {
    showLoadError(error);
    return;
  }

  const ctx = {}; // cross-screen links, filled in by the renderers

  run("hero", $("#overview .wrap"), () => {
    if (!window.Plot || !window.d3) missingLibrary($("#hero-chart"), "Observable Plot");
    renderHero(data.weekly, ctx);
  });
  run("glossary", $("#glossary .wrap"), () => renderGlossary(data.glossary, ctx));
  run("ontology", $("#ontology .wrap"), () => {
    if (!window.cytoscape) missingLibrary($("#cy"), "Cytoscape.js");
    renderOntology(data.graph, ctx);
  });
  run("eval", $("#eval .wrap"), () => renderEval(data.evals, ctx));
  run("method", $("#method .wrap"), () => renderMethod(data.meta, data, ctx));

  // Honour a deep link such as #term-shipments once the content exists.
  if (location.hash.length > 1) {
    const target = document.getElementById(decodeURIComponent(location.hash.slice(1)));
    if (target) target.scrollIntoView();
    if (location.hash.startsWith("#term-") && ctx.openTerm) ctx.openTerm(location.hash.slice(6), false);
  }
}

main();
