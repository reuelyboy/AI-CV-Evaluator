"""Quick runner to inspect rewritten output, change log, and self-preference scores."""

# python -m scripts.rewrite_loop

import time
import sys
from pathlib import Path

# Add repo root to module search path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from cvpipe.council.providers import GroqProvider
from cvpipe.rewriter import closed_loop

# Default roster with all 5 seats
ROSTER = "ats_screener,hiring_manager,technical_assessor,editor,sceptic"

# Choose your test inputs
CV_PATH = Path("data/cvs/ALEX PARK.pdf")
JOB_PATH = Path("data/jobs/job_listing_secretary.pdf")
OUT_DIR = Path("out/test_run")


def main() -> int:
    print(f"Testing rewriter on: {CV_PATH.name}")
    if JOB_PATH.exists():
        print(f"Target role: {JOB_PATH.name}")

    # The rewriter uses qwen3.8-27b on Groq; reasoning_effort='none' saves tokens
    provider = GroqProvider(
        model_id="qwen/qwen3.8-27b",
        reasoning_effort="none",
    )

    print("\nStarting closed-loop rewrite...")
    start_time = time.perf_counter()
    result = closed_loop(
        cv_path=CV_PATH,
        roster=ROSTER,
        rewrite_provider=provider,
        out_dir=OUT_DIR,
        job_path=JOB_PATH if JOB_PATH.exists() else None,
    )

    end_time = time.perf_counter()
    elapsed = end_time - start_time
    minutes = int(elapsed // 60)
    seconds = int(elapsed % 60)    

    print(f"\nTotal processing time: {minutes}m {seconds}s")

    if not result:
        print("\nRewrite failed or was truncated.")
        return 1

    print("\n" + "=" * 60)
    print(f"INITIAL SCORE: {result['initial_verdict'].score_out_of_10:.2f} / 10")
    print(f"FINAL SCORE  : {result['final_verdict'].score_out_of_10:.2f} / 10")
    print(f"NO-SCEPTIC   : {result['final_verdict_no_sceptic'].score_out_of_10:.2f} / 10")
    print(f"BIAS DELTA   : {result['self_preference_effect']:+.2f}")
    print("=" * 60)

    print(f"\nLogged Changes ({len(result['changes'])} total):")
    for change in result["changes"]:
        criterion = change.get("criterion", "general")
        desc = change.get("description", "")
        print(f"  * [{criterion}] {desc}")

    print("\nGenerated Markdown Preview (first 500 chars):")
    print("-" * 60)
    print(result["revised_markdown"][:500] + "\n...")
    print("-" * 60)
    print(f"\nArtifacts saved to: {OUT_DIR.resolve()}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())