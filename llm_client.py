"""Shared Multi-Provider LLM Client (Gemini primary + OpenAI & xAI Grok fallback) for Recommendation Agents."""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Callable, Dict, List, Optional

from config import settings

log = logging.getLogger(__name__)

GEMINI_MODELS: List[str] = ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-1.5-flash"]
OPENAI_MODEL: str = "gpt-4.1-mini"
XAI_MODEL: str = "grok-4"
XAI_BASE_URL: str = "https://api.x.ai/v1"


def extract_json_object(raw_text: Optional[str]) -> Optional[Dict[str, Any]]:
    """Extract a JSON object from raw LLM output (handling markdown code fences)."""
    if not raw_text or not isinstance(raw_text, str):
        return None
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
        cleaned = cleaned.strip()

    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        pass

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            parsed = json.loads(cleaned[start : end + 1])
            return parsed if isinstance(parsed, dict) else None
        except Exception:
            return None
    return None


def _call_openai_compatible(
    client: Any,
    model_name: str,
    prompt: str,
    max_tokens: int,
    provider_label: str,
) -> Optional[str]:
    """Call an OpenAI-compatible chat completions client and return stripped text."""
    try:
        resp = client.chat.completions.create(
            model=model_name,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.4,
            max_tokens=max_tokens,
        )
        msg = resp.choices[0].message.content if resp.choices else None
        if msg and str(msg).strip():
            return str(msg).strip()
    except Exception as exc:
        log.debug("%s recommendation fallback failed: %s", provider_label, exc)
    return None


def ask_recommendation_llm(
    prompt: str,
    *,
    enable_llm: Optional[bool] = None,
    gemini_api_key: Optional[str] = None,
    openai_api_key: Optional[str] = None,
    xai_api_key: Optional[str] = None,
    llm_timeout_seconds: Optional[float] = None,
    gemini_client_factory: Optional[Callable[[str], Any]] = None,
    openai_client_factory: Optional[Callable[[str, float], Any]] = None,
    xai_client_factory: Optional[Callable[[str, float], Any]] = None,
    max_tokens: int = 700,
) -> Optional[str]:
    """Call Gemini (primary) -> OpenAI (fallback) -> xAI Grok (fallback)."""
    use_llm = settings.enable_llm if enable_llm is None else enable_llm
    if not use_llm:
        return None

    api_gemini = settings.gemini_api_key if gemini_api_key is None else gemini_api_key
    api_openai = settings.openai_api_key if openai_api_key is None else openai_api_key
    api_xai = settings.xai_api_key if xai_api_key is None else xai_api_key
    timeout_secs = (
        settings.llm_timeout_seconds if llm_timeout_seconds is None else llm_timeout_seconds
    )
    if not api_gemini and not api_openai and not api_xai:
        return None

    if api_gemini:
        try:
            if gemini_client_factory is not None:
                client = gemini_client_factory(api_gemini)
                models_to_try = [GEMINI_MODELS[0]]
            else:
                from google import genai

                client = genai.Client(api_key=api_gemini)
                models_to_try = GEMINI_MODELS

            for model_name in models_to_try:
                try:
                    resp = client.models.generate_content(model=model_name, contents=prompt)
                    text = getattr(resp, "text", None)
                    if text and str(text).strip():
                        return str(text).strip()
                except Exception as exc:
                    log.debug("Gemini recommendation call (%s) failed: %s", model_name, exc)
                    if gemini_client_factory is not None:
                        break
        except Exception as exc:
            log.debug("Gemini client initialization failed: %s", exc)

    if api_openai:
        try:
            if openai_client_factory is not None:
                oa = openai_client_factory(api_openai, timeout_secs)
            else:
                from openai import OpenAI

                oa = OpenAI(api_key=api_openai, timeout=timeout_secs)
            result = _call_openai_compatible(oa, OPENAI_MODEL, prompt, max_tokens, "OpenAI")
            if result:
                return result
        except Exception as exc:
            log.debug("OpenAI client initialization failed: %s", exc)

    if api_xai:
        try:
            if xai_client_factory is not None:
                xai_client = xai_client_factory(api_xai, timeout_secs)
            else:
                from openai import OpenAI

                xai_client = OpenAI(
                    api_key=api_xai,
                    base_url=XAI_BASE_URL,
                    timeout=timeout_secs,
                )
            result = _call_openai_compatible(xai_client, XAI_MODEL, prompt, max_tokens, "xAI Grok")
            if result:
                return result
        except Exception as exc:
            log.debug("xAI Grok client initialization failed: %s", exc)

    return None
