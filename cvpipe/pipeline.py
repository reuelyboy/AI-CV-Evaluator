"""Compose extraction, normalisation, segmentation and feature building."""

from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import pdfplumber
import re

from .extract import extract
from .features import build_features
from .normalise import normalise
from .schema import DocumentFeatures, ExtractedDocument, LayoutStats
from .segment import JOB_SECTION_ALIASES, SECTION_ALIASES, segment

EXTRACTOR = f"pdfplumber-{pdfplumber.__version__}"
INVISIBLE_CHAR_WARN_THRESHOLD = 20

CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")

def language_warning(clean_text: str) -> str | None:
    """Two of the five seats run an 8B English-first model; say so when the CV is not English."""
    letters = [ch for ch in clean_text if ch.isalpha()]
    if not letters:
        return None
    share = sum(1 for ch in letters if CJK_RE.match(ch)) / len(letters)
    if share < 0.2:
        return None
    return (f"{share:.0%} of letters are CJK - the local llama3.1:8b seats are not reliable on "
            f"non-English text; treat the council score as low-confidence")


def ingest(path: str | Path, doc_kind: Literal["cv", "job"] = "cv") -> tuple[ExtractedDocument, DocumentFeatures]:
    path = Path(path)
    raw = extract(path)
    clean_text, report = normalise(raw.body_text)
    sections, unknown_headings = segment(clean_text, aliases=JOB_SECTION_ALIASES if doc_kind == "job" else SECTION_ALIASES)

    warnings = list(raw.warnings)
    if report.invisible_chars_removed > INVISIBLE_CHAR_WARN_THRESHOLD:
        warnings.append(
            f"{report.invisible_chars_removed} invisible characters removed "
            f"- possible hidden text or prompt injection"
        )
    if report.unmappable_runs:
        warnings.append(f"{report.unmappable_runs} run(s) of unmappable glyphs replaced with "
                        f"[unreadable] - the font has no unicode map; text is incomplete (OCR needed)")
    if note := language_warning(clean_text):
        warnings.append(note)
    if unknown_headings:
        warnings.append(f"unmatched heading-shaped lines: {unknown_headings!r}")

    doc = ExtractedDocument(
        doc_id=raw.doc_id,
        source_filename=path.name,
        doc_kind=doc_kind,
        extractor=EXTRACTOR,
        extracted_at=datetime.now(timezone.utc),
        page_count=len(raw.pages),
        pages=raw.pages,
        layout=LayoutStats(
            distinct_font_count=raw.distinct_font_count,
            empty_page_count=raw.empty_page_count,
            boilerplate_lines_removed=raw.boilerplate_lines_removed,
            invisible_chars_removed=report.invisible_chars_removed,
            dehyphenation_count=report.dehyphenation_count,
            hidden_chars_removed=raw.hidden_chars_removed,
        ),
        raw_text=raw.raw_text,
        clean_text=clean_text,
        sections=sections,
        warnings=warnings,
        hidden_text=raw.hidden_text,
    )
    return doc, build_features(doc, unknown_headings)
