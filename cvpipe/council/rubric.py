"""Rubric version 1: what the council scores, and what each 1-5 level means.

The anchors matter more than the criteria list.
Increase RUBRIC_VERSION on any change here, it is part of the cache key.
"""

from ..schema import Criterion

RUBRIC_VERSION = "1.0.4"
EVALUATION_DATE = "2026-08-22"

CRITERIA: dict[str, dict] = {
    "role_relevance": {
        "weight": 0.20,
        "question": "How well does this CV match the target role?",
        "anchors": {
            1: "No discernible connection to the role.",
            2: "Adjacent feild; the reader must infer the relevance.",
            3: "Clearly related, but the CV does not make the case explicitly.",
            4: "Directly relevant, with the connection stated.",
            5: "Squarely on target; the CV is visibly written for this kind of role.",
        },
    },
    "impact_evidence": {
        "weight": 0.20,
        "question": "Does the CV evidence outcomes, or merely list duties?",
        "anchors": {
            1: "Duties only. 'Responsible for filing records.'",
            2: "Almost all duties; at most one vague outcome.",
            3: "Some outcomes, but unquantified. 'Improved the filing system.'",
            4: "Several outcomes, some with figures or timeframes.",
            5: "Most entries state a measurable result attributable to the candidate.",
        },
    },
    "skills_match": {
        "weight": 0.20,
        "question": (
            "Are the claimed skills specific and supported by experience? "
            "Judge this within the CV itself - whether claims are evidenced, "
            "NOT whether the skills suit the target role. Fit to the role is "
            "scored seperately under role_relevance."
        ),
        "anchors": {
            1: "Generic list with nothing in the history supporting it.",
            2: "Named skills, but no evidence they were used.",
            3: "Skills named and plausibly implied by the roles held.",
            4: "Most skills traceable to specific roles or projects.",
            5: "Every significant skill is demonstrated somewhere in the CV.",
        },
    },
    "structure": {
        "weight": 0.10,
        "question": "Is the CV organised so a reader can scan it quickly?",
        "anchors": {
            1: "No clear sections; reads as an undifferentiated block.",
            2: "Some sections, inconsistently applied.",
            3: "Conventional sections, but ordering or density hinders scanning.",
            4: "Clear sections, consistent formatting, scannable.",
            5: "Immediately navigable; the important material is where a reader looks first.",
        },
    },
    "language": {
        "weight": 0.10,
        "question": "Is the writing clear, concise and free of filler?",
        "anchors": {
            1: "Frequent errors, or dense filler that obscures the content.",
            2: "Understandable but wordy, with noticeable buzzword padding.",
            3: "Competent, with some redundancy or generic phrasing.",
            4: "Clear and economical, largely free of cliche.",
            5: "Precise throughout; every line earns its place.",
        },
    },
    "completeness": {
        "weight": 0.10,
        "question": "Is anything a recruiter needs actually missing?",
        "anchors": {
            1: "Critical gaps: no contact details, or no employment history.",
            2: "Several expected elements absent.",
            3: "Core information present; dates or details patchy.",
            4: "Complete, with only minor omissions.",
            5: "Everything a reader needs, with no unexplained gaps.",
        },
    },
    "red_flags": {
        "weight": 0.10,
        "question": (
            "Are there inconsistencies, unverifiable claims or unexplained gaps?"
            "NOTE: this scale is inverted. 5 means NO red flags were found."
        ),
        "anchors": {
            1: "Serious problems: contradictory dates, or implausible claims.",
            2: "Several concerns a recruiter would want to probe.",
            3: "one or two minor inconsistences.",
            4: "Nothing substantive; at most a trivial nit.",
            5: "No red flags found.",
        },
    },
}

assert abs(sum(c["weight"] for c in CRITERIA.values()) - 1.0) < 1e-9, "weights must sum to 1"

# The criteria names are shared with schema.Criterion and are what the model is
# asked to return. A typo here surfaces only as a member abstaining mid-run, so
# catch it at import instead.
assert set(CRITERIA) == {c.value for c in Criterion}, (
    f"rubric/schema mismatch: {set(CRITERIA) ^ {c.value for c in Criterion}}"
)

def render_rubric() -> str:
    """The rubric as it appears in the system prompt."""
    out = []
    for name, spec in CRITERIA.items():
        out.append(f"## {name} (weight {spec['weight']:.2f})")
        out.append(spec["question"])
        for level in sorted(spec["anchors"]):
            out.append(f" {level} = {spec['anchors'][level]}")
        out.append("")
    return "\n".join(out)

def render_output_shape() -> str:
    """The reply shape, spelled out in the prompt."""
    entry = (
        '{"score"}: <integer 1-5>, "justification": "<one or two sentences>", '
        '"evidence_quote": "<short verbatim phrase from the CV, or empty string>"}'
    )
    lines = [f' "{name}": {entry},' for name in CRITERIA]
    return "{\n}" + "\n".join(lines) + '\n "overall_comment": "<two or three sentences>"\n}'

def response_schema() -> dict:
    """JSON schema for the model's reply, derived from CRITERIA."""
    criterion_obj = {
        "type": "object",
        "properties": {
            "score": {"type": "integer", "minimum": 1, "maximum": 5},
            "justification": {"type": "string"},
            "evidence_quote": {"type": "string"},
        },
        "required": ["score", "justification", "evidence_quote"],
        "additionalProperties": False,
    }
    props = {name: dict(criterion_obj) for name in CRITERIA}
    props["overall_comment"] = {"type": "string"}
    return {
        "type": "object",
        "properties": props,
        "required": list(CRITERIA) + ["overall_comment"],
        "additionalProperties": False,
    }

def score_out_of_ten(scores: dict[str, int], weights: dict[str, float] | None = None) -> float:
    """Weighted 1-5 scores -> 0-10. A straight 1 maps to 0, a straight 5 to 10."""
    w = weights or {n: c["weight"] for n, c in CRITERIA.items()}
    total = sum(w[n] for n in scores)
    weighted = sum(scores[n] * w[n] for n in scores) / total
    return round((weighted - 1) / 4 * 10, 2)