# CatalogIQ Pipeline — Claude Context

## What this repo is
Batch data pipeline for CatalogIQ: ingests ArXiv research paper metadata, enriches it with
three LLM tasks (T1/T2/T3), evaluates output quality against OpenAlex as ground truth,
and profiles Spark compute performance. Part of a 3-repo split:
- **catalogiq-pipeline** (this repo) — all batch processing
- **catalogiq-dashboard** — Streamlit UI
- **catalogiq-infra** — Docker, Nebius/cloud IaC

## Repo layout
```
ingest/        ArXiv JSONL reader, Spark ingest job, partition-by-category logic
enrich/        PySpark enrichment job, Anthropic API client, T1/T2/T3 prompt templates
eval/          LangGraph eval graph, OpenAlex client, scoring, hallucination checks, routing
orchestration/ Airflow DAGs and sensors
profiler/      Sparklens listener config, LLM-interpreted profiler output
tests/         Unit + integration tests per module
docs/          Architecture diagrams, schema definitions
```

## Critical design rules (do not violate)

### Data flow (SEQUENTIAL — never concurrent across stages)
ArXiv ingest → LLM enrichment (writes to STAGING) → LangGraph eval → Delta table (pass) or review queue (fail)

### The three enrichment tasks
- **T1** — Domain/topic classification: title + abstract + raw arxiv categories → human-readable domain/field/subfield
- **T2** — Methodology extraction: title + abstract → study_type, contribution_type, methods list
- **T3** — Abstract rewrite: raw abstract → Background/Methods/Results/Conclusion sections

### Eval scoring rules
- T1 scored against OpenAlex `primary_topic` at **field + subfield level ONLY** — never domain level
  (OpenAlex puts CS under "Physical Sciences" at domain level — this is a known quirk, ignore it)
- T2 scored via hallucination check: are extracted methods present in the source abstract?
- T3 scored via ROUGE-L (sanity) + hallucination check (no introduced claims/numbers)

### OpenAlex access pattern
- ArXiv is the LEFT TABLE DRIVER. Never bulk-ingest OpenAlex.
- Extract DOIs from ArXiv records → batch query OpenAlex (50 DOIs per call via OR-filter)
- Null-DOI records (~20% of ArXiv): use OpenAlex POST /text fallback with title + abstract
- Always append `mailto=ch.chanakya96@gmail.com` to every OpenAlex request (polite pool)
- Always use `?select=doi,primary_topic,topics,keywords` to restrict response size

### Cost / model constraints
- Hard budget: $30–40 USD total LLM cost for the showcase run (~10K records)
- Model: Claude Haiku for all bulk enrichment (cheapest capable model)
- Prompt caching MUST be designed in: static system-prompt content (taxonomy defs, instructions,
  few-shot examples) structured as cacheable prefix, shared across T1/T2/T3 and across records
- Dev/iteration sample: 100–1K records. Showcase run: ~10K records.

### Storage (local-first, cloud later)
- Local dev: local Delta tables + DuckDB for metrics
- Cloud target: Nebius object storage for Delta, BigQuery or equivalent for metrics
- Staging zone: enriched-but-not-evaluated records land here first
- Enriched Delta table: records that PASS eval
- Review queue: records that FAIL eval, failure reason attached

### Sparklens profiler
- Attaches via `spark.extraListeners` — plug-in, not core pipeline
- Pipeline must be demoable without it
- Outputs JSON → second LLM call interprets bottlenecks in plain language

## Key external APIs
- **Anthropic API** — enrichment (T1/T2/T3), Sparklens interpretation
- **OpenAlex API** — `https://api.openalex.org` — eval ground truth, no auth needed

## Data source
- ArXiv JSONL snapshot from Kaggle (`Cornell-University/arxiv`)
- File: `arxiv-metadata-oai-snapshot.json` — one JSON object per line (NOT a JSON array)
- ~2.4M records total; we run ~10K for showcase

## Out of scope (v1)
- S2ORC / Semantic Scholar golden set (needs institutional email, secondary calibration only)
- Full 2.4M record run
- OpenAlex S3 bulk snapshot
