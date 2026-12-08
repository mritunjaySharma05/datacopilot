"""Tests for datacopilot.pipeline.llm (HTTP is mocked; no network)."""
from unittest.mock import MagicMock

import pytest
import requests

from datacopilot.pipeline import llm
from datacopilot.pipeline.llm import (GroqProvider, LLMError, LLMRateLimitError, OllamaProvider, TokenUsage, UsageMeter,
                                      describe, get_provider, groq_usage, ollama_usage)

SECRET = "gsk_test_secret_123"


def fake_post(monkeypatch, status=200, body=None, headers=None):
    response = MagicMock(status_code=status, headers=headers or {})
    response.json.return_value = body or {}
    response.raise_for_status.side_effect = (requests.HTTPError(f"{status} error") if status >= 400 else None)
    post = MagicMock(return_value=response)
    monkeypatch.setattr(llm.requests, "post", post)
    return post


# --- get_provider ---

def test_default_provider_is_ollama_with_module4_model():
    p = get_provider({})
    assert isinstance(p, OllamaProvider)
    assert (p.model, p.host, p.num_ctx) == ("qwen2.5-coder:7b", "http://localhost:11434", 8192)


def test_ollama_settings_from_env():
    p = get_provider({"LLM_PROVIDER": "Ollama", "OLLAMA_HOST": "http://host.docker.internal:11434",
                      "OLLAMA_MODEL": "m", "OLLAMA_NUM_CTX": "4096"})
    assert (p.host, p.model, p.num_ctx) == ("http://host.docker.internal:11434", "m", 4096)


def test_groq_provider_from_env():
    p = get_provider({"LLM_PROVIDER": "groq", "GROQ_API_KEY": SECRET, "GROQ_MODEL": "some-model"})
    assert isinstance(p, GroqProvider) and p.model == "some-model" and p.base_url == llm.GROQ_DEFAULT_BASE_URL


@pytest.mark.parametrize("env, message", [
    ({"LLM_PROVIDER": "groq", "GROQ_MODEL": "m"}, "GROQ_API_KEY"),
    ({"LLM_PROVIDER": "groq", "GROQ_API_KEY": SECRET}, "GROQ_MODEL"),
    ({"LLM_PROVIDER": "openai"}, "Unknown LLM_PROVIDER"),
])
def test_get_provider_errors(env, message):
    with pytest.raises(LLMError, match=message):
        get_provider(env)


def test_key_never_in_repr_or_describe():
    p = get_provider({"LLM_PROVIDER": "groq", "GROQ_API_KEY": SECRET, "GROQ_MODEL": "m"})
    assert SECRET not in repr(p) and SECRET not in str(describe(p))
    assert describe(p) == {"provider": "groq", "model": "m"}


# --- OllamaProvider ---

def test_ollama_posts_prompt_at_temperature_zero(monkeypatch):
    post = fake_post(monkeypatch, body={"response": "SELECT 1"})
    assert OllamaProvider(host="http://ollama.test:1234/", model="test-model", num_ctx=4096).complete("hi") == "SELECT 1"
    assert post.call_args.args[0] == "http://ollama.test:1234/api/generate"
    body = post.call_args.kwargs["json"]
    assert body == {"model": "test-model", "prompt": "hi", "stream": False,
                    "options": {"temperature": 0, "num_ctx": 4096}}


# --- GroqProvider ---

def test_groq_sends_same_prompt_as_one_user_message(monkeypatch):
    post = fake_post(monkeypatch, body={"choices": [{"message": {"content": "```sql\nSELECT 1\n```"}}]})
    out = GroqProvider(api_key=SECRET, model="m").complete("the prompt")
    assert out == "```sql\nSELECT 1\n```"
    assert post.call_args.args[0] == "https://api.groq.com/openai/v1/chat/completions"
    assert post.call_args.kwargs["json"] == {"model": "m", "temperature": 0,
                                             "messages": [{"role": "user", "content": "the prompt"}]}
    assert post.call_args.kwargs["headers"] == {"Authorization": f"Bearer {SECRET}"}


def test_groq_rate_limit_raises_with_retry_after(monkeypatch):
    fake_post(monkeypatch, status=429, headers={"retry-after": "7"})
    with pytest.raises(LLMRateLimitError, match="Try again in 7 s") as err:
        GroqProvider(api_key=SECRET, model="m").complete("p")
    assert err.value.retry_after_s == 7.0


def test_groq_bad_key_message_has_no_key(monkeypatch):
    fake_post(monkeypatch, status=401)
    with pytest.raises(LLMError) as err:
        GroqProvider(api_key=SECRET, model="m").complete("p")
    assert "GROQ_API_KEY" in str(err.value) and SECRET not in str(err.value)


def test_groq_other_http_errors_propagate(monkeypatch):
    fake_post(monkeypatch, status=500)
    with pytest.raises(requests.HTTPError):
        GroqProvider(api_key=SECRET, model="m").complete("p")


# --- RateLimitRetry ---

class Flaky:
    """Raises 429 `fail` times, then answers."""

    name, model = "groq", "m"

    def __init__(self, fail, retry_after=2.0):
        self.fail, self.retry_after, self.calls = fail, retry_after, 0

    def complete(self, prompt):
        self.calls += 1
        if self.calls <= self.fail:
            raise LLMRateLimitError("429", self.retry_after)
        return f"answer to {prompt}"


def test_rate_limit_retry_waits_and_retries_same_prompt():
    from datacopilot.pipeline.llm import RateLimitRetry
    slept = []
    r = RateLimitRetry(Flaky(fail=2, retry_after=7.0), sleep=slept.append)
    assert r.complete("p") == "answer to p"
    assert slept == [7.0, 14.0] and r.waits == 2 and r.waited_s == 21.0
    assert (r.name, r.model) == ("groq", "m") and describe(r) == {"provider": "groq", "model": "m"}


def test_rate_limit_retry_minimum_cap_and_give_up():
    from datacopilot.pipeline.llm import RateLimitRetry
    slept = []
    r = RateLimitRetry(Flaky(fail=99, retry_after=None), max_attempts=3, min_wait_s=5, max_wait_s=8,
                       sleep=slept.append)
    with pytest.raises(LLMRateLimitError):
        r.complete("p")
    assert slept == [5, 8]  # 5*1, min(5*2, 8); no sleep after the last attempt


def test_rate_limit_retry_passes_other_errors_through():
    from datacopilot.pipeline.llm import RateLimitRetry

    class Down:
        name, model = "groq", "m"

        def complete(self, prompt):
            raise LLMError("bad key")
    with pytest.raises(LLMError, match="bad key"):
        RateLimitRetry(Down(), sleep=lambda s: None).complete("p")



class Hangs:
    """Times out `fail` times, then answers."""

    name, model = "groq", "m"

    def __init__(self, fail, error=requests.Timeout):
        self.fail, self.error, self.calls = fail, error, 0

    def complete(self, prompt):
        self.calls += 1
        if self.calls <= self.fail:
            raise self.error("read timed out")
        return "SELECT 1"


@pytest.mark.parametrize("error", [requests.Timeout, requests.ConnectionError])
def test_batch_retry_survives_hung_or_dropped_calls(error):
    from datacopilot.pipeline.llm import RateLimitRetry
    slept = []
    r = RateLimitRetry(Hangs(2, error), transient_wait_s=10, sleep=slept.append)
    assert r.complete("p") == "SELECT 1" and slept == [10, 20] and r.transient_retries == 2


def test_batch_retry_gives_up_after_max_transient():
    from datacopilot.pipeline.llm import RateLimitRetry
    r = RateLimitRetry(Hangs(99), max_transient=2, sleep=lambda s: None)
    with pytest.raises(requests.Timeout):
        r.complete("p")
    assert r.inner.calls == 3


def test_batch_retry_handles_rate_limit_then_timeout():
    from datacopilot.pipeline.llm import RateLimitRetry

    class Mixed:
        name, model = "groq", "m"
        calls = 0

        def complete(self, prompt):
            Mixed.calls += 1
            if Mixed.calls == 1:
                raise LLMRateLimitError("429", 2.0)
            if Mixed.calls == 2:
                raise requests.Timeout("hung")
            return "ok"
    slept = []
    assert RateLimitRetry(Mixed(), sleep=slept.append).complete("p") == "ok" and slept == [5.0, 10.0]



# --- token usage ---

def test_groq_and_ollama_usage_parsing():
    assert groq_usage({"usage": {"prompt_tokens": 1200, "completion_tokens": 85, "total_tokens": 1285}}) == \
        TokenUsage(prompt=1200, completion=85)
    assert groq_usage({"choices": []}) is None and groq_usage({"usage": None}) is None
    assert ollama_usage({"response": "x", "prompt_eval_count": 900, "eval_count": 40}) == TokenUsage(prompt=900, completion=40)
    assert ollama_usage({"response": "x"}) is None


def test_groq_complete_with_usage(monkeypatch):
    fake_post(monkeypatch, body={"choices": [{"message": {"content": "SELECT 1"}}],
                                 "usage": {"prompt_tokens": 10, "completion_tokens": 3}})
    p = GroqProvider(api_key=SECRET, model="m")
    assert p.complete_with_usage("q") == ("SELECT 1", TokenUsage(prompt=10, completion=3))
    assert p.complete("q") == "SELECT 1"


def test_ollama_complete_with_usage(monkeypatch):
    fake_post(monkeypatch, body={"response": "SELECT 1", "prompt_eval_count": 7, "eval_count": 2})
    assert OllamaProvider().complete_with_usage("q") == ("SELECT 1", TokenUsage(prompt=7, completion=2))


def test_usage_meter_adds_calls_and_counts_unreported():
    class WithUsage:
        name, model = "g", "m"

        def complete_with_usage(self, prompt):
            return "SELECT 1", TokenUsage(prompt=100, completion=10)

    class TextOnly:
        name, model = "t", "m2"

        def complete(self, prompt):
            return "SELECT 2"

    meter = UsageMeter(WithUsage())
    assert meter.complete("a") == "SELECT 1" and meter.complete("b") == "SELECT 1"   # first try + retry
    assert meter.usage.as_dict() == {"prompt": 200, "completion": 20, "total": 220, "calls": 2, "unreported": 0}
    assert describe(meter) == {"provider": "g", "model": "m"}
    other = UsageMeter(TextOnly())
    assert other.complete("a") == "SELECT 2"
    assert other.usage.as_dict() == {"prompt": 0, "completion": 0, "total": 0, "calls": 1, "unreported": 1}
