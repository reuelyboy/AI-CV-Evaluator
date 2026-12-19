"""Convene the council on one CV and aggregate the verdicts."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from cvpipe.council import cache
from cvpipe.council.aggregate import aggregate, member_overall
from cvpipe.council.member import CouncilMember, MEMBERS_DIR
from cvpipe.council.rubric import RUBRIC_VERSION
from cvpipe.pipeline import ingest
from cvpipe.extract import IngestError

DEFAULT_ROSTER = "ats_screener,hiring_manager,technical_assessor,editor,sceptic"

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cv")
    ap.add_argument("--job")
    ap.add_argument("--members", default=DEFAULT_ROSTER, help="comma-separated member ids forming the roster")
    ap.add_argument("--no-cache", action="store_true")
    args = ap.parse_args()
    try:
        doc, _ = ingest(args.cv, doc_kind="cv")
    except IngestError as exc:
        print(f"cannot evaluate: {exc}")
        return 1
    
    for warning in doc.warnings:
        print(f"    ! {warning}")
    job = None
    if args.job:
        job, _ = ingest(args.job, doc_kind="job")

    verdicts, weights = [], {}
    for member_id in args.members.split(","):
        member = CouncilMember.from_file(MEMBERS_DIR / f"{member_id.strip()}.yaml")
        weights[member.config.member_id] = member.config.weights

        key = cache.cache_key(
            doc_id=doc.doc_id,
            member_id=member.config.member_id,
            member_version=member.config.member_version,
            rubric_version=RUBRIC_VERSION,
            provider_identity=member.provider.identity(),
            job_id=job.doc_id if job else None,
        )
        verdict = None if args.no_cache else cache.get(key)
        cached = verdict is not None
        if verdict is None:
            print(f"scoring with {member.config.member_id} ...", flush=True)
            verdict = member.score(doc, job)
            if not verdict.abstained:
                cache.put(key, verdict)
        verdicts.append(verdict)

        if verdict.abstained:
            print(f" {member.config.member_id:<20} ABSTAINED: {verdict.abstain_reason}")
        else:
            note = "cached" if cached else f"{verdict.latency_ms} ms"
            print(f" {member.config.member_id:<20} "
            f"{member_overall(verdict, member.config.weights):>5.2f} /10 "
            f"({verdict.model_id}, {note})")

    council = aggregate(doc.doc_id, verdicts, weights, job.doc_id if job else None)

    print("\n" + "=" * 62)
    print(f"COUNCIL SCORE {council.score_out_of_10:.2f} / 10 "
          f"confidence: {council.confidence} dispersion: {council.dispersion}")
    print("=" * 62)
    for name, value in council.criterion_scores.items():
        spread = council.criterion_dispersion[name]
        flag = " <- members disagree" if spread >= 1.5 else ""
        print(f" {name:<18} median {value:.1f}/5 sd {spread:.2f} {flag}")
    if council.abstained_count:
        print(f" ({council.abstained_count} member(s) abstained)")

    out_dir = Path("out/council")
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = doc.doc_id[:12] + (f"_{job.doc_id[:12]}" if job else "")
    out_path = out_dir / f"{stem}.json"
    out_path.write_text(council.model_dump_json(indent=2), encoding="utf-8")
    print(f"\nsaved -> {out_path}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())