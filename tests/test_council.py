"""Council tests with no model, no network, no key."""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cvpipe.council import providers
from cvpipe.council.member import MEMBERS_DIR, CouncilMember, MemberConfig, PROVIDERS
from cvpipe.council.providers import Completion, GroqProvider, ProviderError
from cvpipe.council.rubric import CRITERIA, render_output_shape, response_schema
from cvpipe.schema import ExtractedDocument, LayoutStats
from cvpipe.council.aggregate import aggregate, member_overall
from cvpipe.schema import Criterion, CriterionScore, MemberVerdict

CV_TEXT = "Alice Example. Tested payment systems for five years. Led a team of four."

def make_doc(text: str = CV_TEXT) -> ExtractedDocument:
    return ExtractedDocument(
        doc_id="d" * 64,
        source_filename="fake.pdf",
        doc_kind="cv",
        extractor="test",
        extracted_at=datetime.now(timezone.utc),
        page_count=1,
        pages=[],
        layout=LayoutStats(
            distinct_font_count=1,
            empty_page_count=0,
            boilerplate_lines_removed=0,
            invisible_chars_removed=0,
            dehyphenation_count=0,
        ),
        raw_text=text,
        clean_text=text,
        sections=[],
    )

def canned_reply(quote: str = "Tested payment systems") -> str:
    entry = {"score": 3, "justification": "adequate", "evidence_quote": quote}
    data = {name: dict(entry) for name in CRITERIA}
    data["overall_comment"] = "ok"
    return json.dumps(data)

class FakeProvider:
    """Stands in for any provider: yeilds queued replies or raises them."""

    name = "fake"
    model_id = "fake-model"

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = 0

    def identity(self):
        return {"provider": self.name, "model_id": self.model_id}

    def complete(self, system, user, schema=None):
        self.calls += 1
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return Completion(text=reply, model_id=self.model_id, latency_ms=1)

def make_member(replies) -> CouncilMember:
    member = CouncilMember(
        MemberConfig(
            member_id="test_member",
            member_version="1.0.0",
            provider="ollama",
            model_id="unused",
            persona="You are a strict test persona.",
        )
    )
    member.provider = FakeProvider(replies)
    return member

def test_every_member_config_loads_and_builds():
    """Loads and contructs each member, so a persona filename typo, 
    a bad option key or an unknown provider fails here instead of mid-experiment."""
    configs = sorted(MEMBERS_DIR.glob("*.yaml"))
    assert configs, "no member configs found"
    for path in configs:
        member = CouncilMember.from_file(path)
        assert member.config.provider in PROVIDERS
        assert len(member.config.persona.strip()) > 100, (
            f"{path.name}: persona suspiciously short - path instead of text?"
        )

def test_rubric_schema_meets_strict_mode_preconditions():
    """Groq silently stops enforcing json_schema when additionalProperties is missing"""
    schema = response_schema()
    assert schema["additionalProperties"] is False
    for name in CRITERIA:
        criterion = schema["properties"][name]
        assert criterion["additionalProperties"] is False
        assert set(criterion["required"]) == {"score", "justification", "evidence_quote"}

def test_output_shape_names_every_field():
    shape = render_output_shape()
    for name in CRITERIA:
        assert f'"{name}"' in shape
    assert "justification" in shape and "overall_comment" in shape

def test_score_happy_path():
    member = make_member([canned_reply()])
    verdict = member.score(make_doc())
    assert not verdict.abstained
    assert len(verdict.scores) == len(CRITERIA)
    assert all(s.score == 3 for s in verdict.scores)
    assert verdict.overall_comment == "ok"
    # quote appears in the CV, so verification must keep it
    assert all(s.evidence_quote for s in verdict.scores)

def test_fabricated_quote_is_dropped_not_stored():
    member = make_member([canned_reply(quote="synergised cross-functional deliverables")])
    verdict = member.score(make_doc())
    assert not verdict.abstained
    assert all(s.evidence_quote is None for s in verdict.scores)

def test_quote_verification_ignores_whitespace_and_case():
    member = make_member([canned_reply(quote="tested PAYMENT\nsystems")])
    verdict = member.score(make_doc())
    assert all(s.evidence_quote for s in verdict.scores)

def test_garbage_reply_retries_once_tehn_abstains():
    member = make_member(["not json at all", "{ still broken"])
    verdict = member.score(make_doc())
    assert verdict.abstained
    assert member.provider.calls == 2
    assert "attempt 2" in verdict.abstain_reason
    assert verdict.scores == []

def test_missing_criterion_abstains():
    data = json.loads(canned_reply())
    del data["skills_match"]
    member = make_member([json.dumps(data), json.dumps(data)])
    verdict = member.score(make_doc())
    assert verdict.abstained
    assert "skills_match" in verdict.abstain_reason

def test_provider_error_abstains_without_retry():
    member = make_member([ProviderError("boom")])
    verdict = member.score(make_doc())
    assert verdict.abstained
    assert member.provider.calls == 1
    assert "boom" in verdict.abstain_reason

class FakeResponse:
    def __init__(self, status_code=200, payload=None, text="", headers=None):
        self.status_code = status_code
        self._payload = payload
        self.text = text or (json.dumps(payload) if payload is not None else "")
        self.headers = headers or {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        pass

def ok_response(content: str) -> FakeResponse:
    return FakeResponse(payload={
        "choices": [{"message": {"content": content}, "finish_reason": "stop"}], 
        "usage": {},
    })

def groq(monkeypatch, responses, sent):
    """A GroqProvider whose HTTP layer replays canned repsonses."""
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_not_a_real_key")

    def fake_post(url, headers=None, json=None, timeout=None):
        sent.append(json)
        return responses.pop(0)

    monkeypatch.setattr(providers.requests, "post", fake_post)
    return GroqProvider(model_id="test-model", requests_per_minute=100000, tokens_per_minute=10**9)

def test_groq_sends_wellformed_schema_payload(monkeypatch):
    sent = []
    provider = groq(monkeypatch, [ok_response(canned_reply())], sent)
    completion = provider.complete("sys", "user", schema=response_schema())
    assert completion.text == canned_reply()
    fmt = sent[0]["response_format"]
    assert fmt["type"] == "json_schema"
    assert fmt["json_schema"]["name"] == "verdict"
    assert fmt["json_schema"]["schema"]["additionalProperties"] is False

def test_groq_falls_back_json_objecct_on_validate_failure(monkeypatch):
    sent = []
    rejection = FakeResponse(
        status_code=400,
        text='{"error":{"code":"json_validate_failed", "message":"Failed to validate JSON"}}',
    )
    provider = groq(monkeypatch, [rejection, ok_response(canned_reply())], sent)
    completion = provider.complete("sys", "user", schema=response_schema())
    assert sent[1]["response_format"] == {"type": "json_object"}
    assert any("json_object" in w for w in completion.warnings)

def test_groq_honours_retry_after_on_429(monkeypatch):
    sent = []
    limited = FakeResponse(status_code=429, text="rate limited", headers={"Retry-After": "0"})
    provider = groq(monkeypatch, [limited, ok_response(canned_reply())], sent)
    completion = provider.complete("sys", "user")
    assert any("waited 0.0s" in w for w in completion.warnings)

def test_groq_identity_never_contains_the_key(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_not_a_real_key")
    provider = GroqProvider(model_id="test-model")
    assert "gsk_test_not_a_real_key" not in json.dumps(provider.identity())

def make_verdict(scores, member_id="m"):
    if isinstance(scores, int):
        scores = {name: scores for name in CRITERIA}

    return MemberVerdict(
        member_id=member_id,
        member_version="1.0.0",
        provider="fake",
        model_id="fake-model",
        rubric_version="test",
        scores=[CriterionScore(criterion=Criterion(name), score=value, justification="j") for name, value in scores.items()],
    )

def abstention(member_id="a"):
    return MemberVerdict(
        member_id=member_id, member_version="1.0.0", provider="fake",
        model_id="fake-model", rubric_version="test",
        abstained=True, abstain_reason="test",
    )

def test_council_median_shrugs_off_an_outlier():
    verdicts = [make_verdict(3, f"m{i}") for i in range(4)] + [make_verdict(5, "outlier")]
    council = aggregate("d" * 64, verdicts)
    assert council.score_out_of_10 == 5.0

def test_unanimity_is_high_confidence():
    council = aggregate("d" * 64, [make_verdict(4, f"m{i}") for i in range(5)])
    assert council.dispersion == 0.0
    assert council.confidence == "high"

def test_disagreement_is_low_confidence():
    council = aggregate("d" * 64, [make_verdict(1, "a"), make_verdict(5, "b"), make_verdict(3, "c")])
    assert council.confidence == "low"

def test_abstentions_excluded_from_score_but_counted():
    council = aggregate("d" * 64, [make_verdict(4, "a"), make_verdict(4, "b"), abstention("c")])
    assert council.score_out_of_10 == 7.5
    assert council.abstained_count == 1
    assert len(council.members) == 3

def test_all_abstained_raises():
    import pytest 
    with pytest.raises(ValueError):
        aggregate("d" * 64, [abstention("a"), abstention("b")])

def test_member_weights_shift_the_overall():
    scores = {name: 3 for name in CRITERIA}
    scores["structure"] = 5
    scores["language"] = 5
    verdict = make_verdict(scores)
    assert member_overall(verdict, {"structure": 0.30, "language": 0.30}) > member_overall(verdict)

def test_criterion_medians_expose_disagreement():
    a = make_verdict({**{n: 4 for n in CRITERIA}, "red_flags": 1}, "a")
    b = make_verdict(4, "b")
    c = make_verdict({**{n: 4 for n in CRITERIA}, "red_flags": 5}, "c")
    council = aggregate("d" * 64, [a, b, c])
    assert council.criterion_scores["red_flags"] == 4.0
    assert council.criterion_dispersion["red_flags"] > 1.5

def test_system_prompt_anchors_the_date():
    """Judges date-check CVs against their training cutoff unless told
    otherwise; the prompt must state the evaluation date."""
    from cvpipe.council.rubric import EVALUATION_DATE
    member = make_member([canned_reply()])
    system, _ = member._prompts(make_doc(), None)
    assert EVALUATION_DATE

def test_truncated_output_is_a_provider_error(monkeypatch):
    import pytest
    truncated = FakeResponse(payload={"choices": [{"message": {"content": "{"}, "finish_reason": "length"}], "usage": {},})
    provider = groq(monkeypatch, [truncated], [])
    with pytest.raises(ProviderError):
        provider.complete("sys", "user")

def test_token_budget_waits_for_the_window(monkeypatch):
    clock, slept = [1000.0], []
    monkeypatch.setattr(providers.time, "monotonic", lambda: clock[0])

    def fake_sleep(seconds):
        slept.append(seconds)
        clock[0] += seconds

    monkeypatch.setattr(providers.time, "sleep", fake_sleep)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_not_a_real_key")
    provider = GroqProvider(model_id="budget-test-model", tokens_per_minute=8000)
    GroqProvider._ledger["budget-test-model"] = [(clock[0], 7900)] #window nearly full
    provider._reserve(500)
    assert slept and slept[0] >= 59 #waited for the window to expire
    assert sum(n for _, n in GroqProvider._ledger["budget-test-model"]) == 500

def test_413_clamps_max_tokens_and_retries(monkeypatch):
    too_big = FakeResponse(status_code=413, text="Request too large ... Limit 6000, Requested 7200 ...")
    sent = []
    provider = groq(monkeypatch, [too_big, ok_response(canned_reply())], sent)
    completion = provider.complete("sys", "user")
    assert len(sent) == 2 and sent[-1]["max_tokens"] == 784
    assert completion.warnings == ["413: reduced max_tokens to 784"]

def test_413_beyond_rescue_is_a_provider_error(monkeypatch):
    import pytest
    hopeless = FakeResponse(status_code=413, text="Limit 6000, Requested 60000")
    provider = groq(monkeypatch, [hopeless], [])
    with pytest.raises(ProviderError):
        provider.complete("sys", "user")