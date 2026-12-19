""" Deterministic features. Every value here is stable across runs, so any 
criterion these can carry is a criterion that cannot drift."""

import re
from .normalise import word_tokens
from .schema import DocumentFeatures, ExtractedDocument
from .segment import EXPECTED_CV_SECTIONS

MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
YEAR = r"(?:19|20)\d{2}"
RANGE_END = rf"(?:present|current|to date|(?:{MONTH})\.?\s+{YEAR}|{YEAR})"
DATE_RANGE_RE = re.compile(
    rf"(?:\d{{1,2}}\s+)?(?:{MONTH}\.?\s+)?{YEAR}\s*(?:-|to|until|through)\s*"
    rf"(?:\d{{1,2}}\s+)?{RANGE_END}",
    re.I,
)
YEAR_RE = re.compile(rf"\b{YEAR}\b")

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RE = re.compile(r"(?:\+?\d[\d\s()-]{7,}\d)")
SA_ID_RE = re.compile(r"\b\d{6}\s?\d{4}\s?\d{2}\s?\d\b")

#Bullets that cite a measurable outcome rather than a duty.
QUANTIFIED_RE = re.compile(
    r"(?:\d+\s*%|R\s?\d|\$\s?\d|\b\d{2,}\b"
    r"|\b\d+(?:[.,]\d+)?\s*(?:k|m|bn|million|billion|users?|clients?|people|"
    r"projects?|teams?|hours?|days?|years?|reports?)\b)",
    re.I,
)
FIRST_PERSON_RE = re.compile(r"\b(?:I|my|me|myself)\b")

BUZZWORDS = (
    "team player", "hard working", "hardworking", "go-getter", "synergy",
    "dynamic", "passionate", "results-driven", "results driven",
    "detail-oriented", "attention to detail", "self-starter", "self starter",
    "proactive", "think outside the box", "ability to work under pressure",
    "excellent communication", "excellent interpersonal", "fast learner",
    "problem solving", "time management", "work independently",
)

PII_PATTERNS = {
    "email": EMAIL_RE,
    "phone": PHONE_RE,
    "sa_id_number": SA_ID_RE,
    "gender": re.compile(r"\bgender\b\s*[:\-]", re.I),
    "date_of_birth": re.compile(r"\b(?:date of birth|d\.?o\.?b\.?)\b", re.I),
    "marital_status": re.compile(r"\bmarital status\b", re.I),
    "nationality": re.compile(r"\bnationality\b", re.I),
    "drivers_licence": re.compile(r"\bdriver'?s? licen[cs]e\b", re.I),
    "physical_address": re.compile(r"\baddress\b\s*[:\-]", re.I),
    "referee_contacts": re.compile(r"\breferee|\breferences?\b\s*[:\-]?", re.I),
}

def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n", text)
    return [p.strip() for p in parts if len(p.strip()) > 1]

def build_features(doc: ExtractedDocument, unknown_headings: list[str]) -> DocumentFeatures:
    text = doc.clean_text
    words = word_tokens(text)
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    bullets = [ln.strip() for ln in lines if ln.startswith("\u2022")]
    sentences = _sentences(text)
    sentence_lengths = [len(word_tokens(s)) for s in sentences] or [0]

    experience_text = doc.section("experience") or text
    years = sorted({int(y) for y in YEAR_RE.findall(experience_text)})
    earliest, latest = (years[0], years[-1]) if years else (None, None)

    found = sorted({s.canonical for s in doc.sections} - {"header"})
    quantified = [b for b in bullets if QUANTIFIED_RE.search(b)]
    lowered = text.lower()
    buzzwords = sorted({b for b in BUZZWORDS if b in lowered})

    return DocumentFeatures(
        doc_id=doc.doc_id,
        page_count=doc.page_count,
        word_count=len(words),
        unique_word_count=len({w.lower() for w in words}),
        bullet_count=len(bullets),
        bullet_ratio=round(len(bullets) / len(lines), 3) if lines else 0.0,
        avg_sentence_words=round(sum(sentence_lengths) / len(sentence_lengths), 2),
        long_sentence_ratio=round(sum(1 for n in sentence_lengths if n > 30) / len(sentence_lengths), 3),
        sections_found=found,
        sections_missing=[s for s in EXPECTED_CV_SECTIONS if s not in found],
        unknown_headings=unknown_headings,
        has_email=bool(EMAIL_RE.search(text)),
        has_phone=bool(PHONE_RE.search(text)),
        date_range_count=len(DATE_RANGE_RE.findall(experience_text)),
        earliest_year=earliest,
        latest_year=latest,
        career_span_years=(latest - earliest) if earliest and latest else None,
        quantified_bullet_count=len(quantified),
        quantified_bullet_ratio=round(len(quantified) / len(bullets), 3) if bullets else 0.0,
        first_person_count=len(FIRST_PERSON_RE.findall(text)),
        buzzword_count=len(buzzwords),
        buzzwords_found=buzzwords,
        pii_flags=sorted(name for name, rx in PII_PATTERNS.items() if rx.search(text)),
    ) 
