import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cvpipe.council import cache
from cvpipe.schema import MemberVerdict

IDENTITY = {"provider": "groq", "model_id": "openai/gpt-oss-120b", "options": {"temperature": 0.0}}

def key(**overides):
    args = dict(doc_id="d"*64, member_id="sceptic", member_version = "1.0.0", rubric_version="1.0.4", provider_identity=IDENTITY, job_id=None)
    args.update(**overides)
    return cache.cache_key(**args)

def test_same_inputs_same_key():
    assert key() == key() and len(key()) == 64

def test_every_input_changes_the_key():
    base = key()
    assert key(doc_id="e" * 64) != base
    assert key(doc_id="j" * 64) != base
    assert key(member_id="editor") != base
    assert key(member_version="1.0.1") != base
    assert key(rubric_version="1.0.5") != base
    assert key(provider_identity={**IDENTITY, "model_id": "qwen/qwen3.8-27b"}) != base

def test_key_ignores_dict_ordering():
    shuffled = {"options": {"temperature": 0.0}, "model_id": "openai/gpt-oss-120b", "provider": "groq"}
    assert key(provider_identity=shuffled) == key()

def test_put_then_get_round_trips(tmp_path):
    verdict = MemberVerdict(member_id="sceptic", member_version="1.0.0", provider="groq", model_id="qwen/qwen3.8-27b", rubric_version="1.0.4", overall_comment="ok")
    cache.put("abc", verdict, cache_dir=tmp_path)
    assert cache.get("abc", cache_dir=tmp_path) == verdict

def test_get_misses_cleanly(tmp_path):
    assert cache.get("nope", cache_dir=tmp_path) is None