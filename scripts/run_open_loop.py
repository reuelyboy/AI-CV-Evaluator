import argparse
import time
from pathlib import Path

from cvpipe.pipeline import ingest
from cvpipe.council.providers import GroqProvider, ProviderError
from cvpipe.rewriter import rewrite_cv, run_council, save_as_pdf

# python -m scripts.run_open_loop "data/cvs/LERATO MUNCHE.pdf" --job "data/jobs/job_listing_secretary.pdf" --roster "ats_screener,hiring_manager,technical_assessor,editor,sceptic" --model "qwen/qwen3.8-27b" --out "out/open_loop"

def run_open_loop(
    cv_path: str | Path,
    roster: str,
    provider_model: str,
    out_dir: str | Path = "out/open_loop",
    job_path: str | Path | None = None
) -> dict:
    """
    Executes an open-loop CV rewrite:
      1. Ingests the CV and optional job description.
      2. Runs the initial AI Council evaluation to diagnose weaknesses.
      3. Calls rewrite_cv to fix the issues section-by-section.
      4. Saves the resulting Markdown and compiled PDF without re-evaluating.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(cv_path).stem

    print(f"\n[1/3] Ingesting documents for: {stem}")
    t0 = time.perf_counter()
    cv_doc, cv_warnings = ingest(cv_path, doc_kind="cv")
    job_doc, _ = ingest(job_path, doc_kind="job") if job_path else (None, None)
    print(f"  -> Ingest completed in {time.perf_counter() - t0:.2f}s")

    # Check for unreadable content warnings
    if any("[unreadable]" in w or "CJK" in w for w in cv_warnings):
        print("  ! Warning: Unreadable or CJK content detected.")

    # --- Initial Council Evaluation ---
    print(f"\n[2/3] Running Initial Council Evaluation (Roster: {roster})...")
    t_council = time.perf_counter()
    initial_verdict = run_council(cv_doc, job_doc, roster)
    print(f"  -> Initial Council Score: {initial_verdict.score_out_of_10:.2f} / 10")
    print(f"  -> Evaluation finished in {time.perf_counter() - t_council:.2f}s")

    # --- Rewriter Execution ---
    print(f"\n[3/3] Executing rewrite_cv using provider model: {provider_model}...")
    provider = GroqProvider(model_id=provider_model, reasoning_effort="none")
    
    t_rewrite = time.perf_counter()
    try:
        rewrite_result = rewrite_cv(
            cv_doc=cv_doc,
            verdict=initial_verdict,
            provider=provider,
            job_doc=job_doc
        )
    except ProviderError as e:
        print(f"  ! Rewrite failed: {e}")
        return {}
    
    print(f"  -> Rewrite engine completed in {time.perf_counter() - t_rewrite:.2f}s")

    revised_md = rewrite_result.get("revised_markdown", "")
    changes = rewrite_result.get("changes", [])

    # Save output artifacts
    md_path = out_dir / f"{stem}_OpenLoop_Rewritten.md"
    pdf_path = out_dir / f"{stem}_OpenLoop_Rewritten.pdf"

    md_path.write_text(revised_md, encoding="utf-8")
    save_as_pdf(revised_md, pdf_path)

    print("\n" + "=" * 60)
    print(f"SUCCESS! Open-loop rewrite completed in {time.perf_counter() - t0:.2f}s")
    print(f"  * Logged changes: {len(changes)}")
    print(f"  * Saved Markdown : {md_path}")
    print(f"  * Saved PDF      : {pdf_path}")
    print("=" * 60)

    return {
        "initial_verdict": initial_verdict,
        "changes": changes,
        "revised_markdown": revised_md,
        "md_path": md_path,
        "pdf_path": pdf_path,
    }

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run open-loop CV rewriter.")
    parser.add_argument("cv", help="Path to the CV PDF file")
    parser.add_argument("--job", help="Path to the optional job description PDF", default=None)
    parser.add_argument("--roster", default="ats_screener,hiring_manager,technical_assessor,editor,sceptic", help="Council roster members")
    parser.add_argument("--model", default="qwen/qwen3.8-27b", help="Rewriter model ID")
    parser.add_argument("--out", default="out/open_loop", help="Output directory")

    args = parser.parse_args()

    run_open_loop(
        cv_path=args.cv,
        roster=args.roster,
        provider_model=args.model,
        out_dir=args.out,
        job_path=args.job
    )