from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# T1 — Domain / topic classification
# ---------------------------------------------------------------------------

class T1Output(BaseModel):
    domain: str
    field: str
    subfield: str
    confidence: float = Field(ge=0.0, le=1.0)


# ---------------------------------------------------------------------------
# T2 — Methodology / contribution extraction
# ---------------------------------------------------------------------------

StudyType = Literal[
    "empirical",
    "theoretical",
    "survey",
    "meta-analysis",
    "tool-paper",
    "position-paper",
    "other",
]

ContributionType = Literal[
    "algorithm",
    "dataset",
    "framework",
    "benchmark",
    "analysis",
    "application",
    "other",
]


class T2Output(BaseModel):
    study_type: StudyType
    contribution_type: ContributionType
    methods: list[str] = Field(description="Techniques/methods mentioned in the abstract")


# ---------------------------------------------------------------------------
# T3 — Structured abstract rewrite
# ---------------------------------------------------------------------------

class T3Output(BaseModel):
    background: str
    methods: str
    results: str
    conclusion: str


# ---------------------------------------------------------------------------
# Enrichment metadata (per-record cost + latency tracking)
# ---------------------------------------------------------------------------

class EnrichmentMeta(BaseModel):
    model: str
    input_tokens: int
    output_tokens: int
    cached_tokens: int
    latency_ms: int
    enriched_at: datetime


# ---------------------------------------------------------------------------
# Staging record — written immediately after LLM enrichment, before eval
# ---------------------------------------------------------------------------

class StagingRecord(BaseModel):
    """
    Lives in the staging zone (local Delta or GCS staging prefix).
    Contains raw ArXiv fields needed downstream + all three LLM outputs + cost metadata.
    NOT promoted to the enriched table until it passes eval.
    """

    # --- identity ---
    arxiv_id: str
    doi: Optional[str] = None

    # --- raw fields passed through (subset needed for eval + dashboard) ---
    title: str
    abstract: str
    categories: str
    authors: str
    update_date: str

    # --- LLM outputs ---
    t1: T1Output
    t2: T2Output
    t3: T3Output

    # --- cost / observability ---
    meta: EnrichmentMeta
