"""Put the council's evidence quotes back on the CV."""

import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber
import pymupdf

from .extract import X_TOLERANCE_RATIO, find_hidden_chars
from .schema import CouncilVerdict, HiddenText

# Severity colours (RGB 0-1): red, orange, yellow, then green for praise
COLOURS = {1: (0.95, 0.35, 0.35), 2: (0.95, 0.55, 0.30), 3: (0.98, 0.80, 0.20), 4: (0.60, 0.85, 0.50), 5: (0.55, 0.80, 0.55)}
SECURITY_COLOUR = (0.75, 0.30, 0.85)

def squash(text:str) -> str:
    """Lowercase alphanumerics only, the tolerant form both sides are compared in."""
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKC", text).lower())

@dataclass
class PageIndex:
    page_no: int
    words: list[dict]
    flat: str
    owner: list[int]


@dataclass
class Span:
    page_no: int
    word_ids: tuple[int, ...]
    words: list[dict]

    def rects(self) -> list[tuple[float, float, float, float]]:
        """One rectangle per text line the span crosses."""
        lines: dict[int, list[dict]] = {}
        for w in self.words:
            lines.setdefault(round(w["top"]), []).append(w)
        return [(min(w["x0"] for w in ws), min(w["top"] for w in ws), max(w["x1"] for w in ws), max(w["bottom"] for w in ws))
                for ws in lines.values()]

def index_words(page_no: int, words: list[dict]) -> PageIndex:
    flat, owner = [], []
    for i, w in enumerate(words):
        s = squash(w["text"])
        flat.append(s)
        owner.extend([i] * len(s))
    return PageIndex(page_no, words, "".join(flat), owner)

def visible_words(page) -> list[dict]:
    """The words the judges saw. Concealed characters are dropped before word grouping; otherwise
    tiny hidden text sharing a line band with real text splices into the quotes."""
    hidden_ids = {id(c) for _, c in find_hidden_chars(page)}
    if hidden_ids:
        page = page.filter(lambda o: o.get("object_type") != "char" or id(o) not in hidden_ids)
    return page.extract_words(x_tolerance_ratio=X_TOLERANCE_RATIO)

def build_index(pdf_path: str | Path) -> list[PageIndex]:
    with pdfplumber.open(pdf_path) as pdf:
        return [index_words(n, visible_words(page)) for n, page in enumerate(pdf.pages)]

def locate(index: list[PageIndex], quote: str) -> Span | None:
    q = squash(quote)
    if len(q) < 4:
        return None
    for page in index:
        pos = page.flat.find(q)
        if pos < 0:
            continue
        ids = tuple(sorted(set(page.owner[pos:pos +len(q)])))
        return Span(page.page_no, ids, [page.words[i] for i in ids])
    return None

@dataclass
class AnnotationReport:
    placed: int = 0
    unlocated: list[str] = field(default_factory=list)
    annotations: list[dict] = field(default_factory=list)

def annotate_pdf(pdf_path: str | Path, verdict: CouncilVerdict, out_path: str | Path, max_score: int = 3, hidden: list[HiddenText] | None= None) -> AnnotationReport:
    """Write an annotated copy of the PDF. Scores above max_score are omitted (set 5 to include praise). Several judges citing the same span merge into
    one highlight whose colour is the worst score and whose note lists them all."""
    index = build_index(pdf_path)
    merged: dict[tuple[int, tuple[int, ...]], dict] = {}
    report = AnnotationReport()

    for member in verdict.members:
        if member.abstained:
            continue
        for s in member.scores:
            if not s.evidence_quote or s.score > max_score:
                continue
            span = locate(index, s.evidence_quote)
            if span is None:
                report.unlocated.append(f"{member.member_id}/{s.criterion.value}: {s.evidence_quote[:60]}")
                continue
            key = (span.page_no, span.word_ids)
            entry = merged.setdefault(key, {"span": span, "score": 5, "notes": []})
            entry["score"] = min(entry["score"], s.score)
            entry["notes"].append(f"{member.member_id} - {s.criterion.value} {s.score}/5: {s.justification}")

    doc = pymupdf.open(pdf_path)
    for (page_no, _), entry in merged.items():
        page = doc[page_no]
        rects = entry["span"].rects()
        content = "\n\n".join(entry["notes"])
        for x0, top, x1, bottom in rects:
            annot = page.add_highlight_annot(pymupdf.Rect(x0, top, x1, bottom))
            annot.set_colors(stroke=COLOURS[entry["score"]])
            annot.set_info(title="AI council", content=content)
            annot.update()
        report.placed += 1
        report.annotations.append({"page": page_no, "score": entry["score"], "rects": rects, "notes": entry["notes"]})
        
    for h in hidden or []:
        if h.reason == "off-page": continue
        page = doc[h.page_number - 1]
        annot = page.add_rect_annot(pymupdf.Rect(h.x0 - 2, h.top - 2, h.x1 + 2, h.bottom + 2))
        annot.set_colors(stroke=SECURITY_COLOUR)
        annot.set_border(width=1.5)
        annot.set_info(title="Security", content=f"Concealed text ({h.reason}) removed before evaluation:\n{h.text[:300]}")
        annot.update()
        report.placed += 1
        report.annotations.append({"page": h.page_number - 1, "security": True, "reason": h.reason, "rects": [(h.x0, h.top, h.x1, h.bottom)], "notes": [h.text[:300]]})
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(out_path)
    out_path.with_suffix(".annotations.json").write_text(json.dumps(report.annotations, indent=2), encoding="utf-8")
    return report