"""Text normalisation. Deterministic, and the first line of injection defence."""

import re
import unicodedata
from dataclasses import dataclass

import ftfy

INVISIBLE_RE = re.compile(r"[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2064\u206a-\u206f\ufeff]")

CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
BULLET_RE = re.compile(r"^[\s]*[\u2022\u2023\u25aa\u25cf\u25e6\u2043\u00b7\u2219\uf0b7*\u2013-]\s+")
# "end-to-" + "end" -> keep the hyphen, it belongs to the compound.
COMPOUND_BREAK_RE = re.compile(r"([A-Za-z]+(?:-[A-Za-z]+)+)-\n([a-z]{2,})")
# "Merid-" + "ian" -> drop the hyphen, it is a line-break artifact.
DEHYPHEN_RE = re.compile(r"(?<![A-Za-z-])([A-Za-z]{2,})-\n([a-z]{2,})")
CID_RE =re.compile(r"\(cid:\d+\)")
GLYPH_JUNK_RE = re.compile(r"(?i)([a-z])\1{5,}")

DASHES = {"\u2013": "-", "\u2014": "-", "\u2212": "-", "\u2012": "-"}
QUOTES = {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u02bc": "'"}

@dataclass
class NormaliseReport:
    invisible_chars_removed: int
    dehyphenation_count: int
    unmappable_runs: int = 0

def normalise(text: str) -> tuple[str, NormaliseReport]:
    text = ftfy.fix_text(text)
    text = unicodedata.normalize("NFKC", text)

    invisible = len(INVISIBLE_RE.findall(text)) + len(CONTROL_RE.findall(text))
    text = INVISIBLE_RE.sub("", text)
    text = CONTROL_RE.sub("", text)
    text, unmappable = GLYPH_JUNK_RE.subn("[unreadable]", text)

    for src, dst in {**DASHES, **QUOTES}.items():
        text = text.replace(src, dst)

    text = CID_RE.sub("\u2022", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")

    #Rejoin words split across a line break
    dehyphenations = 0
    while True:
        text, compound = COMPOUND_BREAK_RE.subn(r"\1-\2", text)
        text, split = DEHYPHEN_RE.subn(r"\1\2", text)
        dehyphenations += compound + split
        if compound + split == 0:
            break

    lines = []
    for line in text.split("\n"):
        line = BULLET_RE.sub("\u2022 ", line)
        lines.append(re.sub(r"[ ]{2,}", " ", line).strip())

    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text, NormaliseReport(invisible, dehyphenations, unmappable)

def word_tokens(text: str) -> list[str]:
    return re.findall(r"[A-Za-z][A-Za-z'\-]*", text)
