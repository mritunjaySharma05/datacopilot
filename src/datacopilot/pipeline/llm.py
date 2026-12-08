"""LLM providers: send one prompt, get the reply text back.

The provider is chosen with LLM_PROVIDER in the environment (.env):
  ollama (default)  local Ollama, the Module 4 model (OLLAMA_HOST, OLLAMA_MODEL, OLLAMA_NUM_CTX)
  groq              Groq's hosted, OpenAI-compatible API (GROQ_API_KEY, GROQ_MODEL)

Every provider gets the same prompt and runs at temperature 0; SQL extraction, validation
and the retry stay in sql_generator / runner, so they are identical for all providers.
API keys are read from the environment only and never appear in repr() or describe().
"""
import os
import time
from dataclasses import dataclass, field
from typing import Callable, Mapping, Protocol

import requests

REQUEST_TIMEOUT_S = 120

OLLAMA_DEFAULT_HOST = "http://localhost:11434"
OLLAMA_DEFAULT_MODEL = "qwen2.5-coder:7b"
OLLAMA_DEFAULT_NUM_CTX = 8192  # Ollama's default context is small; wide schemas would be truncated

GROQ_DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"

PROVIDERS = ("ollama", "groq")


class LLMError(Exception):
    """The LLM provider is misconfigured or refused the request."""


class LLMRateLimitError(LLMError):
    """The provider's rate limit was hit (HTTP 429)."""

    def __init__(self, message: str, retry_after_s: float | None = None) -> None:
        super().__init__(message)
        self.retry_after_s = retry_after_s


class LLMProvider(Protocol):
    """Anything that turns a prompt into reply text."""

    name: str
    model: str

    def complete(self, prompt: str) -> str: ...


@dataclass
class TokenUsage:
    """Tokens used by one or more LLM calls, as the provider reported them."""

    prompt: int = 0
    completion: int = 0
    calls: int = 0
    unreported: int = 0   # calls whose reply had no usage numbers

    @property
    def total(self) -> int:
        return self.prompt + self.completion

    def add(self, other: "TokenUsage | None") -> None:
        """Count one call; `other` None means the provider did not report usage."""
        self.calls += 1
        if other is None:
            self.unreported += 1
            return
        self.prompt += other.prompt
        self.completion += other.completion

    def as_dict(self) -> dict[str, int]:
        return {"prompt": self.prompt, "completion": self.completion, "total": self.total,
                "calls": self.calls, "unreported": self.unreported}


def groq_usage(body: Mapping) -> TokenUsage | None:
    """Usage from an OpenAI-style reply ({"usage": {"prompt_tokens", "completion_tokens"}})."""
    usage = body.get("usage") if isinstance(body, Mapping) else None
    if not isinstance(usage, Mapping) or "prompt_tokens" not in usage:
        return None
    return TokenUsage(prompt=int(usage.get("prompt_tokens") or 0),
                      completion=int(usage.get("completion_tokens") or 0))


def ollama_usage(body: Mapping) -> TokenUsage | None:
    """Usage from an Ollama /api/generate reply (prompt_eval_count, eval_count)."""
    if not isinstance(body, Mapping) or "eval_count" not in body:
        return None
    return TokenUsage(prompt=int(body.get("prompt_eval_count") or 0), completion=int(body.get("eval_count") or 0))


def describe(provider: LLMProvider) -> dict[str, str]:
    """Provider name and model, safe to log (no keys or hosts)."""
    return {"provider": provider.name, "model": provider.model}


@dataclass
class OllamaProvider:
    """Local Ollama server (/api/generate)."""

    host: str = OLLAMA_DEFAULT_HOST
    model: str = OLLAMA_DEFAULT_MODEL
    num_ctx: int = OLLAMA_DEFAULT_NUM_CTX
    timeout_s: float = REQUEST_TIMEOUT_S
    name: str = field(default="ollama", init=False)

    def complete(self, prompt: str) -> str:
        return self.complete_with_usage(prompt)[0]

    def complete_with_usage(self, prompt: str) -> tuple[str, TokenUsage | None]:
        """Reply text and the token usage Ollama reported."""
        response = requests.post(
            f"{self.host.rstrip('/')}/api/generate",
            json={"model": self.model, "prompt": prompt, "stream": False,
                  "options": {"temperature": 0, "num_ctx": self.num_ctx}},
            timeout=self.timeout_s,
        )
        response.raise_for_status()
        body = response.json()
        return body["response"], ollama_usage(body)


@dataclass
class GroqProvider:
    """Groq's OpenAI-compatible chat completions API; the prompt is sent as one user message."""

    api_key: str = field(repr=False)
    model: str
    base_url: str = GROQ_DEFAULT_BASE_URL
    timeout_s: float = REQUEST_TIMEOUT_S
    name: str = field(default="groq", init=False)

    def complete(self, prompt: str) -> str:
        return self.complete_with_usage(prompt)[0]

    def complete_with_usage(self, prompt: str) -> tuple[str, TokenUsage | None]:
        """Reply text and the token usage Groq reported."""
        response = requests.post(
            f"{self.base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={"model": self.model, "temperature": 0,
                  "messages": [{"role": "user", "content": prompt}]},
            timeout=self.timeout_s,
        )
        if response.status_code == 429:
            retry_after = _float_or_none(response.headers.get("retry-after"))
            wait = f" Try again in {retry_after:.0f} s." if retry_after is not None else ""
            raise LLMRateLimitError(f"Groq rate limit reached (HTTP 429).{wait}", retry_after)
        if response.status_code in (401, 403):
            raise LLMError(f"Groq rejected the request (HTTP {response.status_code}): check GROQ_API_KEY.")
        response.raise_for_status()
        body = response.json()
        return body["choices"][0]["message"]["content"], groq_usage(body)


@dataclass
class UsageMeter:
    """Wrap a provider for one request and add up the tokens of every call (the retry included).

    Providers without complete_with_usage are counted as calls with unreported usage.
    Make one per request: the counts are not shared between threads.
    """

    inner: LLMProvider
    usage: TokenUsage = field(default_factory=TokenUsage, init=False)

    @property
    def name(self) -> str:
        return self.inner.name

    @property
    def model(self) -> str:
        return self.inner.model

    def complete(self, prompt: str) -> str:
        with_usage = getattr(self.inner, "complete_with_usage", None)
        if with_usage is None:
            text = self.inner.complete(prompt)
            self.usage.add(None)
            return text
        text, usage = with_usage(prompt)
        self.usage.add(usage)
        return text


@dataclass
class RateLimitRetry:
    """Wrap a provider for batch runs (evaluations): wait and retry instead of crashing the run.

    - HTTP 429: wait the provider's Retry-After (at least `min_wait_s`), growing with each attempt and
      capped at `max_wait_s`; give up after `max_attempts`.
    - A hung or dropped call (requests Timeout / ConnectionError, e.g. after the machine slept): wait
      `transient_wait_s` x attempt and retry, up to `max_transient` times in a row.
    Each call has its own request timeout (the provider's `timeout_s`). Not used by the API, which
    returns 429 / 503 to the user instead of making them wait.
    """

    inner: LLMProvider
    max_attempts: int = 12
    min_wait_s: float = 5.0
    max_wait_s: float = 300.0
    max_transient: int = 4
    transient_wait_s: float = 10.0
    sleep: Callable[[float], None] = field(default=time.sleep, repr=False)
    waits: int = field(default=0, init=False)
    waited_s: float = field(default=0.0, init=False)
    transient_retries: int = field(default=0, init=False)

    @property
    def name(self) -> str:
        return self.inner.name

    @property
    def model(self) -> str:
        return self.inner.model

    def _wait(self, seconds: float) -> None:
        self.waits += 1
        self.waited_s += seconds
        self.sleep(seconds)

    def complete(self, prompt: str) -> str:
        rate_attempt = transient_attempt = 0
        while True:
            try:
                return self.inner.complete(prompt)
            except LLMRateLimitError as err:
                rate_attempt += 1
                if rate_attempt >= self.max_attempts:
                    raise
                self._wait(min(max(err.retry_after_s or 0.0, self.min_wait_s) * rate_attempt, self.max_wait_s))
            except (requests.Timeout, requests.ConnectionError):
                transient_attempt += 1
                if transient_attempt > self.max_transient:
                    raise
                self.transient_retries += 1
                self._wait(self.transient_wait_s * transient_attempt)


def _float_or_none(value: str | None) -> float | None:
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


def get_provider(env: Mapping[str, str] | None = None) -> LLMProvider:
    """Build the provider named by LLM_PROVIDER (default ollama) from environment settings."""
    env = os.environ if env is None else env
    name = (env.get("LLM_PROVIDER") or "ollama").strip().lower()
    if name == "ollama":
        return OllamaProvider(host=env.get("OLLAMA_HOST") or OLLAMA_DEFAULT_HOST,
                              model=env.get("OLLAMA_MODEL") or OLLAMA_DEFAULT_MODEL,
                              num_ctx=int(env.get("OLLAMA_NUM_CTX") or OLLAMA_DEFAULT_NUM_CTX))
    if name == "groq":
        key, model = (env.get("GROQ_API_KEY") or "").strip(), (env.get("GROQ_MODEL") or "").strip()
        if not key:
            raise LLMError("LLM_PROVIDER=groq needs GROQ_API_KEY in the environment (.env).")
        if not model:
            raise LLMError("LLM_PROVIDER=groq needs GROQ_MODEL (a model id from Groq's model list).")
        return GroqProvider(api_key=key, model=model,
                            base_url=env.get("GROQ_BASE_URL") or GROQ_DEFAULT_BASE_URL)
    raise LLMError(f"Unknown LLM_PROVIDER {name!r}; use one of: {', '.join(PROVIDERS)}.")
