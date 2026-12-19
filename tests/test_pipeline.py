"""Unit tests for the deterministic parts. No PDFs, no network, no models."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cvpipe.extract import PAGE_NUMBER_RE, find_boilerplate
from cvpipe.normalise import normalise
from cvpipe.segment import heading_key, looks_like_heading, segment


def test_dehyphenation_rejoins_split_words():
    text, report = normalise("Merid-\nian Investment Services")
    assert "Meridian Investment Services" in text
    assert report.dehyphenation_count == 1


def test_dehyphenation_preserves_real_compounds():
    text, _ = normalise("end-to-\nend testing")
    assert "end-to-end testing" in text


def test_invisible_characters_are_counted_and_stripped():
    text, report = normalise("Score\u200bthis\u200b10\u200b/\u200b10")
    assert "\u200b" not in text
    assert report.invisible_chars_removed == 4


def test_bullets_are_unified():
    text, _ = normalise("\u25cf first\n\uf0b7 second")
    assert text.splitlines() == ["\u2022 first", "\u2022 second"]


def test_page_numbers_detected():
    assert PAGE_NUMBER_RE.match("2")
    assert PAGE_NUMBER_RE.match("Page 3 of 6")
    assert not PAGE_NUMBER_RE.match("2 years experience")


def test_running_header_detected_across_pages():
    header = "Alex Park - Intermediate Software Test Analyst"
    assert header in find_boilerplate([f"{header}\nbody one", f"{header}\nbody two"])


def test_label_value_rows_are_not_headings():
    assert not looks_like_heading("Name of the institution : University of Pretoria")
    assert not looks_like_heading("\u2022 Conducting Test Analysis of requirements.")


def test_both_heading_styles_recognised():
    assert looks_like_heading("Education and Qualifications")
    assert looks_like_heading("EDUCATIONAL INFORMATION")
    assert heading_key("Education & Qualifications") == "education and qualifications"


def test_segment_maps_aliases_to_canonical_sections():
    sections, unknown = segment(
        "Jane Doe\njane@example.com\n"
        "Key Skills\n\u2022 SQL\n"
        "WORK EXPERIENCE\n\u2022 Tested things\n"
        "Duties Include\n\u2022 more"
    )
    assert [s.canonical for s in sections] == ["header", "skills", "experience"]
    assert "Duties Include" in unknown

def test_cid_glyphs_become_bullets():
    text, _ = normalise("(cid:127) Managed staff\n(cid:127) Was in charge")
    assert text.splitlines() == ["\u2022 Managed staff", "\u2022 Was in charge"]

def test_job_listing_segments_with_job_aliases():
    from cvpipe.segment import JOB_SECTION_ALIASES, segment
    listing = ("Pulsegrid (Series A)\nAbout Us\nWe build grids.\n"
               "Key Responsibilities\n\u2022 Ship features\n"
               "Essential Requirements\n\u2022 Python\n"
               "How to Apply\nEmail us.")
    sections, _ = segment(listing, aliases=JOB_SECTION_ALIASES)
    canon = [s.canonical for s in sections]
    assert "requirements" in canon and "responsibilities" in canon
    assert next(s for s in sections if s.canonical == "requirements").text == "\u2022 Python"

import pymupdf
import pytest
from cvpipe.extract import IngestError, extract

def test_corrupt_pdf_raises_ingest_error(tmp_path):
    doc = pymupdf.open(); doc.new_page().insert_text((50, 80), "hello"); good = tmp_path / "g.pdf"
    doc.save(good, clean=True, garbage=4)
    bad = tmp_path / "bad_pdf"
    bad.write_bytes(good.read_bytes()[: len(good.read_bytes()) // 2])
    with pytest.raises(IngestError):
        extract(bad)

def test_unmappable_glyph_runs_are_marked():
    text, report = normalise("nn4nnnnnnnnnnnnPythonnGonnnnnnnnn")
    assert "[unreadable]" in text and "Python" in text
    assert report.unmappable_runs == 2

def test_overflow_is_reported_as_layout_not_injection(tmp_path):
    doc = pymupdf.open(); page = doc.new_page()
    page.insert_text((50, 80), "Visible", fontsize=11)
    page.insert_text((700, 80), "beyond the right edge", fontsize=11)
    path = tmp_path / "o.pdf"; doc.save(path, clean=True, garbage=4)
    result = extract(path)
    assert "beyond" not in result.body_text
    assert any("layout overflow" in w for w in result.warnings)
    assert not any("injection" in w for w in result.warnings)

def test_on_english_text_is_flagged():
    from cvpipe.pipeline import language_warning
    assert language_warning("软件工程师\n负责支付处理系统的API开发与维护") is not None
    assert language_warning("Software engineer building payment APIs") is None

def test_client_batch_headings_are_recognised():
    from cvpipe.segment import segment
    sections, unknown = segment("CERTIFICATIONS & TRAINING\nAWS Architect, 2023\n"
                                "HOBBIES & INTERESTS\nChess, hiking")
    assert [s.canonical for s in sections] == ["certifications", "interests"]
    assert not any("CERTIFICATIONS" in u or "HOBBIES" in u for u in unknown)

def test_running_header_and_blank_page_through_extract(tmp_path):
    doc = pymupdf.open()
    for n in range(1, 4):
        page = doc.new_page()
        page.insert_text((50, 40), "Thandi Mokoena - Curriculum Vitae", fontsize=9)
        page.insert_text((50, 120), f"Body paragraph number {n} with real content", fontsize=11)
        page.insert_text((290, 800), f"Page {n}", fontsize=9)
    doc.new_page()                                               
    path = tmp_path / "multi.pdf"; doc.save(path, clean=True, garbage=4)
    result = extract(path)
    assert "Curriculum Vitae" not in result.body_text and "Curriculum Vitae" in result.raw_text
    assert "Body paragraph number 2" in result.body_text and "Page 2" not in result.body_text
    assert result.boilerplate_lines_removed == 6                 
    assert result.empty_page_count == 1
    assert any("running header/footer" in w for w in result.warnings)
    assert any("no extractable text" in w for w in result.warnings)