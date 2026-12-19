"""Council aggregation: member verdicts to one CouncilVerdict.

Pure arithmetic and no LLM anywhere."""

from datetime import datetime, timezone
from statistics import median, pstdev

from ..schema import CouncilVerdict, MemberVerdict
from .rubric import CRITERIA, score_out_of_ten

COUNCIL_VERSION = "1.0.0"

# Dispersion of member overalls (population sd, 0-10 scale) -> confidence
HIGH_MAX = 0.75
MEDIUM_MAX = 1.75

def member_overall(verdict: MemberVerdict, weights: dict[str, float] | None = None) -> float:
    """One member's 0-10 score under its own weight profile."""
    merged = {name: spec["weight"] for name, spec in CRITERIA.items()}
    merged.update(weights or {})
    return score_out_of_ten({s.criterion.value: s.score for s in verdict.scores}, merged)

def aggregate(
        doc_id: str, 
        verdicts: list[MemberVerdict],
        member_weights: dict[str, dict[str, float]] | None = None,
        job_id: str | None = None,
) -> CouncilVerdict:
    member_weights = member_weights or {}
    active = [v for v in verdicts if not v.abstained]
    if not active:
        raise ValueError("every member abstained; no score can be produced")

    overalls = [member_overall(v, member_weights.get(v.member_id)) for v in active]

    criterion_scores: dict[str, float] = {}
    criterion_dispersion: dict[str, float] = {}
    for name in CRITERIA:
        raw = [s.score for v in active for s in v.scores if s.criterion.value == name]
        criterion_scores[name] = float(median(raw))
        criterion_dispersion[name] = round(pstdev(raw), 3) if len(raw) > 1 else 0.0

    dispersion = round(pstdev(overalls), 3) if len(overalls) > 1 else 0.0
    abstained = len(verdicts) - len(active)
    if dispersion <= HIGH_MAX and abstained == 0:
        confidence = "high"
    elif dispersion <= MEDIUM_MAX and abstained <=1:
        confidence = "medium"
    else:
        confidence = "low"

    return CouncilVerdict(
        doc_id=doc_id,
        job_id=job_id,
        council_version=COUNCIL_VERSION,
        score_out_of_10=round(median(overalls), 2),
        criterion_scores=criterion_scores,
        dispersion=dispersion,
        criterion_dispersion=criterion_dispersion,
        confidence=confidence,
        members=verdicts,
        abstained_count=abstained,
        evaluated_at=datetime.now(timezone.utc),
    )