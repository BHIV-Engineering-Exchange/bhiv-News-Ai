"""Pluggable LLM client for Samachar summarization, vetting, and prompt generation.

Supports BHIV Uniguru / OpenAI-compatible endpoints, Groq (free-tier open-weights),
Google Gemini (free-tier), OpenAI, and xAI Grok without hardcoded dead tunnels.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, Optional

import httpx


_PLACEHOLDER_PATTERNS = (
    "sk-...",
    "xai-...",
    "your_",
    "your-",
    "placeholder",
    "change-me",
    "d52770bec07e.ngrok-free.app",
    "249b3496e9d6.ngrok-free.app",
    "8631fce525d3.ngrok-free.app",
)


def _clean_secret(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    stripped = value.strip()
    if not stripped:
        return None
    lowered = stripped.lower()
    if any(marker in lowered for marker in _PLACEHOLDER_PATTERNS):
        return None
    if len(stripped) < 10 and not lowered.startswith(("http://", "https://")):
        return None
    return stripped


def _extract_json_object(raw_text: str) -> Optional[Dict[str, Any]]:
    if not raw_text:
        return None
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL | re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    else:
        brace_match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if brace_match:
            cleaned = brace_match.group(0).strip()
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


class SamacharLLMClient:
    """Unified async LLM caller with clean provider fallback and zero stale defaults."""

    @staticmethod
    def get_configured_providers() -> list[Dict[str, str]]:
        """Discover configured, non-placeholder LLM providers in priority order."""
        providers: list[Dict[str, str]] = []

        # 1. Explicit BHIV Uniguru / Custom OpenAI-compatible server (when live)
        uniguru_url = _clean_secret(os.getenv("UNIGURU_API_URL"))
        if uniguru_url:
            providers.append(
                {
                    "name": "uniguru",
                    "type": "openai_compat",
                    "url": uniguru_url.rstrip("/"),
                    "api_key": _clean_secret(os.getenv("UNIGURU_API_KEY")) or "",
                    "model": (os.getenv("UNIGURU_MODEL") or "uniguru-stage1").strip(),
                }
            )

        blackhole_url = _clean_secret(os.getenv("BLACKHOLE_LLM_URL"))
        if blackhole_url:
            providers.append(
                {
                    "name": "blackhole-llm",
                    "type": "openai_compat",
                    "url": blackhole_url.rstrip("/"),
                    "api_key": _clean_secret(os.getenv("BLACKHOLE_LLM_API_KEY")) or "",
                    "model": (os.getenv("BLACKHOLE_LLM_MODEL") or "llama3.1").strip(),
                }
            )

        # 2. Groq API (free-tier hosting open-source Llama/Mixtral models)
        groq_key = _clean_secret(os.getenv("GROQ_API_KEY"))
        if groq_key:
            providers.append(
                {
                    "name": "groq",
                    "type": "openai_compat",
                    "url": "https://api.groq.com/openai/v1/chat/completions",
                    "api_key": groq_key,
                    "model": (os.getenv("GROQ_MODEL") or "llama-3.3-70b-versatile").strip(),
                }
            )

        # 3. Google Gemini API (free-tier REST endpoint)
        gemini_key = _clean_secret(os.getenv("GEMINI_API_KEY"))
        if gemini_key:
            model = (os.getenv("GEMINI_MODEL") or "gemini-2.5-flash").strip()
            providers.append(
                {
                    "name": "gemini",
                    "type": "gemini",
                    "url": f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    "api_key": gemini_key,
                    "model": model,
                }
            )

        # 4. OpenAI (opt-in via ENABLE_OPENAI=1 or valid OPENAI_API_KEY)
        if os.getenv("ENABLE_OPENAI", "0").strip() == "1":
            openai_key = _clean_secret(os.getenv("OPENAI_API_KEY"))
            if openai_key:
                providers.append(
                    {
                        "name": "openai",
                        "type": "openai_compat",
                        "url": "https://api.openai.com/v1/chat/completions",
                        "api_key": openai_key,
                        "model": (os.getenv("OPENAI_MODEL") or "gpt-4o-mini").strip(),
                    }
                )

        # 5. xAI Grok (opt-in via ENABLE_GROK=1)
        if os.getenv("ENABLE_GROK", "0").strip() == "1":
            grok_key = _clean_secret(os.getenv("GROK_API_KEY"))
            if grok_key:
                providers.append(
                    {
                        "name": "grok",
                        "type": "openai_compat",
                        "url": "https://api.x.ai/v1/chat/completions",
                        "api_key": grok_key,
                        "model": (os.getenv("GROK_MODEL") or "grok-2-latest").strip(),
                    }
                )

        return providers

    @classmethod
    async def complete_text(
        cls,
        *,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 400,
        temperature: float = 0.2,
        timeout: float = 20.0,
    ) -> Optional[Dict[str, str]]:
        """Execute a completion against the first healthy configured provider."""
        providers = cls.get_configured_providers()
        if not providers:
            return None

        async with httpx.AsyncClient(timeout=timeout) as client:
            for provider in providers:
                try:
                    if provider["type"] == "gemini":
                        resp = await client.post(
                            provider["url"],
                            params={"key": provider["api_key"]},
                            json={
                                "system_instruction": {"parts": [{"text": system_prompt}]},
                                "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                                "generationConfig": {
                                    "temperature": temperature,
                                    "maxOutputTokens": max_tokens,
                                },
                            },
                        )
                        if resp.status_code != 200:
                            continue
                        data = resp.json()
                        candidates = data.get("candidates") or []
                        parts = (
                            candidates[0].get("content", {}).get("parts", [])
                            if candidates
                            else []
                        )
                        text = "".join(str(p.get("text") or "") for p in parts).strip()
                        if text:
                            return {"text": text, "model": f"gemini:{provider['model']}", "provider": "gemini"}
                    else:
                        endpoint = provider["url"]
                        if not endpoint.endswith("/chat/completions") and not endpoint.endswith("/generate"):
                            endpoint = f"{endpoint}/v1/chat/completions"
                        headers = {"Content-Type": "application/json"}
                        if provider["api_key"]:
                            headers["Authorization"] = f"Bearer {provider['api_key']}"
                        resp = await client.post(
                            endpoint,
                            headers=headers,
                            json={
                                "model": provider["model"],
                                "messages": [
                                    {"role": "system", "content": system_prompt},
                                    {"role": "user", "content": user_prompt},
                                ],
                                "temperature": temperature,
                                "max_tokens": max_tokens,
                            },
                        )
                        if resp.status_code != 200:
                            continue
                        data = resp.json()
                        text = (
                            data.get("choices", [{}])[0].get("message", {}).get("content")
                            or data.get("response")
                            or data.get("summary")
                            or ""
                        ).strip()
                        if text:
                            return {
                                "text": text,
                                "model": f"{provider['name']}:{provider['model']}",
                                "provider": provider["name"],
                            }
                except Exception:
                    continue
        return None

    @classmethod
    async def complete_json(
        cls,
        *,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 600,
        temperature: float = 0.1,
        timeout: float = 20.0,
    ) -> Optional[Dict[str, Any]]:
        """Execute a completion and parse a JSON dictionary from the response."""
        result = await cls.complete_text(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            max_tokens=max_tokens,
            temperature=temperature,
            timeout=timeout,
        )
        if not result:
            return None
        parsed = _extract_json_object(result["text"])
        if parsed is None:
            return None
        parsed["_llm_model"] = result["model"]
        parsed["_llm_provider"] = result["provider"]
        return parsed
