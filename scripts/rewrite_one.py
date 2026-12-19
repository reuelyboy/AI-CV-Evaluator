"""Orchestrate the council evaluation and CV rewriting loop.
    python -m scripts.rewrite_one "data/cvs/ALEX PARK.pdf" "data/jobs/job_listing_secretary.pdf"
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from cvpipe.pipeline import ingest
from cvpipe.council.member import CouncilMember, MEMBERS_DIR
from cvpipe.council.aggregate import aggregate
from cvpipe.council.providers import GroqProvider
from cvpipe.rewriter import rewrite_cv, save_as_pdf

DEFAULT_ROSTER = "ats_screener_groq,hiring_manager,technical_assessor,editor,sceptic"

def run_council(cv_doc, job_doc, roster):
    """Helper to run the council and get a unified verdict."""
    verdicts = []
    weights = {}
    for member_id in roster.split(","):
        member = CouncilMember.from_file(MEMBERS_DIR / f"{member_id.strip()}.yaml")
        weights[member.config.member_id] = member.config.weights
        print(f"  Scoring with {member.config.member_id}...")
        verdict = member.score(cv_doc, job_doc)
        verdicts.append(verdict)
    return aggregate(cv_doc.doc_id, verdicts, weights, job_doc.doc_id if job_doc else None)

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cv", help="Path to the CV PDF")
    ap.add_argument("--job", help="Path to the Target Job Description PDF (OPTIONAL)")
    ap.add_argument("--members", default=DEFAULT_ROSTER, help="Comma-separated member ids")
    ap.add_argument("--rewrite-model", default="qwen/qwen3.8-27b", help="Groq model ID for the Rewriter agent")
    args = ap.parse_args()
    suffix = "_Optimized.md"

    print("Ingesting documents...")
    cv_doc, _ = ingest(args.cv, doc_kind="cv")
    job_doc = None
    if args.job:
        job_doc, _ = ingest(args.job, doc_kind="job")
        suffix = f"_optimized_for_{job_doc.source_filename.split('.')[0].removeprefix("job_listing_")}.md"

    print("\n[Node 1] Initial Council Evaluation...")
    initial_verdict = run_council(cv_doc, job_doc, args.members)
    print(f"-> Initial Council Score: {initial_verdict.score_out_of_10:.2f} / 10")

    print(f"\n[Node 2] Rewriting CV based on multi-agent feedback using {args.rewrite_model}...")
    # The rewriter must not share weights with any council seat: when rewritten
    # CVs are re-scored, a seat running the rewriter's model grades its own
    # prose (self-preference bias). The old default, gpt-oss-120b, sits in the
    # hiring_manager seat. qwen3.8-27b sits in no seat; its 3.6 sibling is the
    # sceptic - the closest to clean this account's catalogue allows.
    options = {"max_tokens": 4096}
    if "qwen" in args.rewrite_model:
        options["reasoning_effort"] = "none"  # hidden thinking otherwise eats the budget
    rewriter_provider = GroqProvider(model_id=args.rewrite_model, **options)
    
    rewritten_text = rewrite_cv(
        cv_text=cv_doc.clean_text, 
        job_text=job_doc.clean_text if job_doc else None, 
        verdict=initial_verdict, 
        provider=rewriter_provider
    )

    out_dir = Path("out/rewritten")
    out_dir.mkdir(parents=True, exist_ok=True)
    save_path = out_dir / f"{cv_doc.source_filename.split('.')[0]}{suffix}"
    save_path.write_text(rewritten_text, encoding="utf-8")

    print(f"\nSuccess! Optimized CV saved to {save_path}")

    # Change the file extension from .md to .pdf
    pdf_suffix = suffix.replace(".md", ".pdf")
    save_path = out_dir / f"{cv_doc.source_filename.split('.')[0]}{pdf_suffix}"

    print(f"\nCompiling Markdown to PDF...")
    save_as_pdf(rewritten_text, save_path)

    print(f"Success! Optimized CV saved as PDF to {save_path}")

    return 0

if __name__ == "__main__":
    sys.exit(main())
