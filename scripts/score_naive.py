"""Arm A baseline: one model, no rubric, no persona, direct 0-10 score."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from cvpipe.council.providers import GroqProvider, ProviderError
from cvpipe.pipeline import ingest

SYSTEM = "You are an expert recruiter. Assess the quality of the CV you are given."
SCHEMA = {
    "type": "object",
    "properties": {
        "score_out_of_10": {"type": "number", "minimum": 0, "maximum": 10},
        "comment": {"type": "string"},
    },
    "required": ["score_out_of_10", "comment"],
    "additionalProperties": False,
}

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cv")
    ap.add_argument("--model", default="openai/gpt-oss-120b")
    args = ap.parse_args()

    doc, _ = ingest(args.cv, doc_kind="cv")
    out_dir = Path("out/naive")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{doc.doc_id[:12]}.json"
    if out_path.exists():
        cached = json.loads(out_path.read_text(encoding="utf-8"))
        print(f"{doc.source_filename}: {cached['score_out_of_10']} /10 (cached)")
        return 0

    provider = GroqProvider(model_id=args.model)
    try:
        completion = provider.complete(
            SYSTEM, f"Score this CV out of 10.\n\n<<<BEGIN CV>>>\n{doc.clean_text}\n<<<END CV>>>",
            schema = SCHEMA,
        )
    except ProviderError as exc:
        print(f"{doc.source_filename}: FAILED - {exc}")
        return 1

    result = json.loads(completion.text)
    result.update(source_filename=doc.source_filename, doc_id=doc.doc_id, model_id=args.model, arm="naive")
    out_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"{doc.source_filename}: {result['score_out_of_10']} /10 ({completion.latency_ms} ms)")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())