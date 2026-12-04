import httpx
import pytest

from src.llm_router import (
    HybridLLMRouter,
    LLMResponse,
    normalize_ollama_base,
    strip_think_tags,
)


def test_normalize_ollama_base():
    assert normalize_ollama_base("http://localhost:11434/v1") == "http://localhost:11434"
    assert normalize_ollama_base("http://localhost:11434/api/chat") == "http://localhost:11434"
    assert normalize_ollama_base("http://localhost:11434/") == "http://localhost:11434"


def test_strip_think_tags():
    raw = "<think>Let me reason about SQL...</think>\nSELECT 1;"
    assert strip_think_tags(raw) == "SELECT 1;"


def test_local_ollama_primary_success(monkeypatch):
    class DummyResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"message": {"content": "<think>plan</think>SELECT 1"}}

    monkeypatch.setattr(httpx, "post", lambda *args, **kwargs: DummyResponse())
    router = HybridLLMRouter(
        ollama_base_url="http://localhost:11434",
        ollama_model="qwen3-fast:8b",
        routing_mode="auto",
    )
    res = router.invoke([{"role": "user", "content": "hi"}])
    assert res.provider == "ollama"
    assert res.model == "qwen3-fast:8b"
    assert res.content == "SELECT 1"
    assert res.escalated is False


def test_auto_escalates_to_gemini_when_ollama_down(monkeypatch):
    def fail_post(*args, **kwargs):
        raise httpx.ConnectError("Connection refused")

    monkeypatch.setattr(httpx, "post", fail_post)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-123")

    router = HybridLLMRouter(routing_mode="auto")
    monkeypatch.setattr(
        router,
        "_invoke_gemini",
        lambda msgs, model_name, temperature=0.0, escalated=False, escalation_reason=None: LLMResponse(
            content='{"reasoning": "cloud", "sql": "SELECT 1"}',
            provider="gemini",
            model=model_name,
            escalated=escalated,
            escalation_reason=escalation_reason,
            latency_ms=42,
        ),
    )

    res = router.invoke([{"role": "user", "content": "count offenders"}])
    assert res.provider == "gemini"
    assert res.escalated is True
    assert res.escalation_reason == "ollama_unavailable"


def test_local_only_does_not_escalate(monkeypatch):
    def fail_post(*args, **kwargs):
        raise httpx.ConnectError("Connection refused")

    monkeypatch.setattr(httpx, "post", fail_post)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-123")

    router = HybridLLMRouter(routing_mode="local_only")
    with pytest.raises(RuntimeError, match="Local Ollama"):
        router.invoke([{"role": "user", "content": "count offenders"}])


def test_force_cloud_escalation_in_auto_mode(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-123")
    router = HybridLLMRouter(routing_mode="auto")
    monkeypatch.setattr(
        router,
        "_invoke_gemini",
        lambda msgs, model_name, temperature=0.0, escalated=False, escalation_reason=None: LLMResponse(
            content="FIXED SQL",
            provider="gemini",
            model=model_name,
            escalated=escalated,
            escalation_reason=escalation_reason,
        ),
    )

    res = router.invoke(
        [{"role": "user", "content": "fix sql"}],
        force_cloud=True,
        escalation_reason="local_retries_exhausted",
    )
    assert res.provider == "gemini"
    assert res.escalated is True
    assert res.escalation_reason == "local_retries_exhausted"
