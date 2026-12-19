"""PDF to text, with running headers, footers and page numbers removed."""

import hashlib
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber

from .schema import HiddenText, PageInfo

# pdfplumber's default x_tolerance=3 swallows spaces in tightly-kerned CVs
# (Alex Park, Geoff Nitschke, Lerato Munche, Riaan Goven all lost every space).
# The ratio scales the tolerance with font size, so one value works across designs.
X_TOLERANCE_RATIO = 0.15

PAGE_NUMBER_RE = re.compile(r"^\s*(?:page\s*)?\d{1,3}(?:\s*(?:/|of)\s*\d{1,3})?\s*$", re.I)

@dataclass
class ExtractionResult:
    doc_id: str
    raw_text: str
    body_text: str
    pages: list[PageInfo]
    distinct_font_count: int
    empty_page_count: int
    boilerplate_lines_removed: int
    warnings: list[str] = field(default_factory=list)
    hidden_chars_removed: int = 0
    hidden_text: list[HiddenText] = field(default_factory=list)

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()

def find_boilerplate(page_texts: list[str], edge: int = 2, min_share: float = 0.5) -> set[str]:
    """Lines that recur at the top/bottom of at least half the pages"""
    if len(page_texts) < 2:
        return set()
    counts: Counter[str] = Counter()
    for text in page_texts:
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        for line in set(lines[:edge] + lines[-edge:]):
            counts[line] += 1
    threshold = max(2, int(len(page_texts) * min_share))
    return {line for line, n in counts.items() if n >= threshold and len(line) > 3}

def _is_white(colour) -> bool:
    values = colour if isinstance(colour, (list, tuple)) else ([colour] if colour is not None else [])
    return bool(values and all(isinstance(v, (int, float)) and v >= 0.99 for v in values))

def _dark_backgrounds(page) -> list[tuple[float, float, float, float]]:
    """Filled shapes and images that make white text on top of them visible."""
    shapes = [o for o in page.rects + page.curves if o.get("fill") and not _is_white(o.get("non_stroking_color"))]
    return [(o["x0"], o["top"], o["x1"], o["bottom"]) for o in shapes + page.images]

def _sits_on(char, boxes) -> bool:
    cx, cy = (char["x0"] + char["x1"]) / 2, (char["top"] + char["bottom"]) / 2
    return any(x0 <= cx <= x1 and y0 <= cy <= y1 for x0, y0, x1, y1 in boxes) 

def find_hidden_chars(page) -> list[tuple[str, dict]]:
    """Characters a reader cannot see. 
    'White' alone is not enough. """
    backgrounds = _dark_backgrounds(page)
    hidden = []
    for c in page.chars:
        if c["size"] < 2:
            hidden.append(("tiny", c))
        elif _is_white(c.get("non_stroking_color")) and not _sits_on(c, backgrounds):
            hidden.append(("white-on-white", c))
        elif c["x1"] <= 0 or c["x0"] >= page.width or c["bottom"] <= 0 or c["top"] >= page.height:
            hidden.append(("off-page", c))
    return hidden

def hidden_spans(page_number: int, hidden: list[tuple[str, dict]]) -> list[HiddenText]:
    """One span per (reason, line), so the report and the red pen get lines, not letters."""
    groups: dict[tuple[str, int], list[str]] = {}
    for reason, c in hidden:
        groups.setdefault((reason, round(c["top"])), []).append(c)
    spans = []
    for (reason, _), chars in groups.items():
        chars.sort(key=lambda c: c["x0"])
        spans.append(HiddenText(
            page_number=page_number,
            x0=min(c["x0"] for c in chars), top=min(c["top"] for c in chars),
            x1=max(c["x1"] for c in chars), bottom=max(c["bottom"] for c in chars),
            reason=reason, text="".join(c["text"] for c in chars),
        ))
    return spans

def extract(path: str | Path) -> ExtractionResult:
    path = Path(path)
    page_texts: list[str] = []
    pages: list[PageInfo] = []
    fonts: set[str] = set()
    warnings: list[str] = []
    all_hidden: list[HiddenText] = []
    hidden_count = 0
    empty_pages = 0
    try:
        with pdfplumber.open(path) as pdf:
            for number, page in enumerate(pdf.pages, start = 1):
                hidden = find_hidden_chars(page)
                if hidden:
                    hidden_ids = {id(c) for _, c in hidden}
                    visible = page.filter(lambda o: o.get("object_type") != "char" or id(o) not in hidden_ids)
                    spans = hidden_spans(number, hidden)
                    all_hidden.extend(spans)
                    hidden_count += len(hidden)
                    reasons = ", ".join(sorted({r for r, _ in hidden}))
                    preview = spans[0].text[:60]
                    if reasons == "off-page":
                        warnings.append(f"page {number}: {len(hidden)} characters lie outside the page box "
                                        f"(layout overflow - clipped for a reader too) - removed: {preview!r}")
                    else:
                        warnings.append(f"page {number}: {len(hidden)} concealed characters removed "
                                        f"({reasons}) - possible prompt injection: {preview!r}")
                else:
                    visible = page
                text = visible.extract_text(x_tolerance_ratio=X_TOLERANCE_RATIO) or ""
                if not text.strip():
                    empty_pages += 1
                    warnings.append(f"page {number}: no extractable text (scanned image?)")
                for char in page.chars:
                    fonts.add(char.get("fontname", ""))
                page_texts.append(text)
                pages.append(PageInfo(
                    page_number=number,
                    width=round(float(page.width), 2),
                    height=round(float(page.height), 2),
                    char_count=len(text),
                ))
    except Exception as exc:
        raise IngestError(f"{path.name}: unreadable PDF ({type(exc).__name__}: {str(exc)[:80]})") from exc 

    boilerplate = find_boilerplate(page_texts)
    kept_pages: list[str] = []
    removed = 0
    for text in page_texts:
        kept: list[str] = []
        for line in text.splitlines():
            stripped = line.strip()
            if stripped in boilerplate or PAGE_NUMBER_RE.match(stripped):
                removed += 1
                continue
            kept.append(line)
        kept_pages.append("\n".join(kept))

    if boilerplate:
        warnings.append(f"removed running header/footer: {sorted(boilerplate)!r}")

    return ExtractionResult(
        doc_id=sha256_file(path),
        raw_text="\n".join(page_texts),
        body_text="\n".join(kept_pages),
        pages=pages,
        distinct_font_count=len({f for f in fonts if f}),
        empty_page_count=empty_pages,
        boilerplate_lines_removed=removed,
        warnings=warnings,
        hidden_chars_removed=hidden_count,
        hidden_text=all_hidden,
    )

class IngestError(RuntimeError):
    """The file could not be read as a PDF. Callers report it; nothing scores."""
    