# The one-page site

A static page (plain HTML, CSS and JavaScript, no build step) that shows the
project in five screens:

1. **Two answers**: weekly shipments vs depletions in case equivalents, with
   distributor days of inventory below.
2. **Glossary**: searchable term cards from `glossary/glossary.csv` and
   `glossary/metrics.yaml`.
3. **Ontology**: a clickable graph of the classes, metrics, dimensions and
   terms in `ontology/ontology.ttl` (no instance data), plus the competency
   questions.
4. **AI eval**: the four-condition score table and answers side by side.
5. **Method and disclaimers**.

All data on the page is **synthetic**. Personal portfolio project, not
affiliated with Constellation Brands.

## Rebuild the data

The page carries no hand-typed numbers. `build_site.py` reads the repository's
own sources (the DuckDB file, the glossary, the ontology, the eval results) and
writes everything the page shows into `site/data/*.json`. From the repo root:

```
.venv\Scripts\python.exe site\build_site.py           # write site/data/*.json
.venv\Scripts\python.exe site\build_site.py --check   # exit 1 if site/data is out of date
```

Rerun it after changing the glossary, the ontology, the data or the eval.

## Preview locally

The page loads its JSON with `fetch`, so open it through a local web server,
not as a file:

```
.venv\Scripts\python.exe -m http.server 8000 -d site
```

then open http://localhost:8000/.

## Files

| Path | What it holds |
|---|---|
| `index.html` | page structure and the fixed text |
| `assets/site.css` | layout, light and dark themes, chart colors |
| `assets/js/main.js` | loads the JSON files, theme switch, section nav |
| `assets/js/hero.js` | screen 1 charts (Observable Plot) |
| `assets/js/glossary.js` | screen 2 |
| `assets/js/ontology.js` | screen 3 graph (Cytoscape.js with fcose) |
| `assets/js/eval.js` | screen 4 |
| `assets/js/method.js` | screen 5 and the footer |
| `assets/js/util.js` | shared helpers; data text goes into the DOM as text, never as HTML |
| `data/*.json` | written by `build_site.py`; do not edit by hand |

The libraries (d3, Observable Plot, Cytoscape.js and its fcose layout) load
from jsDelivr with pinned versions and integrity hashes; nothing is vendored.

## Publishing

- The site has no server code: any static host can serve the `site/` folder.
  Every path in the page is relative (`assets/...`, `data/...`), so it also
  works under a subpath such as
  `https://william-dk.github.io/beer-metrics-context-pack/`.
- `data/*.json` are committed with the page. The build is deterministic: no
  timestamps or local paths, a fixed order everywhere, and DuckDB on one thread.
  A rebuild with unchanged inputs writes byte-identical files, so `--check`
  can guard them before a commit or in CI.
- `REPO_URL` near the top of `build_site.py` is the repository link that the
  Method screen and the footer show; `None` shows a placeholder instead.
