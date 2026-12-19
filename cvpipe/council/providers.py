"""Model providers behind one interface.

Members name a provider in their config, so swapping a local Ollama model
for a hosted free tier later means adding a class here, not touching any
member code.
"""

import os
import threading
import time
import re
from dataclasses import dataclass, field
from typing import Any, Protocol

import requests

class ProviderError(RuntimeError):
    pass

def load_env_file(path: str = ".env") -> None:
    """Read KEY=value pairs from .env into the environment."""
    from pathlib import Path

    f = Path(path)
    if not f.exists():
        return
    for line in f.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))

@dataclass
class Completion:
    text: str
    model_id: str
    latency_ms: int
    warnings: list[str] = field(default_factory=list)

class Provider(Protocol):
    name: str
    model_id: str

    def complete(self, system: str, user: str, schema: dict[str, Any] | None = None) -> Completion:
        ...

class OllamaProvider:
    """Local Ollama over its HTTP API"""

    name = "ollama"

    def __init__(
        self,
        model_id: str,
        host: str = "http://localhost:11434",
        num_ctx: int = 8192,
        temperature: float = 0.0,
        seed: int = 42,
        timeout: int = 600,) -> None:

        self.model_id = model_id
        self.host = host.rstrip("/")
        self.timeout = timeout
        self.options = {
            "temperature": temperature,
            "seed": seed,
            "top_p": 1.0,
            "num_ctx": num_ctx,
        }

    def identity(self) -> dict[str, Any]:
        """Everything that could change the output. Goes into the cache key."""
        return {"provider": self.name, "model_id": self.model_id, "options": self.options}

    def health(self) -> None:
        try:
            resp = requests.get(f"{self.host}/api/tags", timeout=10)
            resp.raise_for_status()
        except requests.RequestException as exc:
            raise ProviderError(
                f"cannot reach Ollama at {self.host}. Is it running? ({exc})"
            ) from exc
        pulled = {m["name"] for m in resp.json().get("models", [])}
        if self.model_id not in pulled and f"{self.model_id}:latest" not in pulled:
            raise ProviderError(
                f"model {self.model_id!r} not pulled. Run: ollama pull {self.model_id}\n"
                f"available: {sorted(pulled) or 'none'}"
            )

    def complete(self, system: str, user: str, schema: dict[str, Any] | None = None) -> Completion:
        payload: dict[str, Any] = {
            "model": self.model_id,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "stream": False,
            "options":self.options,
        }
        if schema is not None:
            payload["format"] = schema

        start = time.perf_counter()
        try:
            resp = requests.post(f"{self.host}/api/chat", json=payload, timeout=self.timeout)
            resp.raise_for_status()
        except requests.RequestException as exc:
            raise ProviderError(f"ollama request failed: {exc}") from exc
        elapsed = int((time.perf_counter() - start) * 1000)

        data = resp.json()
        warnings: list[str] = []

        #check for no truncation
        used = data.get("prompt_eval_count")
        limit = self.options["num_ctx"]
        if used and used >= limit * 0.95:
            warnings.append(f"prompt used {used} of {limit} context tokens, input may have been truncated")

        return Completion(
            text=data["message"]["content"],
            model_id=self.model_id,
            latency_ms=elapsed,
            warnings=warnings,
        )

class GroqProvider:
    """Groq's OpenAI-compatible chat API.

    Exists because local inference is too slow for the research sweeps: an 8B
    model on CPU took 216s for one verdict, so 27 CVs x 5 members x repeats is
    days of compute. Groq returns in seconds.
    """

    name = "groq"
    BASE = "https://api.groq.com/openai/v1"

    _rate_lock = threading.Lock()
    _last_call = 0.0
    # Free tier tokens-per-minute is charged as prompt + max_tokens per request, 
    # per model. The sceptic and the rewriter now share one model, so their calls
    # draw on one budget: reserve first and wait, rather than send and fail.
    _ledger: dict[str, list[tuple[float, int]]] = {}

    def __init__(
            self,
            model_id: str,
            api_key_env: str = "GROQ_API_KEY",
            temperature: float = 0.0,
            seed: int = 42,
            max_tokens: int = 2048,
            requests_per_minute: int = 28,
            tokens_per_minute: int = 8000,
            max_retries: int = 4,
            timeout: int = 120,
            reasoning_effort: str | None = None,
    ) -> None:
        load_env_file()
        self.model_id = model_id
        self.api_key_env = api_key_env
        self.timeout = timeout
        self.max_retries = max_retries
        self._min_interval = 60.0 / max(1, requests_per_minute)
        self._tokens_per_minute = tokens_per_minute
        self.options = {
            "temperature": temperature,
            "seed": seed,
            "top_p": 1.0,
            "max_tokens": max_tokens,
        }
        if reasoning_effort is not None:
            self.options["reasoning_effort"] = reasoning_effort

    @property
    def _api_key(self) -> str:
        return os.environ.get(self.api_key_env, "")

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}

    def identity(self) -> dict[str, Any]:
        """Cache-key identity. Deliberately excludes the API key, because this
        gets hashed into cache keys and written to disk."""
        return {"provider": self.name, "model_id": self.model_id, "options": self.options}

    def health(self) -> None:
        if not self._api_key:
            raise ProviderError(
                f"{self.api_key_env} is not set.\n"
                f"  1. get a free key at https://console.groq.com/keys\n"
                f"  2. create a .env file in the repo root containing:\n"
                f"       {self.api_key_env}=your_key_here\n"
                f"  .env is gitignored, so the key stays out of the repository."
            )
        try:
            resp = requests.get(f"{self.BASE}/models", headers=self._headers(), timeout=20)
        except requests.RequestException as exc:
            raise ProviderError(f"cannot reach Groq: {exc}") from exc
        if resp.status_code == 401:
            raise ProviderError(f"Groq rejected {self.api_key_env} (401). Is the key correct?")
        resp.raise_for_status()
        available = sorted(m["id"] for m in resp.json().get("data", []))
        if self.model_id not in available:
            raise ProviderError(
                f"model {self.model_id!r} is not available on your Groq account.\n"
                f"  available: {available}"
            )

    def _throttle(self) -> None:
        with GroqProvider._rate_lock:
            wait = self._min_interval - (time.monotonic() - GroqProvider._last_call)
            if wait > 0:
                time.sleep(wait)
            GroqProvider._last_call = time.monotonic()

    @staticmethod
    def _estimate_tokens(*texts: str) -> int:
        return sum(len(t) // 4 for t in texts) + 32

    def _reserve(self, tokens: int) -> None:
        """Wait until this model's trailing-60s window has room, then book it."""
        while True:
            with GroqProvider._rate_lock:
                now = time.monotonic()
                window = [(t, n) for t, n in GroqProvider._ledger.get(self.model_id, []) if now - t < 60]
                used = sum(n for _, n in window)
                # An empty window always sends: a single oversize rquest is the 413 clamp's job, not the budget's.
                if used + tokens <= self._tokens_per_minute or not window:
                    window.append((now, tokens))
                    GroqProvider._ledger[self.model_id] = window
                    return
                wait = 60 - (now - window[0][0]) + 0.1
            time.sleep(wait)
                
    def complete(self, system: str, user: str, schema: dict[str, Any] | None = None) -> Completion:
        payload: dict[str, Any] = {
            "model": self.model_id,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            **self.options,
        }

        if schema is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "verdict", "strict": True, "schema": schema},
            }

        budget = self._estimate_tokens(system, user) + int(self.options.get("max_tokens", 0))

        warnings: list[str] = []
        backoff = 2.0
        for attempt in range(1, self.max_retries + 1):
            self._reserve(budget)
            self._throttle()
            start = time.perf_counter()
            try:
                resp = requests.post(
                    f"{self.BASE}/chat/completions",
                    headers=self._headers(),
                    json=payload,
                    timeout=self.timeout,
                )
            except requests.RequestException as exc:
                raise ProviderError(f"groq request failed: {exc}") from exc
            elapsed = int((time.perf_counter() - start) * 1000)

            if resp.status_code == 200:
                data = resp.json()
                if data["choices"][0].get("finish_reason") == "length":
                    raise ProviderError("output truncated at max_tokens - shrink the prompt or raise the budget")
                return Completion(
                    text=data["choices"][0]["message"]["content"],
                    model_id=self.model_id,
                    latency_ms=elapsed,
                    warnings=warnings,
                )

            # Model does not support json_schema, retry once in plain JSON mode.
            if (
                resp.status_code == 400
                and ("response_format" in resp.text or "json_validate_failed" in resp.text)
                and payload.get("response_format", {}).get("type") == "json_schema"
            ):
                warnings.append(f"{self.model_id} rejected json_schema; using json_object mode")
                payload["response_format"] = {"type": "json_object"}
                continue

            if resp.status_code == 413:
                match = re.search(r"Limit (\d+), Requested (\d+)", resp.text)
                if match:
                    overage = int(match.group(2)) - int(match.group(1))
                    reduced = payload["max_tokens"] - overage - 64
                    if reduced >= 512:
                        payload["max_tokens"] = reduced
                        warnings.append(f"413: reduced max_tokens to {reduced}")
                        continue
                    raise ProviderError(f"groq returned 413: {resp.text[:300]}")
            
            if resp.status_code == 429 or resp.status_code >= 500:
                if attempt == self.max_retries:
                    raise ProviderError(f"groq returned {resp.status_code} after {attempt} attempts: {resp.text[:300]}")
                retry_after = resp.headers.get("Retry-After")
                if not retry_after:
                    match = re.search(r"try again in ([\d.]+)s", resp.text)
                    if match:
                        retry_after = match.group(1)
                delay = float(retry_after) if retry_after else backoff
                warnings.append(f"{resp.status_code} on attempt {attempt}, waited {delay:.1f}s")
                time.sleep(delay)
                backoff *= 2
                continue

            raise ProviderError(f"groq returned {resp.status_code}: {resp.text[:300]}")
        raise ProviderError(f"groq exhausted {self.max_retries} attempts")