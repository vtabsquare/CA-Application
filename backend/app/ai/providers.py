"""One small interface, several AI providers. With none configured the agents still
work from rules and calculations, and say so."""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..config import settings


class AIError(Exception):
    """Message is safe to show to users."""


@dataclass
class Reply:
    text: str
    provider: str
    model: str
    tokens_in: int = 0
    tokens_out: int = 0


def status() -> dict:
    ready = (settings.ai_provider == "claude" and bool(settings.claude_key)) or (settings.ai_provider == "gemini" and bool(settings.gemini_key))
    model = {"claude": settings.claude_model, "gemini": settings.gemini_model}.get(settings.ai_provider, "") if ready else ""
    return {"provider": settings.ai_provider if ready else "", "model": model, "ready": ready}


_PATTERNS = [(re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][0-9A-Z]{3}\b"), "[GSTIN]"), (re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), "[PAN]"), (re.compile(r"\b[A-Z]{4}\d{5}[A-Z]\b"), "[TAN]"),
             (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "[EMAIL]"), (re.compile(r"(?<!\d)(?:\+?91[- ]?)?[6-9]\d{9}(?!\d)"), "[PHONE]"), (re.compile(r"(?<!\d)\d{4}[ -]?\d{4}[ -]?\d{4}(?!\d)"), "[ID NUMBER]")]


def redact(text: str) -> str:
    for rx, label in _PATTERNS:
        text = rx.sub(label, text)
    return text


def _claude(system: str, prompt: str) -> Reply:
    import anthropic

    client = anthropic.Anthropic(api_key=settings.claude_key, timeout=120)
    try:
        r = client.beta.messages.create(model=settings.claude_model, max_tokens=16000, system=system, output_config={"effort": "medium"},
                                        messages=[{"role": "user", "content": prompt}], betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    except anthropic.AuthenticationError:
        raise AIError("The Claude API key was rejected.")
    except anthropic.RateLimitError:
        raise AIError("Claude is busy or the usage limit is reached. Try again shortly.")
    except anthropic.APIStatusError as e:
        raise AIError(f"Claude returned an error (status {e.status_code}).")
    except anthropic.APIConnectionError:
        raise AIError("Could not reach Claude. Check the internet connection.")
    if r.stop_reason == "refusal":
        raise AIError("The AI model declined this request.")
    text = "".join(b.text for b in r.content if b.type == "text").strip()
    if r.stop_reason == "max_tokens":
        text += "\n\n[The reply was cut off at the length limit.]"
    return Reply(text, "claude", r.model, r.usage.input_tokens, r.usage.output_tokens)


def _gemini(system: str, prompt: str) -> Reply:
    import httpx

    try:
        r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{settings.gemini_model}:generateContent", headers={"x-goog-api-key": settings.gemini_key}, timeout=120,
                       json={"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": prompt}]}]})
    except httpx.HTTPError:
        raise AIError("Could not reach Gemini. Check the internet connection.")
    if r.status_code != 200:
        raise AIError({400: "Gemini rejected the request or key.", 403: "The Gemini API key was rejected.", 429: "Gemini is busy or the usage limit is reached. Try again shortly."}.get(r.status_code, f"Gemini returned an error (status {r.status_code})."))
    d = r.json()
    text = "".join(p.get("text", "") for c in d.get("candidates", [])[:1] for p in c.get("content", {}).get("parts", []) if not p.get("thought")).strip()
    u = d.get("usageMetadata", {})
    return Reply(text, "gemini", settings.gemini_model, u.get("promptTokenCount", 0), u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0))


def complete(system: str, prompt: str) -> Reply:
    reply = {"claude": _claude, "gemini": _gemini}[settings.ai_provider](system, redact(prompt))
    if not reply.text:
        raise AIError("The AI model returned an empty reply.")
    return reply
