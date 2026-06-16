from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# OpenAlex lookup result (what we get back from the API per record)
# ---------------------------------------------------------------------------

class OpenAlexTopic(BaseModel):
    id: str
    display_name: str
    score: float = Field(ge=0.0, le=1.0)


class OpenAlexTopicHierarchy(BaseModel):
    domain: Optional[OpenAlexTopic] = None
    field: Optional[OpenAlexTopic] = None
    subfield: Optional[OpenAlexTopic] = None
    topic: Optional[OpenAlexTopic] = None


class OpenAlexLookupResult(BaseModel):
    doi: Optional[str] = None
    primary_topic: Optional[OpenAlexTopicHierarchy] = None
    lookup_method: Literal["doi_batch", "text_fallback", "not_found"]


# ---------------------------------------------------------------------------
# T1 eval — topic classification scoring
# ---------------------------------------------------------------------------

class T1EvalResult(BaseModel):
    field_match: bool
    subfield_match: bool
    # Combined score: 0.6 * field_match + 0.4 * subfield_match (calibrated, not exact)
    score: float = Field(ge=0.0, le=1.0)
    openalex_field: Optional[str] = None
    openalex_subfield: Optional[str] = None
    openalex_confidence: Optional[float] = None
    # NOTE: domain-level comparison intentionally omitted — OpenAlex places CS
    # under "Physical Sciences" at domain level, making it a meaningless signal.


# ---------------------------------------------------------------------------
# T2 eval — hallucination check on methodology extraction
# ---------------------------------------------------------------------------

class T2EvalResult(BaseModel):
    methods_grounded: bool
    ungrounded_methods: list[str] = Field(
        default_factory=list,
        description="Methods the LLM claimed that are not found in the source abstract",
    )
    score: float = Field(ge=0.0, le=1.0)


# ---------------------------------------------------------------------------
# T3 eval — structured abstract rewrite checks
# ---------------------------------------------------------------------------

class T3EvalResult(BaseModel):
    rouge_l: float = Field(ge=0.0, le=1.0, description="ROUGE-L vs original abstract (sanity)")
    hallucination_free: bool
    introduced_claims: list[str] = Field(
        default_factory=list,
        description="Claims or numbers in rewrite not present in source abstract",
    )
    score: float = Field(ge=0.0, le=1.0)


# ---------------------------------------------------------------------------
# Routing decision
# ---------------------------------------------------------------------------

EvalVerdict = Literal["pass", "fail"]

PASS_THRESHOLD_T1 = 0.6
PASS_THRESHOLD_T2 = 0.8
PASS_THRESHOLD_T3 = 0.7


# ---------------------------------------------------------------------------
# Eval result record — written to BigQuery metrics table
# ---------------------------------------------------------------------------

class EvalRecord(BaseModel):
    """
    One row per evaluated record. Written to the eval metrics table (BigQuery/DuckDB).
    The `verdict` field drives routing: pass → enriched Delta table, fail → review queue.
    """

    arxiv_id: str
    doi: Optional[str] = None

    # per-task scores
    t1: T1EvalResult
    t2: T2EvalResult
    t3: T3EvalResult

    # overall
    verdict: EvalVerdict
    failure_reasons: list[str] = Field(
        default_factory=list,
        description="Human-readable reasons if verdict is fail",
    )

    openalex_lookup: OpenAlexLookupResult
    evaluated_at: datetime


# ---------------------------------------------------------------------------
# Enriched record — promoted to Delta table only on verdict == "pass"
# ---------------------------------------------------------------------------

class EnrichedRecord(BaseModel):
    """
    Final record shape in the enriched Delta table.
    Combines the StagingRecord fields with eval scores for dashboard queries.
    """

    # identity
    arxiv_id: str
    doi: Optional[str] = None

    # raw passthrough
    title: str
    abstract: str
    categories: str
    authors: str
    update_date: str

    # enriched outputs (from StagingRecord)
    t1_domain: str
    t1_field: str
    t1_subfield: str
    t1_confidence: float

    t2_study_type: str
    t2_contribution_type: str
    t2_methods: list[str]

    t3_background: str
    t3_methods: str
    t3_results: str
    t3_conclusion: str

    # eval scores (denormalized for dashboard query convenience)
    eval_t1_score: float
    eval_t2_score: float
    eval_t3_score: float

    # cost metadata
    model: str
    input_tokens: int
    output_tokens: int
    cached_tokens: int
    latency_ms: int

    enriched_at: datetime
    evaluated_at: datetime
