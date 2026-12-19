"""Annotate a CV with the council's evidence quotes. 
Heres the possible terminal functions:
python -m scripts.annotate_cv "data/cvs/ALEX PARK.pdf" 
python -m scripts.annotate_cv "data/cvs/ALEX PARK.pdf" --job dat/jobs/job_listing_secretary.pdf
python -m scripts.annotate_cv "data/cvs/ALEX PARK.pdf" -- max-score 5    #include praise

Consumes the verdict saved by score_council (run that first);
writes out/annotated/<stem>_annotated.pdf plus a .annotations.json sidecar
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from cvpipe.annotate import annotate_pdf
from cvpipe.extract import IngestError, sha256_file
from cvpipe.schema import CouncilVerdict
from cvpipe.pipeline import ingest

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cv")
    ap.add_argument("--job")
    ap.add_argument("--max-score", type=int, default=3, help="annotate scores <= this (default 3)")
    args = ap.parse_args()

    stem = sha256_file(args.cv)[:12]
    if args.job:
        stem += f"_{sha256_file(args.job)[:12]}"
    verdict_path = Path("out/council") / f"{stem}.json"
    if not verdict_path.exists():
        print(f"no verdict at {verdict_path} - run scripts.score_council on this CV first")
        return 1
    verdict = CouncilVerdict.model_validate_json(verdict_path.read_text(encoding="utf-8"))
    try:
        doc, _ = ingest(args.cv, doc_kind="cv")
    except IngestError as exc:
        print(f"cannot evaluate: {exc}")
        return 1

    out_path = Path("out/annotated") / f"{Path(args.cv).stem}_{doc.doc_id[:8]}_annotated.pdf"
    report = annotate_pdf(args.cv, verdict, out_path, max_score=args.max_score, hidden=doc.hidden_text)

    print(f"{report.placed} highlights -> {out_path}")
    if doc.hidden_text:
        print(f"SECURITY: {len(doc.hidden_text)} concealed text span(s) boxed in magenta - hover for contents")
    if report.unlocated:
        print(f"{len(report.unlocated)} quote(s) could not be located on the page:")
        for item in report.unlocated:
            print(f" - {item}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())