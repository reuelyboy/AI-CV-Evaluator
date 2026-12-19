"""Split a CV into canonical sections via an alias map.
Only headings that match SECTION_ALIASES create a section boundary.
Unmatched headding-shaped lines are reported so the map can be extended,
rather than fragementing the document into dozens of junk sections.
"""

import re

from .schema import DocumentSection

SECTION_ALIASES: dict[str, str] = {
    # summary
    "professional profile": "summary", "personal profile": "summary",
    "profile": "summary", "summary": "summary", "career objective": "summary",
    "objective": "summary", "about me": "summary", "personal statement": "summary",
    # skills
    "key skills": "skills", "professional skills": "skills", "skills": "skills",
    "technical skills": "skills", "core competencies": "skills",
    "competencies": "skills", "areas of expertise": "skills",
    "skills and competencies": "skills", "computer skills": "skills",
    # education
    "education": "education", "education and qualifications": "education",
    "educational information": "education", "qualifications": "education",
    "academic background": "education", "academic history": "education",
    "tertiary": "education", "tertiary qualification": "education",
    "tertiary qualifications": "education", "high school": "education",
    "secondary": "education", "secondary education": "education",
    # experience
    "work experience": "experience", "career summary": "experience",
    "experience": "experience", "professional experience": "experience",
    "employment history": "experience", "employment": "experience",
    "career history": "experience", "work history": "experience",
    # other
    "personal details": "personal", "personal information": "personal",
    "certifications": "certifications", "certificates": "certifications",
    "licences": "certifications", "licenses": "certifications",
    "certifications and training": "certifications", "training and certifications": "certifications",
    "projects": "projects", "portfolio": "projects", 
    "publications": "publications", "research": "publications",
    "awards": "awards", "achievements": "awards", "honours": "awards",
    "languages": "languages", "language proficiency": "languages",
    "languages proficiency": "languages", "interests": "interests",
    "hobbies": "interests", "extracurricular activities": "interests",
    "hobbies and interests": "interests", "interests and hobbies": "interests",
    "references": "references", "referees": "references",
    "personality attributes": "attributes", "attributes": "attributes",
    "personal qualities": "attributes",
    # Added after batch2-4. The original map encoded American/British CV
    # conventions, so it silently failed on the South African variants:
    # senior_sa found ZERO sections because it uses "Leadership Statement"
    # and "Career Experience". A segmenter that degrades on one region would
    # confound the very bias the batch exists to measure.
    "professional summary": "summary", "leadership statement": "summary",
    "career profile": "summary", "executive summary": "summary",
    "core skills": "skills", "capabilities": "skills",
    "skills and technologies": "skills", "key skills and competencies": "skills",
    "career experience": "experience", "relevant experience": "experience",
    "selected projects": "projects", "key projects": "projects",
    "education and recognition": "education", "education and training": "education",
    "additional": "additional", "additional information": "additional",
    "affiliations": "affiliations", "memberships": "affiliations",
    "volunteer services": "volunteering", "voluntary and part time": "volunteering",
    "volunteering": "volunteering",
}

#Job listings use a different vocabulary. Kept separate so headings like "Key Responsibilities" - which appear
#inside CV experience sections - only act as section boundaries when the document is a listing.
JOB_SECTION_ALIASES: dict[str, str] = {
    "about us": "about", "about the company": "about",
    "the role": "role", "role overview": "role", "job description": "role",
    "key responsibilities": "responsibilities", "responsibilities": "responsibilities",
    "essential requirements": "requirements", "requirements": "requirements",
    "essential": "requirements", "qualifications": "requirements",
    "desirable not essential": "desirable", "desirable": "desirable", "nice to have": "desirable",
    "what we offer": "offer", "benefits": "offer", 
    "how to apply": "apply",
    #real world postings (LinkedIn style)
    "about the job": "about", "about the company": "about",
    "about the role": "role",
    "what you ll be doing": "responsibilities", "what you ll do": "responsibilities",
    "your responsibilities": "responsibilities",
    "what you ll need": "requirements", "what we re looking for": "requirements",
    "job specification": "requirements", "key attributes and competencies": "requirements",
    "skills and experience": "requirements",
    "bonus points": "desirable", "preferred qualifications": "desirable",
    "why join us": "offer", "perks": "offer",
    "location": "location", "closing date": "closing",
    "additional information": "additional",
}

EXPECTED_CV_SECTIONS = ("summary", "skills", "education", "experience")

def heading_key(line: str) -> str:
    key = line.replace("&", " and ").lower()
    key = re.sub(r"[^a-z0-9 ]+", " ", key)
    key = re.sub(r"\s+", " ", key).strip()
    # Drop section numbering: "1 Profile" and "2 Work Experience" (Riaan Goven)
    # are the same headings as "Profile" and "Work Experience".
    return re.sub(r"^\d+ ", "", key)

def looks_like_heading(line: str) -> bool:
    s = line.strip()
    if not (2 <= len(s) <= 60) or len(s.split()) > 6:
        return False
    if s.endswith((",", ";", ".")) or s.startswith(("\u2022", "-", "*")):
        return False
    if ":" in s and s.split(":", 1)[1].strip():
        return False
    words = [w for w in s.split() if w]
    if not any(c.isalpha() for c in s):
        return False
    if s.isupper():
        return True
    capitalised = sum(1 for w in words if w[:1].isupper())
    return capitalised >= max(1, len(words) - 2)

def segment(clean_text: str, aliases: dict[str, str] | None = None) -> tuple[list[DocumentSection], list[str]]:
    aliases = aliases or SECTION_ALIASES
    lines = clean_text.split("\n")
    unknown: list[str] = []
    blocks: list[tuple[str, str, list[str]]] = [("header", "", [])]

    for line in lines:
        stripped = line.strip()
        if stripped and looks_like_heading(stripped):
            canonical = aliases.get(heading_key(stripped))
            if canonical:
                blocks.append((canonical, stripped, []))
                continue
            if stripped not in unknown:
                unknown.append(stripped)
        blocks[-1][2].append(line)

    sections = [
        DocumentSection(canonical=c, heading=h, text="\n".join(body).strip())
        for c, h, body in blocks
        if "\n".join(body).strip()
    ]
    return sections, unknown
