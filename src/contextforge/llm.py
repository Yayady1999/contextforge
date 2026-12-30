"""LLM provider adapters (OpenAI, Anthropic, Gemini, Ollama) with explicit consent enforcement."""

from __future__ import annotations

import os
from abc import ABC, abstractmethod

import httpx

from contextforge.models import ContextForgeConfig


class ExternalLLMConsentError(PermissionError):
    """Raised when an external LLM call is attempted without explicit user consent."""


class LLMAdapter(ABC):
    name: str
    is_external: bool = True

    @abstractmethod
    def complete(self, prompt: str, system: str | None = None) -> str:
        """Send a prompt to the provider and return the text response."""


class LocalFallbackAdapter(LLMAdapter):
    """Offline fallback adapter requiring no API keys or network calls."""

    name = "none"
    is_external = False

    def complete(self, prompt: str, system: str | None = None) -> str:
        return (
            "No external LLM provider configured. "
            "Use the retrieved context package directly with your coding agent."
        )


class OllamaAdapter(LLMAdapter):
    name = "ollama"
    is_external = False

    def __init__(self, model: str = "llama3.1", base_url: str | None = None) -> None:
        self.model = model
        self.base_url = (base_url or os.getenv("OLLAMA_HOST", "http://localhost:11434")).rstrip("/")

    def complete(self, prompt: str, system: str | None = None) -> str:
        payload: dict[str, object] = {"model": self.model, "prompt": prompt, "stream": False}
        if system:
            payload["system"] = system
        resp = httpx.post(f"{self.base_url}/api/generate", json=payload, timeout=60.0)
        resp.raise_for_status()
        return str(resp.json().get("response", ""))


class OpenAIAdapter(LLMAdapter):
    name = "openai"

    def __init__(self, model: str = "gpt-4o-mini", api_key: str | None = None) -> None:
        self.model = model
        self.api_key = api_key or os.getenv("OPENAI_API_KEY", "")

    def complete(self, prompt: str, system: str | None = None) -> str:
        if not self.api_key:
            raise ValueError("OPENAI_API_KEY is not set")
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        resp = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={"model": self.model, "messages": messages},
            timeout=60.0,
        )
        resp.raise_for_status()
        return str(resp.json()["choices"][0]["message"]["content"])


class AnthropicAdapter(LLMAdapter):
    name = "anthropic"

    def __init__(self, model: str = "claude-sonnet-4-20250514", api_key: str | None = None) -> None:
        self.model = model
        self.api_key = api_key or os.getenv("ANTHROPIC_API_KEY", "")

    def complete(self, prompt: str, system: str | None = None) -> str:
        if not self.api_key:
            raise ValueError("ANTHROPIC_API_KEY is not set")
        body: dict[str, object] = {
            "model": self.model,
            "max_tokens": 1024,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system:
            body["system"] = system
        resp = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json=body,
            timeout=60.0,
        )
        resp.raise_for_status()
        return str(resp.json()["content"][0]["text"])


class GeminiAdapter(LLMAdapter):
    name = "gemini"

    def __init__(self, model: str = "gemini-2.0-flash", api_key: str | None = None) -> None:
        self.model = model
        self.api_key = api_key or os.getenv("GEMINI_API_KEY", "")

    def complete(self, prompt: str, system: str | None = None) -> str:
        if not self.api_key:
            raise ValueError("GEMINI_API_KEY is not set")
        text = f"{system}\n\n{prompt}" if system else prompt
        resp = httpx.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
            params={"key": self.api_key},
            json={"contents": [{"parts": [{"text": text}]}]},
            timeout=60.0,
        )
        resp.raise_for_status()
        return str(resp.json()["candidates"][0]["content"]["parts"][0]["text"])


def get_llm_adapter(config: ContextForgeConfig) -> LLMAdapter:
    provider = config.llm_provider.lower().strip()
    if provider in ("", "none", "local"):
        return LocalFallbackAdapter()
    if provider == "ollama":
        return OllamaAdapter(model=config.llm_model or "llama3.1")
    if not config.allow_external_llm:
        raise ExternalLLMConsentError(
            f"External LLM provider '{provider}' requires allow_external_llm=true in .contextforge/config.json"
        )
    if provider == "openai":
        return OpenAIAdapter(model=config.llm_model or "gpt-4o-mini")
    if provider == "anthropic":
        return AnthropicAdapter(model=config.llm_model or "claude-sonnet-4-20250514")
    if provider == "gemini":
        return GeminiAdapter(model=config.llm_model or "gemini-2.0-flash")
    raise ValueError(f"Unsupported LLM provider: {provider}")
