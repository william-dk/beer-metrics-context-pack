// Screen 5: method and disclaimers, plus the footer repository line.
// Facts come from data/site_meta.json; nothing here is typed by hand
// except the description of what the project is.

import { $, el, fmt, spell } from "./util.js";

const isoDates = /\b(\d{4}-\d{2}-\d{2})\b/g;

export function renderMethod(M, data, ctx) {
  const d = M.data;
  const grid = $("#method-grid");
  const card = (title, ...content) => el("div", { class: "card method-card" }, el("h3", {}, title), ...content);
  // File paths may break after a slash (never inside a name) on narrow cards.
  const code = (text) => el("code", {}, text.split("/").flatMap((part, i) => (i ? ["/", el("wbr"), part] : [part])));

  // 1. Synthetic data
  grid.append(card("Synthetic data",
    el("p", {},
      "Every volume, inventory figure and eval answer on this page comes from a generated dataset, not from the company. ",
      code("data/generate.py"), ` writes ${fmt.int(d.days)} days of daily data, ${fmt.date(d.first_date)} to ${fmt.date(d.last_date)} `,
      `(fiscal ${fmt.list(d.fiscal_years)}), into a DuckDB star schema with a fixed random seed, so every run produces the same numbers. `,
      "Volumes are deliberately far below the company's scale."),
    el("ul", {},
      el("li", {}, `${d.skus} SKUs in ${spell(d.brands)} brands and ${spell(d.brand_families)} brand families`),
      el("li", {}, `${d.distributors} distributors in ${d.distributor_states} states, selling to ${spell(d.retail_channels)} retail channels`),
      el("li", {}, `${fmt.int(d.shipment_rows)} shipment rows and ${fmt.int(d.depletion_rows)} depletion rows`)),
  ));

  // 2. Definitions from public filings
  grid.append(card("Definitions from public filings",
    el("p", {},
      "Each glossary definition cites a page in one of these public documents. Where the filings are silent, the term is marked Draft ",
      "and an open question names who should confirm it."),
    el("ul", {}, M.documents.map((doc) => el("li", {},
      el("strong", {}, doc.short_name), ": ",
      doc.links.length === 1
        ? el("a", { href: doc.links[0].url, target: "_blank", rel: "noopener" }, doc.document)
        : [doc.document, " (", doc.links.flatMap((l, i) => [i ? ", " : null, el("a", { href: l.url, target: "_blank", rel: "noopener" }, l.label)]), ")"],
      el("span", { class: "doc-filed" }, ` · filed ${doc.filed.replace(isoDates, (m) => fmt.date(m))}`)))),
  ));

  // 3. Checks
  grid.append(card("Checks keep the layers in step",
    el("p", {},
      "The same term and metric IDs run through the glossary, the SQL views, the Power BI semantic model, the ontology and the eval. ",
      code("checks/run_checks.py"), " fails when the SQL, the Power BI measures or the ontology drift from the definitions. ",
      "It also runs the data rules that ", code("glossary/metrics.yaml"), " lists:"),
    el("ul", { class: "checks-list" }, M.checks.map((c) => el("li", {}, code(c.id), `: ${c.rule}`))),
  ));

  // 4. How this page is built
  grid.append(card("How this page is built",
    el("p", {},
      code("site/build_site.py"), " reads the repository's own files and writes the JSON this page draws, so the page carries no hand-typed numbers. ",
      "It reads:"),
    el("ul", {}, M.inputs.map((path) => el("li", {}, code(path)))),
    el("p", { class: "small muted", style: { marginTop: "10px" } },
      "Tools: Python with DuckDB, PyYAML and rdflib; a Power BI semantic model saved as TMDL; the DeepSeek API for the eval runs; ",
      "Observable Plot and Cytoscape.js for this page."),
  ));

  // 5. Personal project
  grid.append(card("A personal project",
    el("p", {},
      el("strong", {}, "Not affiliated with Constellation Brands. "),
      "This is a personal portfolio project. It is not affiliated with, endorsed by or connected to Constellation Brands, ",
      "and it uses none of the company's internal data. Brand names appear only as labels on synthetic data, and the page uses no company logo or brand visuals."),
    el("p", {},
      "“Verified” in the glossary means checked against public filings, not certified by the company. ",
      "The eval is illustrative, not a benchmark."),
  ));

  // 6. Repository
  const repoLine = M.repo_url
    ? el("p", {}, "Code, data generator, checks and every eval answer: ", el("a", { href: M.repo_url, target: "_blank", rel: "noopener" }, M.repo_url.replace(/^https?:\/\//, "")))
    : el("p", {}, "Code, data generator, checks and every eval answer live in one repository. ",
      el("span", { class: "placeholder" }, "Link to follow once the repository is public"));
  grid.append(card("Repository", repoLine,
    el("p", { class: "small muted" }, "To rebuild this page's data: ", code("python site/build_site.py"), ".")));

  // footer
  const footer = $("#footer-repo");
  if (M.repo_url) footer.append("Repository: ", el("a", { href: M.repo_url, target: "_blank", rel: "noopener" }, M.repo_url.replace(/^https?:\/\//, "")));
  else footer.append("Repository: ", el("span", { class: "placeholder" }, "link to follow once it is public"));
}
