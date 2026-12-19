""" Output contract for the ingestion pipeline and the AI Council.

This module is the integration boundary for the whole project.
"""

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

SCHEMA_VERSION = "0.1.1"

class Criterion(str, Enum):
    ROLE_RELEVANCE = "role_relevance"
    IMPACT_EVIDENCE = "impact_evidence"
    SKILLS_MATCH = "skills_match"
    STRUCTURE = "structure"
    LANGUAGE = "language"
    COMPLETENESS = "completeness"
    RED_FLAGS = "red_flags"

#ingestion
class PageInfo(BaseModel):
    page_number: int
    width: float
    height: float
    char_count: int

class LayoutStats(BaseModel):
    distinct_font_count: int
    empty_page_count: int
    boilerplate_lines_removed: int
    invisible_chars_removed: int
    dehyphenation_count: int
    hidden_chars_removed: int=0

class DocumentSection(BaseModel):
    canonical: str
    heading: str
    text: str

class HiddenText(BaseModel):
    """Text a human reader cannot see: white-on-white, tiny, or off-page.
    Stripped before evaluation, kept here so the red pen can box it."""

    page_number: int
    x0: float
    top: float
    x1: float
    bottom: float
    reason: str
    text: str

class ExtractedDocument(BaseModel):
    schema_version: str = SCHEMA_VERSION
    doc_id: str
    source_filename: str
    doc_kind: Literal["cv", "job"]
    extractor: str
    extracted_at: datetime
    page_count: int
    pages: list[PageInfo]
    layout: LayoutStats
    raw_text: str
    clean_text: str
    sections: list[DocumentSection]
    warnings: list[str] = Field(default_factory=list)
    hidden_text: list[HiddenText] = Field(default_factory=list)

    def section(self, canonical: str) -> str:
        return "\n".join(s.text for s in self.sections if s.canonical == canonical)

class DocumentFeatures(BaseModel):
    """Scored with zero LLM involvement, so zero run-to-run variance."""

    doc_id: str
    page_count: int
    word_count: int
    unique_word_count: int
    bullet_count: int
    bullet_ratio: float
    avg_sentence_words: float
    long_sentence_ratio: float
    sections_found: list[str]
    sections_missing: list[str]
    unknown_headings: list[str]
    has_email: bool
    has_phone: bool
    date_range_count: int
    earliest_year: int | None
    latest_year: int | None
    career_span_years: int | None
    quantified_bullet_count: int
    quantified_bullet_ratio: float
    first_person_count: int
    buzzword_count: int
    buzzwords_found: list[str]
    pii_flags: list[str]

# coucil
class CriterionScore(BaseModel):
    criterion: Criterion
    score: int = Field(ge=1, le=5)
    justification: str
    evidence_quote: str |None = None # verbatim from CV

class MemberVerdict(BaseModel):
    member_id: str
    member_version: str
    provider: str
    model_id: str
    rubric_version: str
    scores: list[CriterionScore] = Field(default_factory=list)
    overall_comment: str = ""
    abstained: bool = False
    abstain_reason: str | None = None
    latency_ms: int | None = None

class CouncilVerdict(BaseModel):
    schema_version: str = SCHEMA_VERSION
    doc_id: str
    job_id: str | None = None
    council_version: str
    score_out_of_10: float = Field(ge=0, le=10)
    criterion_scores: dict[str, float]
    dispersion: float
    criterion_dispersion: dict[str, float]
    confidence: Literal["high", "medium", "low"]
    members: list[MemberVerdict]
    abstained_count: int = 0
    cache_hit: bool = False
    evaluated_at: datetime