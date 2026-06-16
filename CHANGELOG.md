# Changelog

All notable changes to `catalogiq-pipeline` are documented here.
Format: `[version] — date — author — description`

---

## [0.1.0] — 2026-06-16 — Chanakya Challagolla

### Added
- Repository scaffold: `ingest/`, `enrich/`, `eval/`, `orchestration/`, `profiler/`, `tests/`, `docs/`
- `docs/CatalogIQ_PRD.md` — full product requirements document covering problem statement, data sources, enrichment tasks, pipeline architecture, cost model, and scope boundaries
- `pyproject.toml` with full dependency list (PySpark 3.5.3, Delta 3.2.1, Anthropic SDK, LangGraph, Pydantic v2, Airflow 2.9, etc.)
- `.gitignore` covering Python artifacts, data files, Spark/Delta runtime files, secrets
- `CLAUDE.md` — design rules and constraints for AI-assisted development sessions
- `context.md` — session resumption file tracking environment, decisions, and open work
- `ingest/schemas.py` — `ArxivRawRecord` Pydantic model mirroring the ArXiv JSONL source schema
- `enrich/schemas.py` — `T1Output`, `T2Output`, `T3Output`, `EnrichmentMeta`, `StagingRecord` models
- `eval/schemas.py` — `OpenAlexLookupResult`, `T1/T2/T3EvalResult`, `EvalRecord`, `EnrichedRecord` models; pass thresholds as module constants
- `ingest/reader.py` — `get_spark()` with Delta Lake config and Python version fix; `read_arxiv_jsonl()` with efficient sampling
- `ingest/job.py` — CLI ingest job: reads ArXiv JSONL → validates → partitions by category → writes raw Delta table

### Fixed
- Spark worker Python version mismatch (system 3.9 vs venv 3.11): resolved by setting `PYSPARK_PYTHON=sys.executable` in `get_spark()`
- ArXiv JSONL sampling via RDD path triggered Python workers (same mismatch): replaced with pure-Python temp file extraction

### Verified
- Smoke test: PySpark + Delta Lake read/write end-to-end
- Ingest job: 1000-record sample run → `records=1000, elapsed=6.3s`
- Delta table partitioned correctly by `primary_category` (first ArXiv category code)
- `doi` null for ~10% of sample records (expected ~20% in full corpus)
