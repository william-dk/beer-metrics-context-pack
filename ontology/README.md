# Ontology

> **SYNTHETIC DATA.** The instances (SKUs, distributors, fiscal periods) come from the synthetic star schema in [`../data/`](../data/). Brand names are the company's public beer brands; every distributor is fictional. Personal portfolio project, not affiliated with Constellation Brands.

One Turtle file, [`ontology.ttl`](ontology.ttl), describes the beer three-tier distribution chain: the entities, how they relate, and which business terms and metrics govern them. It turns rules that usually live in someone's head, such as *shipments cannot be split by retail channel*, into statements a query, a BI tool or an AI assistant can read, each with its reason.

| File | What it is |
| --- | --- |
| [`ontology.ttl`](ontology.ttl) | Generated. Classes and relations (RDFS and OWL), glossary terms (SKOS) and instance data |
| [`build_ontology.py`](build_ontology.py) | Builds `ontology.ttl` from the glossary and the dimension tables. `--check` fails if the file is out of date |
| [`competency_queries.sparql`](competency_queries.sparql) | Six competency questions, one SPARQL query each |
| [`run_queries.py`](run_queries.py) | Runs the queries with rdflib, checks every answer against the source files, and writes the two generated sections below |

## The model

```mermaid
flowchart LR
    subgraph product ["Product hierarchy"]
        direction LR
        SKU -- "of brand" --> Brand -- "in brand family" --> BF["Brand family"]
    end
    subgraph chain ["Three-tier chain: two flows"]
        direction LR
        Supplier --- SHIP(["ships to"]) --> Distributor --- SELL(["sells to"]) --> Retailer
    end
    subgraph context ["Context every record shares"]
        direction LR
        Metric -- "defined by" --> GT["Glossary term"]
        GT -- "not to confuse with" --> GT
        Metric -- "derived from" --> Metric
        Metric -- "has grain" --> Dimension
        FP["Fiscal period"] -- "within fiscal year" --> FP
    end
    Supplier -- "supplies" --> BF
    Distributor -- "operates in" --> State
    Retailer -- "in channel" --> RC["Retail channel"]
    Metric -. "shipments_volume measures" .-> SHIP
    Metric -. "depletions_volume measures" .-> SELL
```

The top row is the product hierarchy, the middle row the three-tier chain, the bottom row the context every record shares. Each of the two volume metrics hangs on one flow. That is why they are not interchangeable: a shipment ends at the distributor, before any retailer exists, so shipments have no retail channel to split by.

<!-- ontology-summary:start (written by run_queries.py; do not edit by hand) -->

2,017 triples. Instances counted with their subclasses.

**Classes**

| Class | Label | Kind | Instances | Meaning |
| --- | --- | --- | --- | --- |
| `bm:Supplier` | Supplier | core | 1 | The brand owner: brews and imports the beer and ships it to distributors. |
| `bm:BrandFamily` | Brand family | core | 4 | A group of brands sold under one name, such as the Modelo Brand Family (dim_product.brand_family). |
| `bm:Brand` | Brand | core | 10 | One brand within a brand family, such as Modelo Especial. |
| `bm:SKU` | SKU | core | 19 | The smallest unit sold: one brand in one package. Carries the case-equivalent conversion factor. |
| `bm:Distributor` | Distributor | core | 30 | The middle tier: a wholesaler that buys from the supplier and sells to retailers. Every distributor in this project is fictional. |
| `bm:Retailer` | Retailer | core | 0 | The consumer-facing tier: on-premise or off-premise accounts that buy from distributors. The synthetic data identifies retailers only by retail channel, so this class has no instances. |
| `bm:FiscalPeriod` | Fiscal period | core | 116 | A span of the fiscal calendar, which runs from March 1 to the last day of February. |
| `bm:Metric` | Metric | core | 8 | A computable measure with a formula, a grain and a unit, defined in glossary/metrics.yaml. |
| `bm:GlossaryTerm` | Glossary term | core | 16 | A governed business term from glossary/glossary.csv. |
| `bm:FiscalYear` | Fiscal year | helper | 2 | March 1 to the last day of February, named for the year it ends in. |
| `bm:FiscalQuarter` | Fiscal quarter | helper | 8 | Q1 Mar-May, Q2 Jun-Aug, Q3 Sep-Nov, Q4 Dec-Feb. |
| `bm:FiscalWeek` | Fiscal week | helper | 106 | A 7-day bucket counted from March 1. Week 53 is a 1-day stub (2 days in leap years). Weeks 14, 27 and 40 straddle two fiscal quarters. |
| `bm:State` | State | helper | 51 | A U.S. state or D.C. (dim_geography). |
| `bm:RetailChannel` | Retail channel | helper | 6 | A type of retail account, such as Grocery or Bar & Restaurant, with its premise type (dim_channel). |
| `bm:Dimension` | Dimension | helper | 5 | A dimension table of the star schema that metrics can be grouped by. |
| `bm:Status` | Status | helper | 3 | Governance status of a term or metric: Draft, Verified or Deprecated. |
| `bm:CandidateTerm` | Candidate term | helper | 16 | A term that glossary.csv says people confuse with a glossary term, but that is not in the glossary itself. |

**Relations**

| Property | Label | From | To | Links in the data |
| --- | --- | --- | --- | --- |
| `bm:supplies` | supplies | Supplier | Brand family | 4 |
| `bm:inBrandFamily` | in brand family | Brand | Brand family | 10 |
| `bm:ofBrand` | of brand | SKU | Brand | 19 |
| `bm:shipsTo` | ships to | Supplier | Distributor | 30 |
| `bm:sellsTo` | sells to | Distributor | Retailer | 0 |
| `bm:operatesIn` | operates in | Distributor | State | 30 |
| `bm:inChannel` | in channel | Retailer | Retail channel | 0 |
| `bm:measuresFlow` | measures flow | Metric | rdf:Property | 2 |
| `bm:derivedFrom` | derived from | Metric | Metric | 9 |
| `bm:hasGrain` | has grain | Metric | Dimension | 10 |
| `bm:validFor` | can be split by | Metric | Dimension | 13 |
| `bm:notValidFor` | cannot be split by | Metric | Dimension | 2 |
| `bm:definedBy` | defined by | Metric | Glossary term | 4 |
| `bm:notToConfuseWith` | not to confuse with | Glossary term | skos:Concept | 28 |
| `bm:status` | status | any | Status | 19 |
| `bm:withinFiscalYear` | within fiscal year | Fiscal period | Fiscal year | 114 |
| `bm:describes` | describes | Dimension | owl:Class | 5 |

<!-- ontology-summary:end -->

## How the instance data is generated

Nothing in the instance data is typed by hand. `build_ontology.py` reads it from the sources below; rerun it after the glossary or the data changes.

| Instances | Source | Rule |
| --- | --- | --- |
| Glossary terms | `glossary/glossary.csv` | One `skos:Concept` per row. Synonyms become `skos:altLabel`, the category a `skos:Collection`, the status `bm:status` |
| Candidate terms | `not_to_confuse_with` in `glossary.csv` | Entries that are not a `term_id` become `bm:CandidateTerm` in a second concept scheme |
| Metrics | `glossary/metrics.yaml` | The 3 core metrics, the 2 components of `days_of_inventory` and the 3 derived metrics. `bm:derivedFrom` links come from the metric ids each formula names |
| Dimension rules | `dimensions` in `metrics.yaml` | `valid` becomes `bm:validFor`; `not_valid` becomes `bm:notValidFor`, with the reason attached |
| Flows | `expression.sql` in `metrics.yaml` | A metric that sums `fact_shipments` measures `bm:shipsTo`; one that sums `fact_depletions` measures `bm:sellsTo` |
| Supplier | constant | The brand owner, which `bm:shipsTo` every distributor in `fact_shipments` |
| Brand families, brands, SKUs | `dim_product` | SKU attributes include the case-equivalent factor |
| Distributors and states | `dim_distributor`, `dim_geography` | Each distributor `bm:operatesIn` one state |
| Retail channels | `dim_channel` | With premise type |
| Fiscal years, quarters, weeks | `dim_date` | Start and end dates and day counts. Week 53 is a 1-day stub |

## Design choices

- **Two flows, not two numbers.** `bm:shipsTo` and `bm:sellsTo` are relations between tiers, and each volume metric points at the flow it counts (`bm:measuresFlow`). Question 1 below uses this to find every metric that depends on distributor-reported data.
- **Rules carry their reasons.** Each *cannot be split by* statement keeps the reason from `metrics.yaml` as an OWL 2 axiom annotation, so whoever reads the rule also gets the why.
- **Derived metrics inherit restrictions.** A metric cannot be split by a dimension that one of its inputs cannot be split by. Question 5 applies this rule, so `metrics.yaml` only states it for the core metrics.
- **No reasoner needed.** rdflib with SPARQL 1.1 property paths (`bm:derivedFrom+`, `bm:ofBrand/bm:inBrandFamily`) answers every question. `bm:derivedFrom` is still declared transitive for tools that reason.
- **Candidate terms are a backlog.** `glossary.csv` names 16 terms that people confuse with glossary terms but that are not in the glossary, such as *gross sales*, *calendar year* and *physical case*. They are kept as SKOS concepts in a separate scheme, ready for the glossary owners to review.
- **Known gaps.**
  - Retailers appear only as retail channels, because the synthetic data has no retailer ids.
  - Brands have no category or style, because `dim_product` has no such column and it would have to be invented.
  - Net Sales is a glossary term and a Power BI measure but is not in `metrics.yaml`, so it has no Metric node.
  - IRIs use `example.org`, a domain reserved for documentation; nothing is published there.

## How to run

```powershell
.venv\Scripts\python.exe ontology\build_ontology.py
```

```powershell
.venv\Scripts\python.exe ontology\run_queries.py
```

Both accept `--check`, which changes nothing and exits 1 if `ontology.ttl` or this README is out of date, or if an answer disagrees with the source files.

## Competency questions

Each question is answered by one SPARQL query over `ontology.ttl`. `run_queries.py` checks each answer against the source files directly: for example, the Draft terms in question 6 must be exactly the Draft rows of `glossary.csv`, and question 5 must say that depletions can be split by retail channel and shipments cannot.

<!-- competency-results:start (written by run_queries.py; do not edit by hand) -->

### CQ1. Which metrics depend on data from the distributor tier?

The distributor tier's own data is its sales to retailers: the bm:sellsTo flow, whose domain is bm:Distributor. (Shipments are the supplier's own records.) A metric depends on that data if it measures the flow, or is derived from a metric that does, in any number of steps.

| metric | how | flow |
| --- | --- | --- |
| metric:avg_daily_depletions_28d | derived from depletions_volume | bm:sellsTo |
| metric:days_of_inventory | derived from depletions_volume | bm:sellsTo |
| metric:depletion_growth_yoy | derived from depletions_volume | bm:sellsTo |
| metric:depletion_growth_yoy_sda | derived from depletions_volume | bm:sellsTo |
| metric:depletions_volume | measures the flow | bm:sellsTo |
| metric:distributor_inventory_ce | derived from depletions_volume | bm:sellsTo |
| metric:ship_depletion_gap | derived from depletions_volume | bm:sellsTo |

<details><summary>SPARQL</summary>

```sparql
PREFIX bm:   <https://example.org/beer-metrics/ontology#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

SELECT ?metric ?how ?flow
WHERE {
  ?flow rdfs:domain bm:Distributor .
  ?base bm:measuresFlow ?flow .
  ?metric bm:derivedFrom* ?base .
  BIND(IF(?metric = ?base, "measures the flow",
          CONCAT("derived from ", STRAFTER(STR(?base), "metric/"))) AS ?how)
}
ORDER BY ?metric
```

</details>

### CQ2. Which metrics is days_of_inventory derived from?

bm:derivedFrom+ follows the derivation one or more steps.

| input | step | formula |
| --- | --- | --- |
| metric:avg_daily_depletions_28d | direct | depletions_volume over the 28 days ending on the as-of date, divided by 28 |
| metric:distributor_inventory_ce | direct | opening_ce + cumulative (shipments_volume - depletions_volume) through the as-of date, per distributor x sku (glossary term distributor_inventory) |
| metric:depletions_volume | indirect | SUM(fact_depletions.cases * dim_product.ce_factor) |
| metric:shipments_volume | indirect | SUM(fact_shipments.cases * dim_product.ce_factor) |

<details><summary>SPARQL</summary>

```sparql
PREFIX bm:     <https://example.org/beer-metrics/ontology#>
PREFIX metric: <https://example.org/beer-metrics/metric/>
PREFIX rdfs:   <http://www.w3.org/2000/01/rdf-schema#>

SELECT ?input ?step ?formula
WHERE {
  metric:days_of_inventory bm:derivedFrom+ ?input .
  ?input bm:formula ?formula .
  BIND(IF(EXISTS { metric:days_of_inventory bm:derivedFrom ?input },
          "direct", "indirect") AS ?step)
}
ORDER BY ?step ?input
```

</details>

### CQ3. Which glossary terms could someone mean by "sales" or "sales volume"?

Searches every preferred and alternative label for the words "sales", "sell-" or "volume" (whole words, so "wholesaler" does not match), then shows what each match must not be confused with.

| term | matching_labels | not_to_confuse_with |
| --- | --- | --- |
| term:depletions | STR (sales to retailers), sell-through | Shipments |
| term:net_sales | Net sales, sales | Organic net sales, gross sales |
| term:organic_net_sales | Organic net sales, like-for-like sales, organic sales | Net sales |
| term:shipments | sell-in, shipment volume | Depletions |

<details><summary>SPARQL</summary>

```sparql
PREFIX bm:   <https://example.org/beer-metrics/ontology#>
PREFIX skos: <http://www.w3.org/2004/02/skos/core#>

SELECT ?term
       (GROUP_CONCAT(DISTINCT ?label; separator=" | ") AS ?matching_labels)
       (GROUP_CONCAT(DISTINCT ?other; separator=" | ") AS ?not_to_confuse_with)
WHERE {
  ?term a bm:GlossaryTerm .
  { ?term skos:prefLabel ?label } UNION { ?term skos:altLabel ?label }
  FILTER(REGEX(?label, "(^|[^a-z])(sales?|sell-|volume)", "i"))
  OPTIONAL { ?term bm:notToConfuseWith/skos:prefLabel ?other }
}
GROUP BY ?term
ORDER BY ?term
```

</details>

### CQ4. Which brand family does SKU06 belong to?

SKU06 is "Modelo Chelada Especial 24 oz can": brand Modelo Chelada, not Modelo Especial. The path goes SKU -> brand -> brand family.

| sku_name | brand | brand_family |
| --- | --- | --- |
| Modelo Chelada Especial 24 oz can | Modelo Chelada | Modelo |

<details><summary>SPARQL</summary>

```sparql
PREFIX bm:   <https://example.org/beer-metrics/ontology#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX sku:  <https://example.org/beer-metrics/sku/>

SELECT ?sku_name ?brand ?brand_family
WHERE {
  sku:SKU06 rdfs:label ?sku_name ;
            bm:ofBrand ?b .
  ?b rdfs:label ?brand ;
     bm:inBrandFamily/rdfs:label ?brand_family .
}
```

</details>

### CQ5. Which metrics can be split by retail channel, and which cannot?

metrics.yaml states the rule for the core metrics, with the reason attached to the statement as an owl:Axiom annotation. A derived metric cannot be split by a dimension that one of its inputs cannot be split by, so the query follows bm:derivedFrom to find the rule it inherits.

| metric | by_retail_channel | reason |
| --- | --- | --- |
| metric:avg_daily_depletions_28d | yes | Every input can be split by retail channel. |
| metric:depletion_growth_yoy | yes | Every input can be split by retail channel. |
| metric:depletion_growth_yoy_sda | yes | Every input can be split by retail channel. |
| metric:depletions_volume | yes | metrics.yaml lists dim_channel as valid. |
| metric:days_of_inventory | no | Inventory sits with the distributor before it is sold into any retail channel. |
| metric:distributor_inventory_ce | no | Inherited from shipments_volume: A shipment goes from Constellation to a distributor, before any retail channel exists. Channel questions are answered with depletions_volume. |
| metric:ship_depletion_gap | no | Inherited from shipments_volume: A shipment goes from Constellation to a distributor, before any retail channel exists. Channel questions are answered with depletions_volume. |
| metric:shipments_volume | no | A shipment goes from Constellation to a distributor, before any retail channel exists. Channel questions are answered with depletions_volume. |

<details><summary>SPARQL</summary>

```sparql
PREFIX bm:   <https://example.org/beer-metrics/ontology#>
PREFIX dim:  <https://example.org/beer-metrics/dimension/>
PREFIX owl:  <http://www.w3.org/2002/07/owl#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

SELECT ?metric ?by_retail_channel ?reason
WHERE {
  ?metric a bm:Metric .
  OPTIONAL {
    ?own owl:annotatedSource ?metric ;
         owl:annotatedProperty bm:notValidFor ;
         owl:annotatedTarget dim:channel ;
         rdfs:comment ?own_reason .
  }
  OPTIONAL {
    ?metric bm:derivedFrom+ ?input .
    ?rule owl:annotatedSource ?input ;
          owl:annotatedProperty bm:notValidFor ;
          owl:annotatedTarget dim:channel ;
          rdfs:comment ?input_reason .
    FILTER NOT EXISTS { ?metric bm:notValidFor dim:channel }
  }
  BIND(IF(BOUND(?own_reason) || BOUND(?input_reason), "no", "yes") AS ?by_retail_channel)
  BIND(COALESCE(
         ?own_reason,
         CONCAT("Inherited from ", STRAFTER(STR(?input), "metric/"), ": ", ?input_reason),
         IF(EXISTS { ?metric bm:validFor dim:channel },
            "metrics.yaml lists dim_channel as valid.",
            "Every input can be split by retail channel.")) AS ?reason)
}
ORDER BY DESC(?by_retail_channel) ?metric
```

</details>

### CQ6. Which glossary terms are still Draft, and who should confirm them?

| term | name | owner |
| --- | --- | --- |
| term:days_of_inventory | Days of inventory | Sales Operations - Distributor Management (assumed role) |
| term:distributor_inventory | Distributor inventory | Sales Operations - Distributor Management (assumed role) |
| term:selling_days | Selling days | Sales Operations (assumed role) |
| term:shipments | Shipments | Beer Finance - FP&A (assumed role) |
| term:sku | SKU | Master Data Management - Product (assumed role) |

<details><summary>SPARQL</summary>

```sparql
PREFIX bm:   <https://example.org/beer-metrics/ontology#>
PREFIX skos: <http://www.w3.org/2004/02/skos/core#>

SELECT ?term ?name ?owner
WHERE {
  ?term a bm:GlossaryTerm ;
        bm:status bm:Draft ;
        skos:prefLabel ?name ;
        bm:owner ?owner .
}
ORDER BY ?term
```

</details>

<!-- competency-results:end -->
