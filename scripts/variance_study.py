"""Test-retest variance study: same CV, same config, N fresh runs.

The cache guarantees identical answers for identical uploads; this measures
what that guarantee papers over - the true run-to-run variance of each
member and of the council, at temperature 0 with a fixed seed. No cache
reads or writes. Writes out/variance/raw.csv and prints a summary.
"""

import argparse
import csv
import sys
from pathlib import Path
from statistics import mean, pstdev

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from cvpipe.council.aggregate import aggregate, member_overall
from cvpipe.council.member import CouncilMember, MEMBERS_DIR
from cvpipe.pipeline import ingest

DEFAULT_ROSTER = "ats_screener,hiring_manager,technical_assessor,editor,sceptic"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cvs", nargs="+")
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--members", default=DEFAULT_ROSTER)
    ap.add_argument("--tag", default="run", help="suffix for the output file")
    args = ap.parse_args()

    members = [CouncilMember.from_file(MEMBERS_DIR / f"{m.strip()}.yaml")
               for m in args.members.split(",")]
    weights = {m.config.member_id: m.config.weights for m in members}

    out_dir = Path("out/variance")
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_path = out_dir / f"raw_{args.tag}.csv"

    rows = []
    for cv in args.cvs:
        doc, _ = ingest(cv, doc_kind="cv")
        name = Path(cv).stem
        for repeat in range(1, args.repeats + 1):
            verdicts = []
            for member in members:
                print(f"{name}  repeat {repeat}  {member.config.member_id} ...", flush=True)
                verdict = member.score(doc)
                verdicts.append(verdict)
                rows.append({
                    "cv": name, "repeat": repeat,
                    "member": member.config.member_id,
                    "abstained": verdict.abstained,
                    "overall": "" if verdict.abstained
                               else member_overall(verdict, weights[member.config.member_id]),
                    **{s.criterion.value: s.score for s in verdict.scores},
                })
            council = aggregate(doc.doc_id, verdicts, weights)
            rows.append({"cv": name, "repeat": repeat, "member": "COUNCIL",
                         "abstained": False, "overall": council.score_out_of_10})

    columns = ["cv", "repeat", "member", "abstained", "overall",
               "role_relevance", "impact_evidence", "skills_match", "structure",
               "language", "completeness", "red_flags"]
    with open(raw_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    print("\n=== test-retest summary (over repeats, per CV) ===")
    for cv in list(dict.fromkeys(r["cv"] for r in rows)):
        print(f"\n{cv}")
        for member in [m.config.member_id for m in members] + ["COUNCIL"]:
            scores = [r["overall"] for r in rows
                      if r["cv"] == cv and r["member"] == member and r["overall"] != ""]
            absts = sum(1 for r in rows
                        if r["cv"] == cv and r["member"] == member and r["abstained"])
            if scores:
                note = f"  ({absts} abstained)" if absts else ""
                print(f"  {member:<20} mean {mean(scores):5.2f}  sd {pstdev(scores):.3f}  "
                      f"range {max(scores) - min(scores):.2f}{note}")
    print(f"\nraw data -> {raw_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())