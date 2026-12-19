"""
Unit tests for the CV rewriter pipeline.
Run via: pytest tests/test_rewriter.py -v
"""
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from cvpipe.rewriter import ( 
    _get_job_text, 
    _build_prompts, 
    _map_critiques,
    save_as_pdf, 
    _calculate_budget, 
    _execute_single_pass, 
    _format_critiques,
    _chunk_text,
    _execute_ingestion,
    _execute_section_by_section,
    _calculate_budget,
    format_council_feedback,
    closed_loop,
    rewrite_cv
)
from cvpipe.council.providers import ProviderError, Completion

# =====================================================================
# Fakes & Mocks
# =====================================================================

class FakeProvider:
    """Simulates GroqProvider for local, deterministic testing."""
    name = "fake"
    model_id = "fake-model"

    def __init__(self, should_fail=False):
        self.should_fail = should_fail
        self.options = {"max_tokens": 2048}

    def complete(self, system: str, user: str, schema: dict | None = None) -> Completion:
        if self.should_fail:
            raise ProviderError("Output truncated at max_tokens")
        
        payload = {
            "changes": [{"description": "Optimized bullet points", "criterion": "impact_evidence"}],
            "revised_markdown": "Fake rewritten markdown."
        }
        return Completion(
            text=json.dumps(payload),
            model_id=self.model_id,
            latency_ms=150
        )

    @staticmethod
    def _estimate_tokens(*texts: str) -> int:
        return sum(len(t) // 4 for t in texts) + 32


def make_mock_doc(text="Standard text", hidden="Hidden metadata", sections=None):
    """Generates a mock ExtractedDocument."""
    doc = MagicMock()
    doc.clean_text = text
    doc.hidden_text = hidden
    doc.doc_id = "doc_123"
    doc.sections = sections or []
    return doc


def make_mock_section(heading, text, canonical="general"):
    """Generates a mock DocumentSection."""
    sec = MagicMock()
    sec.heading = heading
    sec.text = text
    sec.canonical = canonical
    return sec


def make_mock_verdict(scores=None):
    """Generates a mock CouncilVerdict with specific scores."""
    verdict = MagicMock()
    member = MagicMock()
    member.abstained = False
    member.member_id = "hr"
    
    critique_list = []
    for s in (scores or []):
        critique = MagicMock()
        critique.score = s
        critique.criterion.value = "impact"
        critique.justification = "Lacks metrics"
        critique.evidence_quote = ""
        critique_list.append(critique)
        
    member.scores = critique_list
    verdict.members = [member]
    verdict.score_out_of_10 = 5.0
    return verdict


# =====================================================================
# Test Suite
# =====================================================================

def test_chunk_text_round_trip():
    """Tests that text splits correctly by double and single newlines and fits the max_chars limit."""
    # 1. Under limit: returns as single chunk
    short_text = "This is a short section."
    assert len(_chunk_text(short_text, max_chars=6000)) == 1

    # 2. Split by double newlines
    long_text = ("A" * 4000) + "\n\n" + ("B" * 3000)
    chunks = _chunk_text(long_text, max_chars=6000)
    assert len(chunks) == 2
    assert chunks[0] == "A" * 4000
    assert chunks[1] == "B" * 3000

    # 3. Fallback to single newlines if double fails
    single_nl_text = ("A" * 4000) + "\n" + ("B" * 3000)
    chunks = _chunk_text(single_nl_text, max_chars=6000)
    assert len(chunks) == 2


def test_format_council_feedback():
    """Validates that only scores <= 3 are extracted for the rewriter."""
    verdict = make_mock_verdict(scores=[2, 4, 3, 5])
    feedback = format_council_feedback(verdict)
    
    assert "HR FEEDBACK" in feedback
    # Should contain exactly two critiques (the 2 and the 3)
    assert feedback.count("* impact") == 2 


@patch("cvpipe.rewriter.ingest")
def test_unreadable_and_cjk_guards(mock_ingest):
    """Validates that ingestion returns None for unreadable or CJK content, aborting the loop."""
    # Test Unreadable
    mock_ingest.return_value = (make_mock_doc(text="Garbage [unreadable] data"), [])
    cv_doc, job_doc = _execute_ingestion("cv.pdf", None)
    assert cv_doc is None

    # Test CJK: warnings live on the document; ingest()'s second value is DocumentFeatures
    cjk_doc = make_mock_doc(text="Normal text")
    cjk_doc.warnings = ["61% of letters are CJK - the local llama3.1:8b seats are not reliable"]
    mock_ingest.return_value = (cjk_doc, None)
    cv_doc, job_doc = _execute_ingestion("cv.pdf", None)
    assert cv_doc is None

    # A clean English CV must pass straight through
    clean_doc = make_mock_doc(text="Normal text")
    clean_doc.warnings = []
    mock_ingest.return_value = (clean_doc, None)
    cv_doc, job_doc = _execute_ingestion("cv.pdf", None)
    assert cv_doc is clean_doc


@patch("cvpipe.rewriter._execute_ingestion")
@patch("cvpipe.rewriter._run_initial_evaluation")
def test_closed_loop_provider_error_handling(mock_eval, mock_ingest):
    """Validates that a ProviderError during rewrite_cv gracefully returns an empty dict."""
    cv_doc = make_mock_doc()
    mock_ingest.return_value = (cv_doc, None)
    mock_eval.return_value = (make_mock_verdict(), Path("fake.pdf"))
    
    provider = FakeProvider(should_fail=True)
    
    # Should catch the ProviderError and return {}
    result = closed_loop("fake.pdf", "hr", provider, "out/")
    assert result == {}

@patch("cvpipe.rewriter.ingest")
@patch("cvpipe.rewriter.annotate_pdf")
@patch("cvpipe.rewriter.save_as_pdf")
@patch("cvpipe.rewriter.run_council")
@patch("cvpipe.rewriter.aggregate")
@patch("cvpipe.rewriter.CouncilMember.from_file")
@patch("cvpipe.rewriter._execute_ingestion")
def test_closed_loop_passes_hidden_to_annotate(
    mock_ingest, mock_member, mock_aggregate, mock_council, mock_save, mock_annotate, mock_final_ingest
):
    """Ensures closed_loop passes the hidden_text layer to annotate_pdf for both red and green pens."""
    cv_doc = make_mock_doc(hidden="Hidden Layer 1")
    new_cv_doc = make_mock_doc(hidden="Hidden Layer 2")

    mock_ingest.return_value = (cv_doc, None)
    mock_final_ingest.return_value = (new_cv_doc, None)
    
    # First ingestion returns initial CV, second ingestion (inside _run_final_evaluation) returns new CV
    
    
    mock_council.return_value = make_mock_verdict()
    mock_aggregate.return_value = make_mock_verdict()
    
    provider = FakeProvider()
    result = closed_loop("fake.pdf", "hr,sceptic", provider, "out/")
    
    assert result != {}
    assert mock_annotate.call_count == 2
    
    # Initial Red Pen call
    _, initial_kwargs = mock_annotate.call_args_list[0]
    assert initial_kwargs["hidden"] == "Hidden Layer 1"
    
    # Final Green Pen call
    _, final_kwargs = mock_annotate.call_args_list[1]
    assert final_kwargs["hidden"] == "Hidden Layer 2"
    assert final_kwargs["max_score"] == 5


def test_static_data_bypass():
    """Validates that 'header' and 'references' bypass the LLM entirely."""
    sec1 = make_mock_section("Header", "James Hofmeyr\njames@uct.ac.za", canonical="header")
    sec2 = make_mock_section("References", "Mr. Smith: 555-0100")
    sec3 = make_mock_section("Experience", "Did some work.")
    
    cv_doc = make_mock_doc(sections=[sec1, sec2, sec3])
    provider = FakeProvider()
    
    # Monitor the provider's complete method
    provider.complete = MagicMock(wraps=provider.complete)
    
    result = _execute_section_by_section(
        cv_doc=cv_doc,
        section_critiques={"Experience": []},
        general_critiques=[],
        job_text=None,
        provider=provider,
        schema={}
    )
    
    # The provider should only be called ONCE (for the Experience section)
    provider.complete.assert_called_once()
    
    md = result["revised_markdown"]
    assert "James Hofmeyr" in md
    assert "Mr. Smith" in md
    assert "Fake rewritten markdown" in md


@patch("cvpipe.rewriter._execute_single_pass")
@patch("cvpipe.rewriter._execute_section_by_section")
def test_dynamic_router(mock_section_by_section, mock_single_pass):
    """Tests that the dynamic router switches paths based on the SAFE_BUDGET_LIMIT."""
    doc = make_mock_doc()
    verdict = make_mock_verdict()
    provider = FakeProvider()
    
    # 1. Test Single Pass (< 7500 limit)
    with patch("cvpipe.rewriter._calculate_budget", return_value=(1000, 2000, 3000)):
        rewrite_cv(doc, verdict, provider)
        mock_single_pass.assert_called_once()
        mock_section_by_section.assert_not_called()
        
    mock_single_pass.reset_mock()
    
    # 2. Test Section-by-Section Fallback (> 7500 limit)
    with patch("cvpipe.rewriter._calculate_budget", return_value=(6000, 2500, 8500)):
        rewrite_cv(doc, verdict, provider)
        mock_single_pass.assert_not_called()
        mock_section_by_section.assert_called_once()

def test_save_as_pdf_success(tmp_path):
    """Validates HTML wrapping and PDF generation when weasyprint is available."""
    out_pdf = tmp_path / "test.pdf"
    
    with patch("cvpipe.rewriter.HTML") as mock_html, patch("cvpipe.rewriter.markdown.markdown", return_value="<p>Converted</p>"):
        mock_html_instance = MagicMock()
        mock_html.return_value = mock_html_instance
        
        save_as_pdf("# Resume", out_pdf)
        
        # Verify markdown conversion was called
        mock_html.assert_called_once()
        # Verify CSS and HTML wrapping
        call_string = mock_html.call_args[1]["string"]
        assert "<p>Converted</p>" in call_string
        assert "font-family: Arial" in call_string
        # Verify PDF write was called with the correct path
        mock_html_instance.write_pdf.assert_called_once_with(str(out_pdf))

def test_save_as_pdf_skip_missing_weasyprint(tmp_path, capsys):
    """Validates graceful exit when weasyprint (HTML) is unavailable."""
    out_pdf = tmp_path / "test.pdf"
    
    # Simulate HTML import failing (setting it to None as cvpipe/rewriter.py does on Exception)
    with patch("cvpipe.rewriter.HTML", new=None):
        save_as_pdf("# Resume", out_pdf)
        
        assert not out_pdf.exists()
        captured = capsys.readouterr()
        assert "PDF export skipped" in captured.out

def test_calculate_budget():
    """Validates token math and dynamic max_tokens allocation."""
    provider = FakeProvider()
    schema = {"fake": "schema"}
    
    # FakeProvider estimator logic: sum(len(t) // 4 for t in texts) + 32
    sys_prompt = "A" * 40 # 10 tokens
    usr_prompt = "B" * 40 # 10 tokens
    
    # 1. Clamped to minimum (1500)
    cv_short = "C" * 4 # 1 token + 32 base = 33. Output alloc = 33 * 3 + 800 = 899 -> clamped to 1500
    inp, alloc, tot = _calculate_budget(provider, sys_prompt, usr_prompt, schema, cv_short)
    assert alloc == 1500
    assert tot == inp + 1500
    
    # 2. Inside the dynamic range
    cv_mid = "C" * 1200 # 300 tokens + 32 base = 332. Output alloc = 332 * 3 + 800 = 1796
    inp, alloc, tot = _calculate_budget(provider, sys_prompt, usr_prompt, schema, cv_mid)
    assert alloc == 1796
    
    # 3. Clamped to maximum (4000)
    cv_long = "C" * 16000 # 4000 tokens + 32 base = 4032. Output alloc = 4032 * 3 + 800 = 12896 -> clamped to 4000
    inp, alloc, tot = _calculate_budget(provider, sys_prompt, usr_prompt, schema, cv_long)
    assert alloc == 4000

def test_execute_single_pass():
    """Validates that max_tokens is temporarily overridden and restored safely."""
    provider = FakeProvider()
    provider.options = {"max_tokens": 1024, "temperature": 0.0}
    
    # Spy on the complete method to intercept the API call execution
    provider.complete = MagicMock(wraps=provider.complete)
    
    result = _execute_single_pass(
        provider=provider,
        system_prompt="sys",
        user_prompt="user",
        schema={"key": "val"},
        allocated_max_tokens=3000
    )
    
    provider.complete.assert_called_once()
    assert result["changes"][0]["description"] == "Optimized bullet points"
    
    # Verify the options state was safely restored by the finally block
    assert provider.options["max_tokens"] == 1024

def test_format_critiques():
    """Validates the internal section critique formatting logic."""
    score1 = MagicMock()
    score1.score = 2
    score1.criterion.value = "impact"
    score1.justification = "Needs numbers."
    
    score2 = MagicMock()
    score2.score = 3
    score2.criterion.value = "language"
    score2.justification = "Too wordy."
    
    tuples = [("reviewer_1", score1), ("reviewer_1", score2), ("reviewer_2", score1)]
    formatted = _format_critiques(tuples)
    
    assert "--- REVIEWER_1 FEEDBACK ---" in formatted
    assert "--- REVIEWER_2 FEEDBACK ---" in formatted
    assert formatted.count("Needs numbers.") == 2

def test_get_job_text():
    """Validates that job text is correctly extracted from sections or falls back to full text."""
    # 1. Job doc with explicit requirements and responsibilities sections
    job_doc_structured = make_mock_doc(text="Full raw text.")
    # Mock the .section() method to return strings instead of MagicMocks
    job_doc_structured.section.side_effect = lambda canonical: {
        "requirements": "Must know Python.",
        "responsibilities": "Write robust code."
    }.get(canonical, "")
    
    extracted = _get_job_text(job_doc_structured)
    assert "Must know Python." in extracted
    assert "Write robust code." in extracted
    assert "Full raw text." not in extracted
    
    # 2. Job doc with no matching canonical sections (fallback to clean_text)
    job_doc_unstructured = make_mock_doc(text="We need a great developer.")
    job_doc_unstructured.section.return_value = ""
    assert _get_job_text(job_doc_unstructured) == "We need a great developer."
    
    # 3. No job doc provided
    assert _get_job_text(None) is None

def test_build_prompts():
    """Validates that the correct system and user prompts are selected based on job text presence."""
    # 1. With a job description (Job-targeted rewrite)
    sys_job, user_job = _build_prompts("Target Job", "CV Content", "Critique")
    assert "target job description" in sys_job.lower()
    assert "[TARGET JOB DESCRIPTION]" in user_job
    
    # 2. Without a job description (General rewrite)
    sys_gen, user_gen = _build_prompts(None, "CV Content", "Critique")
    assert "overall professional impact" in sys_gen.lower()
    assert "[TARGET JOB DESCRIPTION]" not in user_gen

def test_map_critiques():
    """Validates that council critiques are correctly mapped to CV sections using squashed evidence quotes."""
    sec_exp = make_mock_section("Experience", "Developed a Python microservice.", canonical="experience")
    cv_doc = make_mock_doc(sections=[sec_exp])
    
    # Construct a mock verdict with one matching quote and one orphaned quote
    verdict = MagicMock()
    member = MagicMock()
    member.abstained = False
    member.member_id = "reviewer_1"
    
    # Critique 1: Has an exact matching quote (ignoring case/punctuation via squash)
    score_match = MagicMock()
    score_match.score = 2
    score_match.evidence_quote = "developed a python microservice"
    
    # Critique 2: Quote does not exist in the CV
    score_orphan = MagicMock()
    score_orphan.score = 3
    score_orphan.evidence_quote = "led a team of ten"
    
    member.scores = [score_match, score_orphan]
    verdict.members = [member]
    
    section_critiques, general_critiques = _map_critiques(verdict, cv_doc)
    
    # Verify the matching quote was mapped to the Experience section
    assert len(section_critiques["Experience"]) == 1
    assert section_critiques["Experience"][0][1].evidence_quote == "developed a python microservice"
    
    # Verify the orphaned quote was safely pushed to general feedback
    assert len(general_critiques) == 1
    assert general_critiques[0][1].evidence_quote == "led a team of ten"