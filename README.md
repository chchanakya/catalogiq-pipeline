# catalogiq-pipeline

Batch data pipeline for **CatalogIQ** — an AI-powered data enrichment and evaluation framework applied to scientific research paper metadata.

> **New here?** Start with the [Product Requirements Document](docs/CatalogIQ_PRD.md) — it explains the problem this project solves, why each design decision was made, and the full scope of what's being built.

Part of a 3-repo split:
| Repo | Purpose |
|---|---|
| **catalogiq-pipeline** (this repo) | Ingest · Enrich · Eval · Orchestration · Profiling |
| [catalogiq-dashboard](../catalogiq-dashboard) | Streamlit dashboard |
| [catalogiq-infra](../catalogiq-infra) | Docker, Nebius cloud IaC |

---

## What it does

```
ArXiv JSONL snapshot (2.4M papers)
    ↓  ingest/           Spark reads + validates → raw Delta table (partitioned by category)
    ↓  enrich/           PySpark + Claude Haiku → T1/T2/T3 enrichment → staging Delta table
    ↓  eval/             LangGraph + OpenAlex API → quality scoring → pass/fail routing
    ↓
Enriched Delta table (passed)      Review queue (failed, with reasons)
    ↓
catalogiq-dashboard reads both + eval metrics for live dashboard
```

### The three enrichment tasks

| Task | Input | Output |
|---|---|---|
| **T1** Domain classification | title, abstract, raw ArXiv categories | `domain` / `field` / `subfield` (e.g. Computer Science / AI / NLP) |
| **T2** Methodology extraction | title, abstract | `study_type`, `contribution_type`, `methods[]` |
| **T3** Abstract rewrite | raw abstract | Structured Background / Methods / Results / Conclusion |

### Eval methodology
- **T1** scored against OpenAlex `primary_topic` at `field` + `subfield` level (domain level excluded — see [known quirks](#known-quirks))
- **T2** hallucination check: extracted methods verified against source abstract text
- **T3** ROUGE-L sanity check + hallucination check (no introduced claims)
- Records that pass all three → **enriched Delta table**
- Records that fail → **review queue** with failure reasons attached

---

## Repo layout

```
ingest/           ArXiv JSONL reader, Spark ingest job, raw schema
enrich/           PySpark enrichment job, Anthropic API client, T1/T2/T3 prompts
eval/             LangGraph eval graph, OpenAlex client, scoring, routing
orchestration/    Airflow DAGs and sensors
profiler/         Sparklens listener, LLM-interpreted profiler output
tests/            Unit + integration tests
docs/             PRD, architecture diagrams, data flow diagrams
```

---

## Quickstart

### Prerequisites
- Python 3.11+ (managed via `uv`)
- Java 17 (`brew install openjdk@17` on macOS)
- `JAVA_HOME` set to JDK 17 path

```bash
# macOS — add to ~/.zshrc
export JAVA_HOME=/opt/homebrew/opt/openjdk@17
export PATH="$JAVA_HOME/bin:$PATH"
```

### Setup

```bash
# Clone and enter repo
git clone <repo-url>
cd catalogiq-pipeline

# Create venv with Python 3.11 and install dependencies
uv venv --python 3.11
uv pip install -e ".[dev]"

# Copy env template and add your API key
cp .env.example .env
# edit .env and set ANTHROPIC_API_KEY
```

### Run the ingest job

```bash
# Dev run — 1000 records, fast iteration
python -m ingest.job \
  --input /path/to/arxiv-metadata-oai-snapshot.json \
  --output data/raw \
  --sample 1000

# Full showcase run — ~10K records
python -m ingest.job \
  --input /path/to/arxiv-metadata-oai-snapshot.json \
  --output data/raw \
  --sample 10000
```

Output: partitioned raw Delta table at `data/raw/`, partitioned by `primary_category`.

---

## Cost model

| Run type | Records | Est. LLM cost |
|---|---|---|
| Dev / iteration | 100–1K | < $1 |
| Showcase | ~10K | ~$35–40 |
| Full corpus (not run) | 2.4M | ~$14,400 |

Cost math: Claude Haiku at ~$1/$5 per M input/output tokens, ~1,500 input + ~900 output tokens per record across T1/T2/T3. Prompt caching reduces effective cost 70–90% on static prefix content.

Scale extrapolation (10K → 1M → 2.4M) is a first-class deliverable, documented in the dashboard.

---

## Known quirks

**OpenAlex domain taxonomy:** OpenAlex classifies Computer Science under domain "Physical Sciences" — this is a known quirk in their taxonomy and is not a meaningful signal. All T1 eval scoring is done at `field` and `subfield` level only. Domain-level comparison is intentionally excluded from scoring logic.

**ArXiv JSONL format:** The snapshot file (`arxiv-metadata-oai-snapshot.json`) is one JSON object per line — it is NOT a valid JSON array despite the `.json` extension. Spark's `spark.read.json()` handles this correctly.

**DOI coverage:** ~20% of ArXiv records have no DOI (mostly older papers). These are handled via OpenAlex's `POST /text` fallback (title + abstract → topic classification).

---

## Data sources

| Source | Role | Access |
|---|---|---|
| [ArXiv (Kaggle)](https://www.kaggle.com/datasets/Cornell-University/arxiv) | Primary ingestion — the "raw, messy" data | Free Kaggle account |
| [OpenAlex API](https://api.openalex.org) | Eval ground truth — independent topic classification | Free, no auth. Append `mailto=` for polite pool |
| Semantic Scholar / S2ORC | Golden set calibration | Out of scope for v1 |

---

## Architecture decisions

See [`docs/CatalogIQ_PRD.md`](docs/CatalogIQ_PRD.md) for the full product and design rationale. See `CLAUDE.md` for the condensed set of constraints used during development. Key decisions:

- **Sequential pipeline stages** — ingest → enrich (staging) → eval → Delta/queue. Never interleaved. Keeps eval independently re-runnable.
- **Prompt caching from day one** — static system prompt structured as cacheable prefix across all records and tasks. Required to hit the $40 budget.
- **OpenAlex is lookup-only** — ArXiv drives DOI extraction → batch query 50 DOIs/call. Never bulk-ingested.
- **Local-first dev** — local Spark, local Delta, DuckDB for metrics. Migrate to Nebius cloud when logic is proven.
- **Sparklens is a plug-in** — pipeline is fully demoable without it; it's an additive observability layer.

---

## Owners

- Chanakya Challagolla
- Shravya Reddy Pannala
