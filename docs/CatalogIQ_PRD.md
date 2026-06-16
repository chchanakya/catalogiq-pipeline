# CatalogIQ — Product Requirements Document

**Version:** 1.0
|| **Status:** Pre-development, design phase complete, ready for schema design + coding
|| **Owners:** Chanakya Challagolla, Shravya Reddy Pannala

---

## 1. Project Summary

CatalogIQ is a portfolio side project demonstrating an **AI-powered data enrichment and evaluation framework** for large-scale, messy "catalog" data — applied here to scientific research paper metadata, but designed to generalize to any domain with millions of inconsistent records (retail product catalogs, job postings, legal documents, medical records, etc.).

The core deliverable is **not** "a pipeline that calls an LLM." It is a framework that:
1. Ingests messy records at scale
2. Uses LLMs to classify, extract structured attributes, and rewrite/standardize content
3. **Automatically evaluates the LLM's output quality** against an independent ground-truth source — without human labeling at scale
4. Profiles its own compute (Spark) and uses an LLM to interpret performance bottlenecks
5. Surfaces all of this — enriched records, eval scores, cost/latency economics, compute health — in a live dashboard

The "rare combination" this project demonstrates: AI-powered data engineering + observability/evaluation rigor + infrastructure-level performance awareness, in one coherent system.

---

## 2. Why This Domain (Research Papers, Not Retail/E-commerce)

### Domain selection history (for context — do not re-litigate)
- Original idea space was retail/e-commerce product catalog enrichment. Rejected as "the most common portfolio project" — not differentiated.
- Considered: job postings (rejected — weak/circular eval ground truth, no authoritative "correct" title normalization), clinical trials (strong but requires healthcare domain credibility to avoid looking naive about eligibility criteria), stocks/financial data (rejected — stock price data is already clean structured time-series; the actual enrichment-shaped problem in finance is SEC filings, which is really "legal documents" in disguise).
- **Landed on: scientific research paper metadata.** Largest public datasets, richest enrichment tasks, cleanest available ground truth for eval, immediately legible to any technical reviewer (ML engineer, data engineer, or PM all understand "200M papers with inconsistent metadata is a hard problem").

### The real-world problem this represents
Any organization managing a large entity catalog — a marketplace, a healthcare drug database, a SaaS directory, a publishing platform — faces the same structural issue: records arrive from many sources/contributors with inconsistent taxonomy, missing structured attributes, and unstructured/low-quality descriptive text. Manual curation doesn't scale past ~50K records. Rule-based ETL breaks on edge cases. CatalogIQ demonstrates the AI-native solution to this class of problem, using research papers as the concrete instance.

---

## 3. Data Sources — Roles, Not Interchangeable

This is the most commonly mis-stated part of the design. Each source plays **one specific role**. Do not substitute or conflate.

### 3.1 ArXiv Metadata Snapshot — PRIMARY INGESTION SOURCE (the "raw, messy" data)
- **Source:** Kaggle, `Cornell-University/arxiv` dataset (official Cornell-hosted, CC0 license, updated monthly)
- **URL:** https://www.kaggle.com/datasets/Cornell-University/arxiv
- **Format:** JSONL — **important gotcha:** file is named `arxiv-metadata-oai-snapshot.json` but is actually one JSON object per line, NOT a single JSON document. Must be read line-by-line.
- **Size:** ~4GB compressed, ~5.22GB decompressed (already downloaded as of this writing), ~2.4M records
- **Fields available:** `id` (arxiv id), `title`, `authors`, `abstract`, `categories` (ArXiv's own opaque taxonomy codes e.g. `cs.LG`, `cs.CL`, `q-bio.NC`), `doi` (present for ~80% of records, null for ~20%, mostly older papers), `journal-ref` (free text, inconsistent), `update_date`, `versions`
- **Why this is the raw input:** categories are opaque internal codes, abstracts range from 2-20 sentences with wildly inconsistent quality, no methodology/study-type tagging exists, no structured background/methods/results/conclusion breakdown exists, author affiliations are not present. This is the genuine "messy catalog data" the LLM enrichment pipeline operates on.
- **Access:** Free Kaggle account, no approval wait. For programmatic access: Kaggle account → Account → API → Create New Token → downloads `kaggle.json` → place at `~/.kaggle/kaggle.json` → `kaggle datasets download Cornell-University/arxiv`.

### 3.2 OpenAlex API — EVAL GROUND TRUTH SIGNAL (NOT an ingestion source, NOT downloaded in bulk)
- **Source:** OpenAlex REST API, free, no authentication required
- **Base URL:** `https://api.openalex.org`
- **Critical mental model:** OpenAlex is **never ingested wholesale**. ArXiv is the driver — you extract DOIs from your ArXiv records, then query OpenAlex *only for those specific DOIs* to retrieve its independently-assigned topic classification. This is functionally a SQL left join where ArXiv is the left table and OpenAlex is a lookup on the right. The full OpenAlex dataset is 463M records / ~330GB compressed — irrelevant to this project; only the API lookups matter.
- **Why it's useful as ground truth:** OpenAlex assigns each work a `primary_topic` with a 4-level hierarchy (domain → field → subfield → topic), each with a confidence `score`, derived from an automated classification system independent of ArXiv's own category codes. This gives an independent "answer key" to score the LLM's domain/topic classification output against.
- **Query patterns:**
  - Single lookup by DOI: `GET /works/https://doi.org/{doi}?select=doi,primary_topic,topics,keywords&mailto={email}`
    - **Gotcha:** no trailing slash after the DOI, or it 404s.
  - **Batch lookup (the actual pattern used in the pipeline):** up to 50 DOIs per call via OR-filter syntax: `GET /works?filter=doi:{doi1}|{doi2}|...|{doi50}&select=doi,primary_topic,topics,keywords&per_page=50&mailto={email}`
  - **Fallback for null-DOI records (~20% of ArXiv):** `POST /text` with `{"title": ..., "abstract": ...}` — OpenAlex's text classifier returns topic tags directly without needing a DOI match.
- **Always use `?select=`** to restrict response fields — full Work objects are large and mostly irrelevant here.
- **Rate limits:** 100K requests/day. Append `mailto={your_email}` to every request to get the dedicated "polite pool" rate limit (not shared with anonymous traffic). No registration required for this — just append the parameter.
- **Volume math (for full corpus, informational — actual run is much smaller, see Section 6):** ~1.92M records with DOIs ÷ 50/batch = ~38K calls = well under daily limit, ~2hrs wall time with politeness delays.
- **Known quirk — domain-level taxonomy mismatch:** OpenAlex's top-level "domain" groups Computer Science under "Physical Sciences," which is counterintuitive and not a meaningful eval signal. **Eval scoring should compare at the `field` and `subfield` level, not `domain` level.** This was discovered via the S2ORC golden-set calibration concept (see 3.3) — even if S2ORC isn't built, this field-level rule should be hardcoded into eval logic from day one.

### 3.3 Semantic Scholar / S2ORC — GOLDEN SET FOR EVAL CALIBRATION (secondary, not on critical path)
- **Source:** Semantic Scholar Graph API
- **Purpose:** A small (~2,000 record) human-verified golden set used to *calibrate the automated eval* (i.e., confirm that scoring against OpenAlex at the field/subfield level is itself a valid methodology, and quantify how often OpenAlex's own labels are wrong/low-confidence).
- **Access gotcha:** Semantic Scholar no longer issues API keys to free email domains (Gmail, etc.) or approves keys for third-party apps. Requires an institutional email — collaborator's BCBS email is the candidate. Without a key, API works at a heavily shared rate limit (1000 req/5min), which is sufficient for a one-time 2K-record golden set build.
- **Status:** Explicitly OUT OF SCOPE for v1 / the $30-40 demo run (see Section 6). Revisit only if extending the project for publication or stronger accuracy claims. The framework should be designed so this can be added later without rework — i.e., the eval layer should treat "golden set comparison" as a pluggable additional check, not a hardcoded dependency.

---

## 4. The Three Enrichment Tasks (LLM Prompts)

Every ingested ArXiv record goes through three distinct LLM tasks. These should likely be three separate prompts/calls (or a single structured-output call producing all three — a design decision to be made at prompt-engineering time, but should be tracked as 3 logically distinct outputs for eval purposes regardless).

| Task | Input | Output | Eval method |
|---|---|---|---|
| **T1: Domain/topic classification** | title, abstract, raw ArXiv `categories` | Human-readable domain, field, subfield (e.g., "Computer Science" / "Artificial Intelligence" / "Natural Language Processing") | Compare against OpenAlex `primary_topic.field` and `.subfield` (NOT `.domain` — see 3.2 quirk) |
| **T2: Methodology/contribution extraction** | title, abstract | `study_type` (empirical / theoretical / survey / meta-analysis / tool-paper etc.), `contribution_type`, list of `methods`/techniques mentioned | No direct OpenAlex equivalent at v1 — score via hallucination check (are extracted methods actually present in the abstract text?) |
| **T3: Structured abstract rewrite** | raw abstract | Rewritten into Background / Methods / Results / Conclusion sections | ROUGE-L against original abstract (sanity check, not "correctness"); hallucination check (does rewrite introduce claims/numbers not in source?) |

### Worked example (from design discussion — use as test case)
Paper: "Attention Is All You Need" (arXiv:1706.03762, DOI: 10.48550/arXiv.1706.03762)
- Raw ArXiv `categories`: `cs.CL cs.LG`
- Expected LLM T1 output: domain=Computer Science, field=Artificial Intelligence, subfield=Natural Language Processing
- OpenAlex `primary_topic` for this paper: field=Computer Science, subfield=Artificial Intelligence, domain=Physical Sciences (the quirky one), score=0.9991
- **Eval verdict logic:** field+subfield match → score ~0.92, domain mismatch ignored per the field-level rule above → PASS

---

## 5. Pipeline Architecture

### 5.1 Stage sequence (SEQUENTIAL, not concurrent — this was explicitly clarified during design)

```
ArXiv ingest (Spark partition job, partition by category)
    ↓
LLM enrichment batch (PySpark + Anthropic API, T1/T2/T3 above)
    → writes to STAGING zone (GCS), NOT the final enriched table yet
    ↓
LangGraph eval stage (separate batch run, triggered after Stage 1 completes via Airflow sensor)
    → for records with DOI: batch query OpenAlex (50/call), join, score T1
    → for records without DOI: OpenAlex /text fallback
    → hallucination checks for T2/T3
    → LangGraph conditional routing: pass → promote to enriched Delta table
                                       fail/low-confidence → review queue with failure reason
    ↓
Airflow marks DAG complete → Streamlit dashboard reads from BigQuery (eval metrics) + Delta (enriched records)
```

**Why sequential and not per-record interleaved:** running OpenAlex eval per-record during enrichment would double latency and couple two independent concerns. Batch separation means eval is independently re-runnable (e.g., against a future golden set) without re-running the LLM enrichment.

### 5.2 Sparklens plug-in module (independent of the above, attaches to the Spark jobs)
- Sparklens attaches via `spark.extraListeners` to the enrichment Spark job
- Generates a JSON profile after each run (executor utilization, stage timings, etc.)
- A second LLM call (Anthropic API) interprets the Sparklens JSON output in plain language — e.g., "executor utilization was 34%, likely cause X, recommended fix Y"
- Recommendations logged to a `profiler_results` table (BigQuery)
- This is explicitly a **plug-in module** — the enrichment pipeline must work and be demoable without it; it's an additive observability layer

### 5.3 Storage / orchestration choices and rationale
- **Delta table (GCS)** for enriched output — chosen over plain Parquet because LLM output schemas will drift as prompts are iterated; Delta gives schema evolution + ACID without rewriting partitions
- **BigQuery** for eval metrics, cost/latency tracking, profiler results — chosen because the dashboard needs SQL-aggregatable time-series (e.g., hallucination rate trend, cost-per-record by category)
- **Airflow** for orchestration — daily DAG: ingest → enrich → eval → profile
- **Streamlit** for the dashboard — reads from BigQuery + Delta, shows before/after record pairs, eval score distributions, cost/latency, Sparklens recommendations

---

## 6. Scale & Cost — THE MOST IMPORTANT CONSTRAINT

**Hard budget ceiling: $30-40 USD total for LLM API costs. This is non-negotiable and must shape every design decision.**

### Cost math (Claude Haiku, ~$1/$5 per M input/output tokens)
- Estimated ~1,500 input tokens + ~900 output tokens per record across the 3 enrichment tasks
- ≈ $0.006/record without prompt caching
- Full ArXiv corpus (2.4M records) ≈ $14,400 — NOT HAPPENING
- 1M records ≈ $6,000 — NOT HAPPENING
- 100K records ≈ $600 — too much
- **Target: ~10,000 records ≈ $35-40 (assuming prompt caching reduces effective cost by 70-90% on the static portions of prompts)**

### What this means for design:
1. **Prompt caching must be designed in from the start**, not added later. Any static system-prompt content (taxonomy definitions, instructions, few-shot examples) should be structured as cacheable prefix content across all 3 tasks and across records.
2. **Development/iteration phase:** use a tiny sample (e.g., 100-1,000 records, a few dollars) for prompt engineering and debugging.
3. **Showcase run:** ~10,000 records (~$35-40) is the target for the actual demo dataset that populates the dashboard.
4. **The framework must be presented as scale-capable but demoed at smaller scale**, with documented extrapolation: "at 10K records this cost $X and took Y minutes; at 1M records this would cost ~$6,000 and ~Z hours; here's the cost-per-record economics breakdown by task." This extrapolation IS one of the deliverables — it demonstrates cost-engineering judgment, which is itself a portfolio signal.
5. **Model choice:** Claude Haiku for the bulk enrichment tasks (cost-driven). A more capable model could be considered for the (small, one-time) golden set / S2ORC work if that's ever built, since quality matters more than throughput there — but this is out of scope for v1.

---

## 7. Scope Boundaries (v1 / Demo)

### IN SCOPE
- ArXiv ingestion (subset, ~10K records)
- 3-task LLM enrichment pipeline (T1/T2/T3) with prompt caching
- LangGraph eval stage using OpenAlex (DOI batch lookup + /text fallback for null-DOI records)
- Field/subfield-level scoring (NOT domain-level, per the OpenAlex quirk)
- Hallucination checks for T2/T3
- Pass/fail routing to enriched Delta table vs. review queue
- Cost/latency/accuracy metrics → BigQuery
- Streamlit dashboard: before/after record viewer, eval metric distributions, cost economics, scale extrapolation
- Sparklens plug-in module + LLM interpretation of profiler output
- Airflow DAG tying it together

### OUT OF SCOPE (v1)
- S2ORC golden set construction (institutional API key dependency, secondary calibration purpose only)
- Full ArXiv corpus run (2.4M records) — cost-prohibitive, addressed via extrapolation instead
- OpenAlex S3 bulk snapshot (only API-based DOI lookups are used)
- Cross-domain stretch goal (Open Food Facts or other domains) — was floated as a "stretch" idea early on; not committed

---

## 8. Open Decisions / Not Yet Finalized
- Exact prompt structure for T1/T2/T3 (single structured-output call vs. 3 separate calls) — affects caching strategy and cost math, should be decided during prompt-engineering/schema phase
- Exact schema for raw/staging/enriched/eval tables — this is the agreed **next step** after this PRD
- Exact LangGraph graph structure for the eval stage (node-by-node design)
- Whether Airflow runs locally (e.g., via Docker/Astro) or against a cloud environment — affects how "real org" the demo framing can be
- Sparklens setup specifics (local Spark cluster config) — not yet investigated in detail

---

## 9. Immediate Next Steps (in order)
1. Consolidate solution architecture diagram (most components already drafted in design conversation)
2. Schema design: raw ArXiv record shape (already known), staging/enriched record shape (post-LLM, includes T1/T2/T3 outputs + metadata like model used, token counts, latency), eval results table shape (BigQuery — scores, pass/fail, flags, OpenAlex comparison data)
3. Sequence/data flow diagram incorporating batch sizes and the OpenAlex query mechanism (ArXiv-driven DOI extraction → batch lookup → join, as already validated via test scripts)
4. Prompt design for T1/T2/T3 with caching strategy
5. Begin coding: enrichment core (PySpark + Anthropic API) against the ~1K dev sample
6. LangGraph eval stage
7. Airflow DAG wiring
8. Sparklens module
9. Streamlit dashboard
10. Showcase run (~10K records, ~$35-40)

---

## 10. Key Terminology / Naming
- **CatalogIQ** — project name
- **Staging zone** — where LLM-enriched-but-not-yet-evaluated records land
- **Enriched (Delta) table** — final table for records that PASS eval
- **Review queue** — records that FAIL eval, with failure reason attached
- **Golden set** — the (out-of-scope-for-v1) S2ORC-derived human-verified eval calibration set
- **Polite pool** — OpenAlex's dedicated rate-limit tier, accessed via `mailto=` param, no registration needed
