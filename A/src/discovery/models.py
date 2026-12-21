from __future__ import annotations
from datetime import date
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = "1.0.0"

class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: str = SCHEMA_VERSION
    run_id: str

class Spec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slug: str
    scholar_name: str
    english_name: str
    institution: str = "Shanghai Jiao Tong University"
    homepage: str
    anchor_titles: list[str]
    as_of: date
    from_year: int = 1900
    recent_since: int = 2022
    representatives: int = Field(default=2, ge=1, le=10)
    candidates_per_work: int = Field(default=30, ge=1, le=300)
    seed: int = 42
    candidate_strategy: Literal["stratified", "influence"] = "stratified"
    exclude_self_citations: bool = True
    require_homepage_listing: bool = True
    max_author_works: int = Field(default=500, ge=1)
    max_citing_scan: int = Field(default=300, ge=1)
    max_requests: int = Field(default=80, ge=1)
    max_seconds: int = Field(default=600, ge=1)
    provider: Literal["s2", "openalex", "auto"] = "auto"
    # Scope is explicit; do not call an unconstrained popularity ranking representative quality.
    topic_patterns: dict[str, list[str]] = Field(default_factory=dict)

class Provenance(BaseModel):
    source: str
    url: str
    retrieved_at: str
    sha256: str
    cache_key: str
    retrieval_mode: Literal["online", "cache"]

class AuthorRecord(Record):
    author_id: str
    name: str
    provider: str
    provider_id: str
    homepage: str | None = None
    affiliations: list[str] = Field(default_factory=list)
    external_ids: dict = Field(default_factory=dict)
    match_status: Literal["verified", "rejected", "needs_review"]
    match_reasons: list[str]
    provenance: list[Provenance]

class WorkRecord(Record):
    work_id: str
    title: str
    year: int | None
    publication_date: str | None = None
    external_ids: dict[str, str] = Field(default_factory=dict)
    authors: list[dict] = Field(default_factory=list)
    citation_count: int | None = None
    source: str
    source_id: str
    url: str | None = None
    fulltext_urls: list[str] = Field(default_factory=list)
    versions: list[dict] = Field(default_factory=list)
    topics: list[str] = Field(default_factory=list)
    homepage_listed: bool = False
    authorship_status: str = "provider_asserted"
    provenance: list[Provenance]

class CitationCandidate(Record):
    candidate_id: str
    target_work_id: str
    citing_work_id: str
    source_edge: dict
    selection_reason: list[str]
    self_citation: bool | None
    self_citation_basis: str
    chronology_status: str
    dedup_group: str
    verification_status: str = "graph_edge_only_body_unchecked"

class DecisionEvent(Record):
    event_id: str
    timestamp: str
    action: str
    observation: dict
    reason: str
    result: dict

class Handoff(BaseModel):
    schema_version: str = SCHEMA_VERSION
    run_id: str
    authors: list[AuthorRecord]
    representatives: list[WorkRecord]
    citing_works: list[WorkRecord]
    candidates: list[CitationCandidate]

    @model_validator(mode="after")
    def references_are_valid(self):
        reps = {x.work_id for x in self.representatives}
        works = {x.work_id for x in self.citing_works}
        pairs = set()
        for c in self.candidates:
            if c.target_work_id not in reps or c.citing_work_id not in works:
                raise ValueError("Dangling work ID in candidate")
            pair = (c.target_work_id, c.citing_work_id)
            if pair in pairs:
                raise ValueError("Duplicate independent citation edge")
            pairs.add(pair)
        return self
