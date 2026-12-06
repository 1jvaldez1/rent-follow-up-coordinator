"""The single adapter between the system and a GenAI service (CH-07).

Only E6 (extraction.py) and E1 (lease_extraction.py) import this module; a test checks that
(control C7: the GenAI service is reachable only from E1 and E6). Every provider takes the same inputs and returns
the same result:

    complete_json(system, user, schema) -> LLMResult(data, provider, model, tokens, seconds)

`data` is the parsed JSON object the model returned. The adapter does not judge the content;
E6 runs its own format check on it before anything is written (C7).

Providers, chosen by LLM_PROVIDER in .env:
  anthropic  Claude API (default). Model from ANTHROPIC_MODEL. The schema is sent as a structured
             output format (output_config json_schema), so the reply is one JSON object. (A forced
             tool call was used first; claude-sonnet-5-5 does not accept it, V-19.)
  ollama     A local model (OLLAMA_HOST, OLLAMA_MODEL), for keeping texts on the owner's machine.
  recorded   Replays responses saved by the evaluation script (no network, no key).

Any failure to get an answer (no key, no network, timeout, server error, rate limit, spending
limit reached) raises LLMUnavailable. The caller treats that as an outage (NFR-16): nothing is
written and the messages wait for manual review.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Protocol


class LLMUnavailable(RuntimeError):
    """The GenAI service could not be reached or did not answer."""


@dataclass
class LLMResult:
    data: dict
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0


class LLMClient(Protocol):
    provider: str
    model: str

    def complete_json(self, system: str, user: str, schema: dict) -> LLMResult: ...


def _load_dotenv() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:          # python-dotenv is optional; plain environment variables still work
        return
    load_dotenv()


def request_key(system: str, user: str) -> str:
    """Identifies one request, so a recorded response can be replayed for exactly that request."""
    return hashlib.sha256((system + "\x00" + user).encode("utf-8")).hexdigest()[:16]


# --------------------------------------------------------------------------- Claude API

class AnthropicClient:
    provider = "anthropic"

    def __init__(self, model: str, api_key: Optional[str] = None, timeout: float = 60.0, max_tokens: int = 1500):
        try:
            import anthropic
        except ImportError as e:
            raise LLMUnavailable('the anthropic package is not installed: pip install -e ".[llm]"') from e
        key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise LLMUnavailable("ANTHROPIC_API_KEY is not set")
        self._anthropic = anthropic
        self._client = anthropic.Anthropic(api_key=key, timeout=timeout, max_retries=2)
        self.model = model
        self.max_tokens = max_tokens

    def complete_json(self, system: str, user: str, schema: dict) -> LLMResult:
        start = time.monotonic()
        try:
            resp = self._client.messages.create(
                model=self.model, max_tokens=self.max_tokens, system=system,
                messages=[{"role": "user", "content": user}],
                output_config={"format": {"type": "json_schema", "schema": schema}})
        except self._anthropic.APIError as e:   # connection, timeout, 4xx/5xx, rate limit, billing
            raise LLMUnavailable(f"Claude API: {type(e).__name__}: {e}") from e
        text = "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", "") == "text")
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            # An answer in the wrong form is not an outage. E6's format check refuses it (C7).
            data = {"_unparsed": text}
        return LLMResult(data=data, provider=self.provider, model=resp.model or self.model,
                         input_tokens=resp.usage.input_tokens, output_tokens=resp.usage.output_tokens,
                         seconds=time.monotonic() - start)


# --------------------------------------------------------------------------- Ollama (local)

class OllamaClient:
    provider = "ollama"

    def __init__(self, model: str, host: str = "http://localhost:11434", timeout: float = 120.0):
        self.model = model
        self.host = host.rstrip("/")
        self.timeout = timeout

    def complete_json(self, system: str, user: str, schema: dict) -> LLMResult:
        start = time.monotonic()
        payload = {"model": self.model, "stream": False, "format": schema, "options": {"temperature": 0},
                   "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        req = urllib.request.Request(f"{self.host}/api/chat", data=json.dumps(payload).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                body = json.loads(r.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise LLMUnavailable(f"Ollama at {self.host}: {e}") from e
        text = body.get("message", {}).get("content", "")
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            data = {"_unparsed": text}
        return LLMResult(data=data, provider=self.provider, model=self.model,
                         input_tokens=body.get("prompt_eval_count", 0), output_tokens=body.get("eval_count", 0),
                         seconds=time.monotonic() - start)


# --------------------------------------------------------------------------- recorded responses

class RecordedClient:
    """Replays responses saved by scripts/evaluate_extraction.py --record. A request that was not
    recorded is treated as an outage, so a changed prompt can never reuse an old answer."""

    provider = "recorded"

    def __init__(self, path: Path):
        saved = json.loads(Path(path).read_text(encoding="utf-8"))
        self.model = saved["model"]
        self.prompt_version = saved["prompt_version"]
        self._responses = saved["responses"]

    def complete_json(self, system: str, user: str, schema: dict) -> LLMResult:
        key = request_key(system, user)
        if key not in self._responses:
            raise LLMUnavailable(f"no recorded response for request {key}")
        r = self._responses[key]
        return LLMResult(data=r["data"], provider=self.provider, model=self.model,
                         input_tokens=r.get("input_tokens", 0), output_tokens=r.get("output_tokens", 0))


# --------------------------------------------------------------------------- configuration

def from_env(recording_env: str = "LLM_RECORDING") -> LLMClient:
    """Build the provider named in .env. Raises LLMUnavailable if it cannot be set up.
    recording_env names the variable holding the replay file for LLM_PROVIDER=recorded: promise
    extraction uses LLM_RECORDING, lease extraction LLM_LEASE_RECORDING (one prompt per file)."""
    _load_dotenv()
    provider = os.environ.get("LLM_PROVIDER", "anthropic").strip().lower()
    if provider == "anthropic":
        return AnthropicClient(model=os.environ.get("ANTHROPIC_MODEL", "claude-haiku-5-5"))
    if provider == "ollama":
        return OllamaClient(model=os.environ.get("OLLAMA_MODEL", "qwen2.5:7b"),
                            host=os.environ.get("OLLAMA_HOST", "http://localhost:11434"))
    if provider == "recorded":
        path = os.environ.get(recording_env)
        if not path or not Path(path).exists():
            raise LLMUnavailable(f"LLM_PROVIDER=recorded needs {recording_env} set to a recording file")
        return RecordedClient(Path(path))
    raise LLMUnavailable(f"unknown LLM_PROVIDER {provider!r} (use anthropic, ollama or recorded)")
