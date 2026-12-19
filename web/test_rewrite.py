#Claude generated test for closed_loop()
# test_rewrite.py  --  run from inside the web/ folder, venv active
import json
from CV_class import CV
from webLink import webLink

# A deliberately weak CV -> lots for the rewriter to improve -> clear before/after.
cv = CV(filePath="Storage/bad_cv_jason_muller.pdf")
# Optional: attach a job description to test the job-specific prompt path:
# cv.jobPath = "TestCases/some_job.pdf"

app = webLink()
result = app.rewrite(cv)          # <-- calls your new closed_loop-based rewrite()

print("\n===== RAW DICT (what the browser gets as JSON) =====")
print(json.dumps(result, indent=2))

print("\n===== READABLE SUMMARY =====")
print(f"Initial score : {result['initialScore']}/10")
print(f"Final score   : {result['finalScore']}/10")
print(f"Improvement   : {round(result['finalScore'] - result['initialScore'], 2)}")

print(f"\nChanges made ({len(result['changes'])}):")
for c in result["changes"]:
    print(f"  - [{c.get('criterion','?')}] {c.get('description','')}")

print("\nPDFs written (open these to eyeball them):")
print(f"  diagnosed : web/out/rewrite/ ... {result['diagnosedPdf']}")
print(f"  rewritten : web/out/rewrite/ ... {result['rewrittenPdf']}")
print(f"  verified  : web/out/rewrite/ ... {result['verifiedPdf']}")

print("\nFirst 400 chars of the rewritten CV:\n")
print(result["revisedMarkdown"][:400])