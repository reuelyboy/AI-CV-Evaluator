"""Collect every council verdict in out/council/ into one CSV."""

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cvpipe.council.aggregate import member_overall
from cvpipe.council.member import MEMBERS_DIR, MemberConfig
from cvpipe.council.rubric import CRITERIA
from cvpipe.extract import sha256_file
from cvpipe.schema import MemberVerdict

ROOT = Path(__file__).resolve().parents[1]

def hash_index() -> dict[str, tuple[str, str]]:
    """doc_id -> (filename, batch) for every PDF in data/."""
    index = {}
    for pdf in ROOT.glob("data/**/*.pdf"):
        index[sha256_file(pdf)] = (pdf.stem, pdf.parent.name, str(pdf.relative_to(ROOT)))
    return index

def load_weights() -> dict[str, dict[str, float]]:
    weights = {}
    for path in MEMBERS_DIR.glob("*.yaml"):
        config = MemberConfig.load(path)
        weights[config.member_id] = config.weights
    return weights

def main() -> int:
    index = hash_index()
    weights = load_weights()
    member_ids = sorted(weights)

    rows = []
    for path in sorted((ROOT / "out" / "council").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        filename, batch, cv_path = index.get(data["doc_id"][:64], ("UNKNOWN", "?", "?"))
        job_name = ""
        if data.get("job_id"):
            job_name, _, _ = index.get(data["job_id"], ("UNKNOWN_JOB", "?", "?"))

        row = {
            "filename": filename,
            "batch": batch,
            "path": cv_path,
            "job": job_name,
            "council_score": data["score_out_of_10"],
            "confidence": data["confidence"],
            "dispersion": data["dispersion"],
            "abstained": data["abstained_count"],
        }
        for verdict_data in data["members"]:
            verdict = MemberVerdict.model_validate(verdict_data)
            if not verdict.abstained:
                row[f"m_{verdict.member_id}"] = member_overall(
                    verdict, weights.get(verdict.member_id)
                )
        for name in CRITERIA:
            row[f"med_{name}"] = data["criterion_scores"].get(name)
        rows.append(row)

    columns = ["filename", "batch", "path", "job", "council_score", "confidence", "dispersion", "abstained"]
    columns += [f"m_{m}" for m in member_ids if any(f"m_{m}" in r for r in rows)]
    columns += [f"med_{name}" for name in CRITERIA]

    out = ROOT / "out" / "results.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} verdicts -> {out}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())