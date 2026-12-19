"""Score one CV with one council member.

    python -m scripts.score_one "data/cvs/ALEX PARK.pdf"
    python -m scripts.score_one "data/cvs/ALEX PARK.pdf" --job data/jobs/job_listing_secretary.pdf
    python -m scripts.score_one "data/cvs/ALEX PARK.pdf" --no-cache"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from cvpipe.council import cache
from cvpipe.council.member import CouncilMember, MEMBERS_DIR
from cvpipe.council.providers import ProviderError
from cvpipe.council.rubric import CRITERIA, RUBRIC_VERSION, score_out_of_ten
from cvpipe.pipeline import ingest

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cv")
    ap.add_argument("--job")
    ap.add_argument("--member", default=str(MEMBERS_DIR / "ats_screener.yaml"))
    ap.add_argument("--no-cache", action="store_true")
    args = ap.parse_args()

    member = CouncilMember.from_file(args.member)
    try:
        member.provider.health()
    except ProviderError as exc:
        print(f"provider unavailable: {exc}")
        return 2

    doc, _ = ingest(args.cv, doc_kind="cv")
    job, _ = ingest(args.job, doc_kind="job") if args.job else (None, None)

    key = cache.cache_key(
        doc_id=doc.doc_id,
        member_id=member.config.member_id,
        member_version=member.config.member_version,
        rubric_version=RUBRIC_VERSION,
        provider_identity=member.provider.identity(),
        job_id=job.doc_id if job else None,
    )

    verdict = None if args.no_cache else cache.get(key)
    hit = verdict is not None
    if verdict is None:
        print(f"scoring {doc.source_filename} with {member.config.member_id} ...")
        verdict = member.score(doc, job)
        if not verdict.abstained:
            cache.put(key, verdict)

    print(f"\n{doc.source_filename}   member={verdict.member_id}   "
          f"model={verdict.model_id}   {'CACHED' if hit else f'{verdict.latency_ms} ms'}")
    if job:
        print(f"target role: {job.source_filename}")

    if verdict.abstained:
        print(f"ABSTAINED: {verdict.abstain_reason}")
        return 1

    print("-" * 76)
    for score in verdict.scores:
        quote = score.evidence_quote
        mark = f'"{quote[:44]}"' if quote else "(no verified quote)"
        print(f"  {score.criterion.value:<18} {score.score}/5   {mark}")
        print(f"  {'':<18} {score.justification[:70]}")
    print("-" * 76)
    weights = {name: spec["weight"] for name, spec in CRITERIA.items()}
    weights.update(member.config.weights)
    overall = score_out_of_ten({s.criterion.value: s.score for s in verdict.scores}, weights)
    print(f"  OVERALL {overall:.2f} / 10    (weights: {member.config.member_id})")
    print(f"  {verdict.overall_comment[:200]}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())