"""Automated CV Revision state machine using AI Council feedback."""
import json
import time
from .annotate import annotate_pdf, squash
from .pipeline import ingest
from .council.member import CouncilMember, MEMBERS_DIR
from .council.aggregate import aggregate
from .schema import CriterionScore, ExtractedDocument
import re
from .schema import CouncilVerdict
from .council.providers import Provider, ProviderError
# For PDF generation. weasyprint needs GTK native libraries that pip cannot
# install (common failure on stock Windows); import lazily so a missing GTK
# only disables PDF export instead of breaking the whole rewriter.
import markdown
try:
    from weasyprint import HTML
    _WEASYPRINT_ERROR = None
except Exception as exc:  # raises OSError, not ImportError, on missing GTK
    HTML = None
    _WEASYPRINT_ERROR = exc
from pathlib import Path

SYSTEM_PROMPT_JOB = """You are an expert executive resume writer.
Your task is to rewrite a candidate's CV to maximize its alignment with a target job description, specifically addressing the weaknesses identified by an AI evaluation council.

RULES & CONSTRAINTS:
1. Strict Grounding: Use only the real experience provided in the original CV. Do not invent, fabricate, or assume any skills, metrics, or qualifications.
2. Impact Focus: Rewrite weak bullet points to focus on outcomes and value, applying the STAR format (Situation, Task, Action, Result) where the data supports it.
3. Keyword Alignment: Adjust the summary and skills sections to mirror the priorities of the target job description without misrepresenting the candidate's history.
4. Output Format: You must return valid JSON ONLY, using this schema:
{
  "changes": [
    {"description": "added quantified outcome", "criterion": "impact_evidence"}
  ],
  "revised_markdown": "..."
}"""

USER_PROMPT_JOB = """REWRITE DIRECTIVE:
Rewrite the provided CV to address the Council Feedback and align it with the Target Job Description. Apply the rules from your system instructions.

CONTEXT & DATA:

[COUNCIL FEEDBACK - Address these specific critiques]
{feedback}

[TARGET JOB DESCRIPTION]
{job_text}

[ORIGINAL CV]
{cv_text}
"""
SYSTEM_PROMPT_JOB_SEC = """You are an expert executive resume writer.
Your task is to rewrite a specific section (or chunk) of a candidate's CV to maximize its alignment with a target job description, specifically addressing the weaknesses identified by an AI evaluation council.

RULES & CONSTRAINTS:
1. Strict Grounding: Use only the real experience provided in the original CV. Do not invent, fabricate, or assume any skills, metrics, or qualifications.
2. Impact Focus: Rewrite weak bullet points to focus on outcomes and value, applying the STAR format (Situation, Task, Action, Result) where the data supports it.
3. Keyword Alignment: Adjust the summary and skills sections to mirror the priorities of the target job description without misrepresenting the candidate's history.
4. SECTION-ONLY LIMIT: You are rewriting an isolated section (e.g., just Education or just Experience). DO NOT generate a full CV. DO NOT add contact info, names, summaries, or other sections unless they are part of the original chunk. Return ONLY the rewritten text for the provided chunk.
5. Output Format: You must return valid JSON ONLY, using this schema:
{
  "changes": [
    {"description": "added quantified outcome", "criterion": "impact_evidence"}
  ],
  "revised_markdown": "..."
}"""

USER_PROMPT_JOB_SEC = """REWRITE DIRECTIVE:
Rewrite the provided CV section to address the Council Feedback and align it with the Target Job Description. Apply the rules from your system instructions.

CONTEXT & DATA:

[COUNCIL FEEDBACK - Address these specific critiques]
{feedback}

[TARGET JOB DESCRIPTION]
{job_text}

[ORIGINAL CV]
{cv_text}
"""
# prompts for rewriting CVs without a job description

SYSTEM_PROMPT_GENERAL = """You are an expert executive resume writer.
Your task is to rewrite a candidate's CV to maximize overall professional impact, clarity and readability, specifically addressing the weaknesses identified by an AI evaluation council.

RULES & CONSTRAINTS:
1. Strict Grounding: Use only the real experience provided in the original CV. Do not invent, fabricate, or assume any skills, metrics, or qualifications.
2. Impact Focus: Rewrite weak bullet points to focus on outcomes and value, applying strong action verbs and the STAR format (Situation, Task, Action, Result) where data supports it.
3. Structural Clarity: Improve layout, section organization, and concision without losing key factual information.
4. Output Format: You must return valid JSON ONLY, using this schema:
{
  "changes": [
    {"description": "added quantified outcome", "criterion": "impact_evidence"}
  ],
  "revised_markdown": "..."
}"""

USER_PROMPT_GENERAL = """REWRITE DIRECTIVE:
Rewrite the provided CV to address the Council Feedback and optimize overall readability and impact. Apply the rules from your system instructions.

CONTEXT & DATA:

[COUNCIL FEEDBACK - Address these specific critiques]
{feedback}

[ORIGINAL CV]
{cv_text}
"""

SYSTEM_PROMPT_GENERAL_SEC = """You are an expert executive resume writer.
Your task is to rewrite a specific section (or chunk) of a candidate's CV, specifically addressing the weaknesses identified by an AI evaluation council.

RULES & CONSTRAINTS:
1. Strict Grounding: Use only the real experience provided in the original CV. Do not invent, fabricate, or assume any skills, metrics, or qualifications.
2. Impact Focus: Rewrite weak bullet points to focus on outcomes and value, applying strong action verbs and the STAR format (Situation, Task, Action, Result) where data supports it.
3. Structural Clarity: Improve layout, section organization, and concision without losing key factual information.
4. SECTION-ONLY LIMIT: You are rewriting an isolated section (e.g., just Education or just Experience). DO NOT generate a full CV. DO NOT add contact info, names, summaries, or other sections unless they are part of the original chunk. Return ONLY the rewritten text for the provided chunk.
5. Output Format: You must return valid JSON ONLY, using this schema:
{
  "changes": [
    {"description": "added quantified outcome", "criterion": "impact_evidence"}
  ],
  "revised_markdown": "..."
}"""

USER_PROMPT_GENERAL_SEC = """REWRITE DIRECTIVE:
Rewrite the provided CV section to address the Council Feedback and optimize overall readability and impact. Apply the rules from your system instructions.

CONTEXT & DATA:

[COUNCIL FEEDBACK - Address these specific critiques]
{feedback}

[ORIGINAL CV]
{cv_text}
"""

# Takes in rewriter output CV as markdown string and saves it to given filepath as a pdf.
def save_as_pdf(markdown_text: str, output_path: str | Path) -> None:
    if HTML is None: # Checks if weasyprint is available for PDF generation
        print(f"  ! PDF export skipped - weasyprint unavailable ({_WEASYPRINT_ERROR})")
        print("    install the GTK runtime to enable it; the .md output is unaffected")
        return
    """Converts a Markdown string to a styled HTML document and saves it as a PDF."""
    # Convert Markdown to HTML formated headers and tables with 'extra'and 'sane_lists' 
    html_content = markdown.markdown(markdown_text, extensions=['extra', 'sane_lists'])
    
    # Wrap with CSS styling for a professional CV look
    styled_html = f"""
    <html>
        <head>
            <style>
                body {{ font-family: Arial, sans-serif; font-size: 11pt; line-height: 1.5; color: #333; }}
                h1, h2, h3 {{ color: #111; border-bottom: 1px solid #ccc; padding-bottom: 4px; }}
                ul {{ margin-bottom: 15px; }}
                li {{ margin-bottom: 5px; }}
            </style>
        </head>
        <body>
            {html_content}
        </body>
    </html>
    """
    
    # Render and save the PDF
    HTML(string=styled_html).write_pdf(str(output_path))

def format_council_feedback(verdict: CouncilVerdict) -> str:
    """Extracts actionable critiques (scores <= 3) from the council verdict."""
    feedback = [] # Initialise empty list for feedback
    # Iterate through the members defined in the schema
    for member in verdict.members: # CouncilVerdict.members is a list of MemberVerdict objects
        if member.abstained: # Ignore member abstentions 
            continue
            
        # Isolate areas of improvement if members score is less than or equal to 3 out of 5
        critiques = [s for s in member.scores if s.score <= 3] # MemberVerdict.scores is a list of CriterionScore objects & CriterionScore.score is an int between 1 and 5
        if critiques:
            feedback.append(f"--- {member.member_id.upper()} FEEDBACK ---") # Add Member ID (MemberVerdict.member_id) to feedback list
            for c in critiques:
                feedback.append(f"* {c.criterion.value} ({c.score}/5): {c.justification}") # CriterionScore.criterion is an Enum with a value attribute, CriterionScore.justification is a string

    # If no feedback was generated, provide a generic suggestion for improvement 
    if not feedback:
        return "The CV is strong, but look for general structural, language, and impact improvements to push it to a perfect score."
    
    return "\n".join(feedback) # Return feedback list as a string with each item on a new line

def _format_critiques(critique_tuples: list[tuple[str, CriterionScore]]) -> str:
    """Helper to format a filtered list of (member_id, critique) tuples for sections."""
    if not critique_tuples:
        return ""
    
    by_member = {}
    for m_id, c in critique_tuples:
        by_member.setdefault(m_id, []).append(c)

    feedback = []
    for m_id, critiques in by_member.items():
        feedback.append(f"--- {m_id.upper()} FEEDBACK ---")
        for c in critiques:
            feedback.append(f"* {c.criterion.value} ({c.score}/5): {c.justification}")
            
    return "\n".join(feedback)

def _chunk_text(text: str, max_chars: int = 6000) -> list[str]:
    """Splits a large section into paragraphs/blocks under max_chars to avoid 413s."""
    if len(text) <= max_chars:
        return [text]

    # Try splitting by double newline first, fallback to single newlines if needed
    blocks = text.split("\n\n")
    if len(blocks) == 1:
        blocks = text.split("\n")

    chunks = []
    current_chunk = []
    current_len = 0

    for block in blocks:
        # Failsafe: If a single un-splittable block is STILL huge, hard-slice it
        if len(block) > max_chars:
            if current_chunk:
                chunks.append("\n\n".join(current_chunk).strip())
                current_chunk = []
                current_len = 0
            
            for i in range(0, len(block), max_chars):
                chunks.append(block[i:i+max_chars].strip())
            continue

        block_len = len(block) + 2
        if current_len + block_len > max_chars and current_chunk:
            chunks.append("\n\n".join(current_chunk).strip())
            current_chunk = [block]
            current_len = block_len
        else:
            current_chunk.append(block)
            current_len += block_len

    if current_chunk:
        chunks.append("\n\n".join(current_chunk).strip())

    return chunks

def _get_job_text(job_doc: ExtractedDocument | None) -> str | None:
    """Extracts and formats job text from the job document."""
    job_text = None
    if job_doc:
        reqs = job_doc.section("requirements")
        resps = job_doc.section("responsibilities")
        parts = [p for p in (reqs, resps) if p]
        job_text = "\n\n".join(parts) if parts else job_doc.clean_text
    return job_text

def _build_prompts(job_text: str | None, cv_text: str, feedback: str) -> tuple[str, str]:
    """Selects and formats the appropriate system and user prompts."""
    if job_text:
        system_prompt = SYSTEM_PROMPT_JOB
        user_prompt = USER_PROMPT_JOB.format(job_text=job_text, cv_text=cv_text, feedback=feedback)
    else:
        system_prompt = SYSTEM_PROMPT_GENERAL
        user_prompt = USER_PROMPT_GENERAL.format(cv_text=cv_text, feedback=feedback)
    return system_prompt, user_prompt

def _calculate_budget(provider: Provider, system_prompt: str, user_prompt: str, schema: dict, cv_text: str) -> tuple[int, int, int]:
    """Calculates the dynamic token budget required for the API request."""
    estimator = getattr(provider, "_estimate_tokens", lambda *texts: sum(len(t) // 4 for t in texts) + 32)
    
    input_tokens = estimator(system_prompt, user_prompt, json.dumps(schema))
    cv_tokens = estimator(cv_text)
    
    allocated_max_tokens = min(4000, max(1500, cv_tokens * 3 + 800)) 
    total_budget_request = input_tokens + allocated_max_tokens
    return input_tokens, allocated_max_tokens, total_budget_request

def _execute_single_pass(provider: Provider, system_prompt: str, user_prompt: str, schema: dict, allocated_max_tokens: int) -> dict:
    """Executes the rewrite in a single API call when the budget allows."""
    opts = getattr(provider, "options", None)
    original_max_tokens = opts.get("max_tokens") if isinstance(opts, dict) else None
    
    try:
        if isinstance(opts, dict):
            opts["max_tokens"] = allocated_max_tokens
            
        completion = provider.complete(system=system_prompt, user=user_prompt, schema=schema)
        return json.loads(completion.text)
    finally:
        if isinstance(opts, dict) and original_max_tokens is not None:
            opts["max_tokens"] = original_max_tokens

def _map_critiques(verdict: CouncilVerdict, cv_doc: ExtractedDocument) -> tuple[dict, list]:
    """Maps council critiques to specific CV sections or assigns them as general feedback."""
    all_critiques = []
    for member in verdict.members:
        if not member.abstained:
            for s in member.scores:
                if s.score <= 3:
                    all_critiques.append((member.member_id, s))

    section_critiques = {sec.heading: [] for sec in cv_doc.sections}
    general_critiques = []

    # Map critiques to matching sections via squashed evidence text
    for m_id, c in all_critiques:
        if c.evidence_quote:
            q_squashed = squash(c.evidence_quote)
            found = False
            if q_squashed:
                for sec in cv_doc.sections:
                    if q_squashed in squash(sec.text):
                        section_critiques[sec.heading].append((m_id, c))
                        found = True
                        break
            if not found:
                general_critiques.append((m_id, c))
        else:
            general_critiques.append((m_id, c))
            
    return section_critiques, general_critiques

def _process_single_chunk(
    chunk_idx: int, 
    chunks: list[str], 
    chunk: str, 
    sec_heading: str, 
    job_text: str | None, 
    combined_feedback: str, 
    provider: Provider, 
    opts: dict | None, 
    schema: dict
) -> tuple[list, str]:
    """Handles prompt building, token math, and API execution for a single sub-chunk."""
    ### --- TIMER: Start timing this specific chunk (includes any sleep delays) ---
    t_chunk_start = time.perf_counter()
    ###
    prompt_text = f"Heading: {sec_heading}\n{chunk}"
    if len(chunks) > 1:
        prompt_text += f"\n(Note: Part {chunk_idx + 1} of {len(chunks)} of this section)"

    if job_text:
        system_prompt = SYSTEM_PROMPT_JOB_SEC
        user_prompt = USER_PROMPT_JOB_SEC.format(
            job_text=job_text,
            cv_text=prompt_text,
            feedback=combined_feedback
        )
    else:
        system_prompt = SYSTEM_PROMPT_GENERAL_SEC
        user_prompt = USER_PROMPT_GENERAL_SEC.format(
            cv_text=prompt_text,
            feedback=combined_feedback
        )

    if isinstance(opts, dict):
        estimated_needed = int((len(chunk) / 3) + 1200)
        opts["max_tokens"] = min(2500, estimated_needed)

    ### --- NEW: Print chunk metrics before the API call ---
    print(f"    -> Sending Chunk {chunk_idx + 1}/{len(chunks)}: {len(chunk)} chars (Allocated {opts.get('max_tokens', 'default')} max_tokens)")
    ###
    
    ### Safely pull the provider's token estimator, or fallback to standard math
    estimator = getattr(provider, "_estimate_tokens", lambda *texts: sum(len(t) // 4 for t in texts) + 32)
    schema_str = json.dumps(schema)
    approx_input = estimator(system_prompt, user_prompt, schema_str)
    print(f"    -> Sending Chunk {chunk_idx + 1}/{len(chunks)}: Est. Input Tokens={approx_input} | Max_tokens={opts.get('max_tokens', 'default')}")
    ### --- END NEW: Print chunk metrics before the API call ---

    completion = provider.complete(system=system_prompt, user=user_prompt, schema=schema)
    result = json.loads(completion.text)

    ### Estimate output tokens using the same function
    approx_output = estimator(completion.text)
    print(f"    -> Chunk {chunk_idx + 1}/{len(chunks)} finished in {time.perf_counter() - t_chunk_start:.2f}s (Est. Output Tokens: {approx_output})")
    ###
    ### Temporary debug 
    if "reference" in sec_heading.lower():
        print(f"\nDEBUG REFERENCES JSON:\n{json.dumps(result, indent=2)}\n")
    ###

    chunk_changes = result.get("changes", [])
    part_md = result.get("revised_markdown", "").strip()

    # Clean any heading the model echoed
    part_md = re.sub(rf"^#+\s*{re.escape(sec_heading)}\s*", "", part_md, flags=re.IGNORECASE).strip()

    ### --- TIMER: Print chunk duration ---
    print(f"    -> Chunk {chunk_idx + 1}/{len(chunks)} finished in {time.perf_counter() - t_chunk_start:.2f}s")
    ###
    
    return chunk_changes, part_md

def _execute_section_by_section(
    cv_doc: ExtractedDocument, 
    section_critiques: dict, 
    general_critiques: list, 
    job_text: str | None, 
    provider: Provider, 
    schema: dict
) -> dict:
    """Iterates through all CV sections and sub-chunks to process the rewrite safely."""
    general_feedback_str = _format_critiques(general_critiques)
    rewritten_markdown = []
    all_changes = []

    #Apply 2500 limit defensively so large chunk JSONs can finish
    opts = getattr(provider, "options", None)
    original_max_tokens = opts.get("max_tokens", 2048) if isinstance(opts, dict) else None
    if isinstance(opts, dict):
        opts["max_tokens"] = 2500
        
    try:
        for sec in cv_doc.sections:

            ### --- TIMER: Start timing this section ---
            t_sec_start = time.perf_counter()
            ###
            # Privacy and hallucination guard: pass header through verbatim
            if sec.canonical == "header":
                rewritten_markdown.append(sec.text)
                continue

            # Static data guard: bypass the LLM for references to prevent deletion
            if "reference" in sec.heading.lower():
                rewritten_markdown.append(f"## {sec.heading}\n{sec.text}")
                print(f"    -> Skipped LLM for '{sec.heading}' (Static data)")
                continue
            
            sec_feedback_str = _format_critiques(section_critiques[sec.heading])
            combined_feedback = sec_feedback_str
            if general_feedback_str:
                combined_feedback += ("\n\n--- GENERAL FEEDBACK ---\n" + general_feedback_str) if combined_feedback else general_feedback_str

            if not combined_feedback.strip():
                combined_feedback = "The CV is strong, but look for general structural, language, and impact improvements to push it to a perfect score."

            # Sub-chunk sections that exceed 6,000 characters (~1,500 tokens)
            chunks = _chunk_text(sec.text, max_chars=6000)
            sec_rewritten_parts = []

            for chunk_idx, chunk in enumerate(chunks):
                chunk_changes, part_md = _process_single_chunk(
                    chunk_idx, chunks, chunk, sec.heading, job_text, combined_feedback, provider, opts, schema
                )
                all_changes.extend(chunk_changes)
                sec_rewritten_parts.append(part_md)

            # Reassemble chunked pieces under the section heading
            full_sec_md = "\n\n".join(sec_rewritten_parts)
            rewritten_markdown.append(f"## {sec.heading}\n{full_sec_md}")

            # --- TIMER: Print total section duration ---
            print(f"Section '{sec.heading}' completed in {time.perf_counter() - t_sec_start:.2f}s\n")
            
    finally:
        if isinstance(opts, dict) and original_max_tokens is not None:
            opts["max_tokens"] = original_max_tokens

    return {
        "changes": all_changes,
        "revised_markdown": "\n\n".join(rewritten_markdown)
    }

def rewrite_cv(cv_doc: ExtractedDocument, verdict: CouncilVerdict, provider: Provider, job_doc: ExtractedDocument | None=None) -> dict: # Takes in the original CV text, council verdict, AI provider for the rewriter model used, and optional job description text to generate a rewritten CV.
    """Executes the rewriter agent to generate an updated CV."""

    # Prepare base text components
    job_text = _get_job_text(job_doc)
    feedback = format_council_feedback(verdict)
    
    schema = {
        "type": "object",
        "properties": {
            "changes": {"type": "array", "items": {"type": "object", "properties": {"description": {"type": "string"}, "criterion": {"type": "string"}}}},
            "revised_markdown": {"type": "string"}
        },
        "required": ["changes", "revised_markdown"]
    }
    
    # Build the full prompts to measure their exact size
    system_prompt, user_prompt = _build_prompts(job_text, cv_doc.clean_text, feedback)
    
    input_tokens, allocated_max_tokens, total_budget_request = _calculate_budget(
        provider, system_prompt, user_prompt, schema, cv_doc.clean_text
    )
    
    SAFE_BUDGET_LIMIT = 7500
    
    print(f"Dynamic Router: Input={input_tokens} + Output Allocation={allocated_max_tokens} -> Total Budget={total_budget_request}")
    
    # Execute Single-Pass if it fits safely in the API budget
    if total_budget_request <= SAFE_BUDGET_LIMIT:
        print(f"  -> {total_budget_request} <= {SAFE_BUDGET_LIMIT}: Executing Single-Pass Rewrite")
        return _execute_single_pass(provider, system_prompt, user_prompt, schema, allocated_max_tokens)
                
    print(f"  -> {total_budget_request} > {SAFE_BUDGET_LIMIT}: Falling back to Section-by-Section Rewrite")

    # Section-wise rewriting
    section_critiques, general_critiques = _map_critiques(verdict, cv_doc)

    return _execute_section_by_section(cv_doc, section_critiques, general_critiques, job_text, provider, schema)

def run_council(cv_doc, job_doc, roster) -> CouncilVerdict:
    """Helper to run the council and get a unified verdict."""
    verdicts = []
    weights = {}
    for member_id in roster.split(","):
        member = CouncilMember.from_file(MEMBERS_DIR / f"{member_id.strip()}.yaml")
        weights[member.config.member_id] = member.config.weights
        verdict = member.score(cv_doc, job_doc)
        verdicts.append(verdict)
    return aggregate(cv_doc.doc_id, verdicts, weights, job_doc.doc_id if job_doc else None)

def _execute_ingestion(cv_path: str | Path, job_path: str | Path | None) -> tuple[ExtractedDocument | None, ExtractedDocument | None]:
    """Handles ingestion of CV and Job descriptions and validates readability."""
    cv_doc, _ = ingest(cv_path, doc_kind="cv")
    job_doc, _ = ingest(job_path, doc_kind="job") if job_path else (None, None)

    has_cjk = any("CJK" in w for w in cv_doc.warnings)
    if "[unreadable]" in cv_doc.clean_text or has_cjk:
        print("rewrite failed: unreadable or CJK content detected")
        return None, None
        
    return cv_doc, job_doc

def _run_initial_evaluation(cv_doc: ExtractedDocument, job_doc: ExtractedDocument | None, roster: str, cv_path: str | Path, stem: str, out_dir: Path, initial_verdict: CouncilVerdict | None = None) -> tuple[CouncilVerdict, Path]:
    """Runs the initial AI council evaluation (unless one is supplied) and generates the Red Pen PDF."""
    if initial_verdict is None:
        initial_verdict = run_council(cv_doc, job_doc, roster)
    
    # Generate the Red Pen PDF (Scores <= 3)
    red_pen_pdf = out_dir / f"{stem}_Diagnosed.pdf"
    annotate_pdf(cv_path, initial_verdict, red_pen_pdf, hidden=cv_doc.hidden_text)
    
    return initial_verdict, red_pen_pdf

def _execute_rewrite_and_save(cv_doc: ExtractedDocument, initial_verdict: CouncilVerdict, provider: Provider, job_doc: ExtractedDocument | None, stem: str, out_dir: Path) -> tuple[dict, Path]:
    """Executes the rewrite process, saves the Markdown, and generates the Clean PDF."""
    rewrite_result = rewrite_cv(
        cv_doc=cv_doc, 
        verdict=initial_verdict, 
        provider=provider, 
        job_doc=job_doc
    )

    revised_md = rewrite_result["revised_markdown"]
    
    # Save the generated text and clean PDF
    md_path = out_dir / f"{stem}_Rewritten.md"
    clean_pdf_path = out_dir / f"{stem}_Rewritten.pdf"
    md_path.write_text(revised_md, encoding="utf-8")
    save_as_pdf(revised_md, clean_pdf_path)
    
    return rewrite_result, clean_pdf_path

def _run_final_evaluation(clean_pdf_path: Path, job_doc: ExtractedDocument | None, roster: str, stem: str, out_dir: Path) -> tuple[CouncilVerdict, CouncilVerdict, float, Path]:
    """Re-ingests the clean PDF, runs final council evaluation, calculates bias delta, and generates Green Pen PDF."""
    new_cv_doc, _ = ingest(clean_pdf_path, doc_kind="cv")

    final_verdict = run_council(new_cv_doc, job_doc, roster)

    verdicts_no_sceptic = [m for m in final_verdict.members if m.member_id != "sceptic"]
    
    # Quickly load the weights for the remaining members (instant, local YAML read)
    weights_no_sceptic = {}
    for member_id in roster.split(","):
        member_id = member_id.strip()
        if member_id != "sceptic":
            member = CouncilMember.from_file(MEMBERS_DIR / f"{member_id}.yaml")
            weights_no_sceptic[member.config.member_id] = member.config.weights

    final_verdict_no_sceptic = aggregate(
        new_cv_doc.doc_id, 
        verdicts_no_sceptic, 
        weights_no_sceptic, 
        job_doc.doc_id if job_doc else None
    )

    sp_effect = final_verdict.score_out_of_10 - final_verdict_no_sceptic.score_out_of_10
    print(f"Self-preference measurement:")
    print(f"  Full roster score: {final_verdict.score_out_of_10:.2f}")
    print(f"  Roster minus sceptic score: {final_verdict_no_sceptic.score_out_of_10:.2f}")
    print(f"  Self-preference effect: {sp_effect:+.2f}")

    # Generate the Green Pen PDF (Includes praise, max_score=5)
    green_pen_pdf = out_dir / f"{stem}_Verified.pdf"
    annotate_pdf(clean_pdf_path, final_verdict, green_pen_pdf, max_score=5, hidden=new_cv_doc.hidden_text)

    return final_verdict, final_verdict_no_sceptic, sp_effect, green_pen_pdf

def closed_loop(
    cv_path: str | Path,
    roster: str,
    rewrite_provider: Provider,
    out_dir: str | Path,
    initial_verdict: CouncilVerdict | None = None,
    job_path: str | Path | None = None
) -> dict:
    """Executes the closed loop, including PDF annotations."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(cv_path).stem

    ###--- CHECKPOINT 1: Ingestion & Setup ---
    t0 = time.perf_counter()
    ###

    cv_doc, job_doc = _execute_ingestion(cv_path, job_path)
    if not cv_doc:
        return {}  # Failsafe exit if unreadable or CJK content detected

    ###
    print(f"[1/4] Ingest completed in {time.perf_counter() - t0:.2f}s")
    ###

    ### --- CHECKPOINT 2: Initial Council Evaluation & Red Pen ---
    t_council_1 = time.perf_counter()
    ###

    initial_verdict, red_pen_pdf = _run_initial_evaluation(cv_doc, job_doc, roster, cv_path, stem, out_dir, initial_verdict)

    ###
    print(f"[2/4] Initial council + Red Pen PDF done in {time.perf_counter() - t_council_1:.2f}s")
    ###
    
    ### --- CHECKPOINT 3: The Rewriter ---
    t_rewrite = time.perf_counter()
    ###
    
    try:
        rewrite_result, clean_pdf_path = _execute_rewrite_and_save(
            cv_doc, initial_verdict, rewrite_provider, job_doc, stem, out_dir
        )
    except ProviderError as e:
        print(f"rewrite failed: {e}")
        return {}

    ###
    print(f"[3/4] Rewrite engine (chunking/API calls) completed in {time.perf_counter() - t_rewrite:.2f}s")
    ###

    revised_md = rewrite_result["revised_markdown"]
    changes = rewrite_result["changes"]
    
    ### --- CHECKPOINT 4: Final Council Evaluations (Full + No-Sceptic) & Green Pen ---
    t_council_2 = time.perf_counter()
    ###

    final_verdict, final_verdict_no_sceptic, sp_effect, green_pen_pdf = _run_final_evaluation(
        clean_pdf_path, job_doc, roster, stem, out_dir
    )

    ###
    print(f"[4/4] Final councils + Green Pen PDF done in {time.perf_counter() - t_council_2:.2f}s")
    ###

    return {
        "initial_verdict": initial_verdict,
        "final_verdict": final_verdict,
        "final_verdict_no_sceptic": final_verdict_no_sceptic,
        "self_preference_effect": sp_effect,
        "changes": changes,
        "revised_markdown": revised_md,
        "red_pen_path": red_pen_pdf,
        "clean_pdf_path": clean_pdf_path,
        "green_pen_path": green_pen_pdf
    }
