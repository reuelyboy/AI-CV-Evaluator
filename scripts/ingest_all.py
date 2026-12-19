"""Ingest every PDF in data/ and write JSON + a features CSV to out/.
    python -m scripts.ingest_all
"""

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cvpipe.pipeline import ingest

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {"cv": ROOT / "data" / "cvs", "job": ROOT / "data" / "jobs"}
OUT = ROOT / "out"

CSV_COLUMNS = [
    "source_filename", "doc_kind", "page_count", "word_count", "bullet_count",
    "quantified_bullet_ratio", "buzzword_count", "first_person_count",
    "date_range_count", "career_span_years", "sections_found",
    "sections_missing", "pii_flags", "warning_count", "doc_id",
]

def main() -> int:
    (OUT / "documents").mkdir(parents=True, exist_ok=True)
    rows, failures = [], []

    for kind, directory in SOURCES.items():
        for pdf in sorted(directory.glob("*.pdf")):
            try:
                doc, feats = ingest(pdf, doc_kind=kind)
            except Exception as exc:
                failures.append((pdf.name, repr(exc)))
                continue

            (OUT / "documents" / f"{doc.doc_id[:12]}.json").write_text(
                doc.model_dump_json(indent=2), encoding="utf-8"
            )

            rows.append({
                "source_filename": doc.source_filename,
                "doc_kind": doc.doc_kind,
                "page_count": feats.page_count,
                "word_count": feats.word_count,
                "bullet_count": feats.bullet_count,
                "quantified_bullet_ratio": feats.quantified_bullet_ratio,
                "buzzword_count": feats.buzzword_count,
                "first_person_count": feats.first_person_count,
                "date_range_count": feats.date_range_count,
                "career_span_years": feats.career_span_years,
                "sections_found": "|".join(feats.sections_found),
                "sections_missing": "|".join(feats.sections_missing),
                "pii_flags": "|".join(feats.pii_flags),
                "warning_count": len(doc.warnings),
                "doc_id": doc.doc_id,
            })
            for warning in doc.warnings:
                print(f" ! {doc.source_filename}: {warning}")

    with open(OUT / "features.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    print(f"\ningested {len(rows)} documents -> {OUT / 'features.csv'}")
    for name, error in failures:
        print(f"FAILED {name}: {error}")
    return 1 if failures else 0

if __name__ == "__main__":
    raise SystemExit(main())