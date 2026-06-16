from __future__ import annotations

from typing import Optional
from pydantic import BaseModel, Field


class ArxivVersion(BaseModel):
    version: str
    created: str


class ArxivAuthorParsed(BaseModel):
    last: str
    first: str
    suffix: str


class ArxivRawRecord(BaseModel):
    """
    Exact schema of one line from arxiv-metadata-oai-snapshot.json.
    Field names mirror the source JSON keys (including the hyphenated ones).
    Nothing is renamed or coerced here — this is the contract at the ingest boundary.
    """

    id: str
    submitter: Optional[str] = None
    authors: str
    title: str
    comments: Optional[str] = None
    journal_ref: Optional[str] = Field(None, alias="journal-ref")
    doi: Optional[str] = None
    report_no: Optional[str] = Field(None, alias="report-no")
    categories: str
    license: Optional[str] = None
    abstract: str
    versions: list[ArxivVersion]
    update_date: str
    authors_parsed: list[ArxivAuthorParsed] = Field(default_factory=list)

    model_config = {"populate_by_name": True}
