"""Local-first Ollama LLM router with JanetAI-style automatic escalation to Gemini."""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
import os
import re
import time
from typing import Any, Optional, Sequence

import httpx
from dotenv import load_dotenv

load_dotenv(override=True)

logger = logging.getLogger(__name__)

_THINK_TAG_PATTERN = re.compile(r"<think>.*?</think>\s*", re.DOTALL)
_PLACEHOLDER_KEYS = {"", "your_gemini_api_key_here", "change_me", "none"}


@dataclass
class LLMResponse:
    """Normalized LLM output with routing and escalation telemetry."""

    content: str
    provider: str  # "ollama" or "gemini"
    model: str
    escalated: bool = False
    escalation_reason: Optional[str] = None
    latency_ms: int = 0


def normalize_ollama_base(url: str) -> str:
    """Normalize an Ollama URL to its root host:port base."""
    cleaned = (url or "http://localhost:11434").strip().rstrip("/")
    for suffix in ("/api/chat", "/api/tags", "/api", "/v1"):
        if cleaned.endswith(suffix):
            cleaned = cleaned[: -len(suffix)].rstrip("/")
    return cleaned


def strip_think_tags(text: str) -> str:
    """Remove <think>...</think> reasoning blocks emitted by local models like Qwen3."""
    return _THINK_TAG_PATTERN.sub("", text or "").strip()


def get_gemini_api_key() -> Optional[str]:
    """Return a usable Gemini API key from env vars, or None if unset/placeholder."""
    key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    if key.lower() in _PLACEHOLDER_KEYS:
        return None
    return key


def has_gemini_api_key() -> bool:
    """Return True if a real Gemini API key is configured for cloud escalation."""
    return get_gemini_api_key() is not None


def list_ollama_models(base_url: Optional[str] = None, timeout: float = 2.0) -> list[str]:
    """Query local Ollama /api/tags and return available model names."""
    root = normalize_ollama_base(base_url or os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"))
    try:
        resp = httpx.get(f"{root}/api/tags", timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
        models = [m["name"] for m in data.get("models", []) if m.get("name")]
        return models
    except Exception:
        return []


def check_ollama_health(base_url: Optional[str] = None) -> tuple[bool, list[str]]:
    """Return (is_reachable, available_models) for the local Ollama server."""
    models = list_ollama_models(base_url=base_url)
    return (len(models) > 0, models)


def list_gemini_models(timeout: float = 3.0) -> list[str]:
    """Query Google Gemini API /v1beta/models and return available text-generation models."""
    fallback = [
        "gemini-3-flash-preview",
        "gemini-3.5-flash-lite",
        "gemini-pro-latest",
        "gemini-flash-latest",
    ]
    api_key = get_gemini_api_key()
    if not api_key:
        return fallback
    try:
        resp = httpx.get(
            "https://generativelanguage.googleapis.com/v1beta/models",
            headers={"x-goog-api-key": api_key},
            timeout=timeout,
        )
        resp.raise_for_status()
        models = []
        skip_tokens = ("tts", "image", "robotics", "computer-use", "transcribe", "nano-banana")
        for m in resp.json().get("models", []):
            if "generateContent" not in (m.get("supportedGenerationMethods") or []):
                continue
            name = (m.get("name") or "").replace("models/", "")
            if "gemini" in name and not any(tok in name for tok in skip_tokens):
                models.append(name)
        return models or fallback
    except Exception:
        return fallback


def extract_langchain_text(response: Any) -> str:
    """Safely extract plain text from a LangChain AIMessage across SDK versions."""
    content = getattr(response, "content", response)
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                text = block.get("text") or block.get("content")
                if isinstance(text, str):
                    parts.append(text)
        return "\n".join(parts).strip()
    return str(content or "").strip()


class HybridLLMRouter:
    """
    Routes LLM requests to local Ollama by default and escalates to Gemini
    when local Ollama is unavailable, returns invalid output, or struggles on retries.
    """

    def __init__(
        self,
        ollama_base_url: Optional[str] = None,
        ollama_model: Optional[str] = None,
        gemini_model: Optional[str] = None,
        routing_mode: Optional[str] = None,
        timeout: float = 180.0,
    ) -> None:
        self.ollama_base_url = normalize_ollama_base(
            ollama_base_url or os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
        )
        self.ollama_model = ollama_model or os.getenv("OLLAMA_MODEL", "qwen2.5-coder:14b")
        self.gemini_model = (
            gemini_model
            or os.getenv("GEMINI_FALLBACK_MODEL")
            or os.getenv("LLM_MODEL")
            or "gemini-3-flash-preview"
        )
        self.routing_mode = (routing_mode or os.getenv("LLM_ROUTING_MODE", "auto")).strip().lower()
        self.timeout = httpx.Timeout(timeout, connect=5.0)
        self._gemini_clients: dict[tuple[str, float], Any] = {}

    def _get_gemini_client(self, model_name: str, temperature: float = 0.0) -> Any:
        api_key = get_gemini_api_key()
        if not api_key:
            raise RuntimeError(
                "Cloud fallback to Gemini requested, but GEMINI_API_KEY is not configured in .env."
            )
        cache_key = (model_name, temperature)
        if cache_key not in self._gemini_clients:
            from langchain_google_genai import ChatGoogleGenerativeAI

            self._gemini_clients[cache_key] = ChatGoogleGenerativeAI(
                model=model_name,
                temperature=temperature,
                api_key=api_key,
            )
        return self._gemini_clients[cache_key]

    def _invoke_ollama(
        self,
        messages: Sequence[dict[str, str]],
        model_name: str,
        temperature: float = 0.0,
        json_mode: bool = False,
    ) -> LLMResponse:
        start = time.perf_counter()
        payload: dict[str, Any] = {
            "model": model_name,
            "messages": list(messages),
            "stream": False,
            "think": False,
            "keep_alive": os.getenv("OLLAMA_KEEP_ALIVE", "30m"),
            "options": {"temperature": temperature},
        }
        if json_mode:
            payload["format"] = "json"

        chat_url = f"{self.ollama_base_url}/api/chat"
        resp = httpx.post(chat_url, json=payload, timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json()
        raw_content = str((data.get("message") or {}).get("content") or "")
        cleaned = strip_think_tags(raw_content)
        latency_ms = int((time.perf_counter() - start) * 1000)

        if not cleaned:
            raise ValueError(f"Ollama model '{model_name}' returned empty content.")

        return LLMResponse(
            content=cleaned,
            provider="ollama",
            model=model_name,
            escalated=False,
            escalation_reason=None,
            latency_ms=latency_ms,
        )

    def _invoke_gemini(
        self,
        messages: Sequence[dict[str, str]],
        model_name: str,
        temperature: float = 0.0,
        escalated: bool = False,
        escalation_reason: Optional[str] = None,
    ) -> LLMResponse:
        api_key = get_gemini_api_key()
        if not api_key:
            raise RuntimeError(
                "Cloud fallback to Gemini requested, but GEMINI_API_KEY is not configured in .env."
            )

        start = time.perf_counter()
        system_parts: list[dict[str, str]] = []
        contents: list[dict[str, Any]] = []
        for msg in messages:
            role = msg.get("role", "user")
            content = msg.get("content", "")
            if role == "system":
                system_parts.append({"text": content})
            elif role == "assistant":
                contents.append({"role": "model", "parts": [{"text": content}]})
            else:
                contents.append({"role": "user", "parts": [{"text": content}]})

        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"temperature": temperature},
        }
        if system_parts:
            payload["systemInstruction"] = {"parts": system_parts}

        candidate_models = []
        for m in (
            model_name,
            "gemini-3.5-flash-lite",
            "gemini-3.6-flash",
            "gemini-3.8-flash",
            "gemini-3.1-flash-lite",
            "gemini-flash-latest",
        ):
            if m and m not in candidate_models:
                candidate_models.append(m)

        last_exc: Optional[Exception] = None
        data: dict[str, Any] = {}
        used_model = model_name
        for cand_model in candidate_models:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{cand_model}:generateContent"
            try:
                resp = httpx.post(
                    url,
                    headers={"x-goog-api-key": api_key},
                    json=payload,
                    timeout=self.timeout,
                )
                if resp.status_code in (404, 429, 503):
                    logger.warning("Gemini model '%s' returned HTTP %s; trying next fallback.", cand_model, resp.status_code)
                    last_exc = httpx.HTTPStatusError(
                        f"Gemini model '{cand_model}' returned HTTP {resp.status_code}",
                        request=resp.request,
                        response=resp,
                    )
                    if resp.status_code == 503:
                        time.sleep(1.0)
                    continue
                resp.raise_for_status()
                data = resp.json()
                used_model = cand_model
                break
            except httpx.TimeoutException as exc:
                logger.warning("Gemini model '%s' timed out; trying next fallback.", cand_model)
                last_exc = exc
                continue
        else:
            raise RuntimeError(f"All Gemini fallback models failed: {last_exc}")

        text_parts: list[str] = []
        for cand in data.get("candidates", []):
            for part in (cand.get("content") or {}).get("parts", []):
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    text_parts.append(part["text"])

        text = strip_think_tags("\n".join(text_parts).strip())
        latency_ms = int((time.perf_counter() - start) * 1000)

        return LLMResponse(
            content=text,
            provider="gemini",
            model=used_model,
            escalated=escalated,
            escalation_reason=escalation_reason,
            latency_ms=latency_ms,
        )

    def invoke(
        self,
        messages: Sequence[dict[str, str]],
        *,
        force_cloud: bool = False,
        escalation_reason: Optional[str] = None,
        routing_mode: Optional[str] = None,
        ollama_model: Optional[str] = None,
        gemini_model: Optional[str] = None,
        temperature: float = 0.0,
        json_mode: bool = False,
    ) -> LLMResponse:
        """Invoke the configured LLM with local-first routing and automatic cloud fallback."""
        mode = (routing_mode or self.routing_mode or "auto").strip().lower()
        active_ollama = ollama_model or self.ollama_model
        active_gemini = gemini_model or self.gemini_model

        # Cloud-only mode
        if mode == "cloud_only":
            return self._invoke_gemini(
                messages,
                model_name=active_gemini,
                temperature=temperature,
                escalated=False,
                escalation_reason=None,
            )

        # Explicit escalation requested by the agent loop (e.g., repeated SQL or retries exhausted)
        if force_cloud and mode == "auto":
            if has_gemini_api_key():
                logger.info(
                    "Escalating to Gemini (%s) due to: %s",
                    active_gemini,
                    escalation_reason or "local_issue",
                )
                return self._invoke_gemini(
                    messages,
                    model_name=active_gemini,
                    temperature=temperature,
                    escalated=True,
                    escalation_reason=escalation_reason or "local_retries_exhausted",
                )
            logger.warning(
                "Escalation requested (%s) but GEMINI_API_KEY is not set; continuing locally.",
                escalation_reason,
            )

        # Primary: Local Ollama
        try:
            return self._invoke_ollama(
                messages,
                model_name=active_ollama,
                temperature=temperature,
                json_mode=json_mode,
            )
        except (
            httpx.TimeoutException,
            httpx.RequestError,
            httpx.HTTPStatusError,
            json.JSONDecodeError,
            ValueError,
        ) as exc:
            reason = (
                "invalid_local_output"
                if isinstance(exc, (json.JSONDecodeError, ValueError))
                else "ollama_unavailable"
            )
            logger.warning(
                "Local Ollama (%s) failed (%s): %s",
                active_ollama,
                reason,
                exc,
            )
            if mode == "auto" and has_gemini_api_key():
                return self._invoke_gemini(
                    messages,
                    model_name=active_gemini,
                    temperature=temperature,
                    escalated=True,
                    escalation_reason=reason,
                )
            raise RuntimeError(
                f"Local Ollama ({active_ollama} at {self.ollama_base_url}) failed ({reason}: {exc}). "
                "Start Ollama or set GEMINI_API_KEY in .env to enable automatic cloud fallback."
            ) from exc


_default_router: Optional[HybridLLMRouter] = None


def get_llm_router() -> HybridLLMRouter:
    """Return a lazily initialized singleton HybridLLMRouter."""
    global _default_router
    if _default_router is None:
        _default_router = HybridLLMRouter()
    return _default_router
