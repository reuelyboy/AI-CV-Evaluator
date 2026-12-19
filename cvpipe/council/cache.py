"""Content-addressed verdict cache.

Identical inputs hit the cache and return the identical
verdict. Going to measure true run-to-run variance by disabling the cache, and report
that number rather than hiding behind this.
"""

import hashlib
import json
from pathlib import Path
from typing import Any

from ..schema import MemberVerdict

CACHE_DIR = Path("out/cache")

def cache_key(
        doc_id: str,
        member_id: str,
        member_version: str,
        rubric_version: str,
        provider_identity: dict[str, Any],
        job_id: str | None = None,
) -> str:
    payload = {
        "doc_id": doc_id,
        "job_id": job_id,
        "member_id": member_id,
        "member_version": member_version,
        "rubric_version": rubric_version,
        "provider": provider_identity,
    }
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()

def get(key:str, cache_dir: Path = CACHE_DIR)-> MemberVerdict | None:
    path = cache_dir / f"{key}.json"
    if not path.exists():
        return None
    return MemberVerdict.model_validate_json(path.read_text(encoding="utf-8"))

def put(key: str, verdict: MemberVerdict, cache_dir: Path = CACHE_DIR) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / f"{key}.json").write_text(verdict.model_dump_json(indent=2), encoding="utf-8")