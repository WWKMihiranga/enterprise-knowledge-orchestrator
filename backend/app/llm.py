"""Single place to construct LLM clients.

Why this exists:
- We want a consistent way to build LLM clients across all agents.
- Free-tier rate limits and transient 5xx errors happen. Centralizing
  the retry policy here means we don't repeat it in every agent.
"""
from __future__ import annotations

import time
from typing import Any

from langchain_groq import ChatGroq

from app.config import (
    GROQ_API_KEY,
    LLM_MODEL_DEFAULT,
    LLM_MODEL_LITE,
)
from app.logging_setup import get_logger

log = get_logger("llm")


def get_llm(model: str | None = None, temperature: float = 0.0) -> ChatGroq:
    """Build a Groq chat client.

    Args:
        model: Override model name. Defaults to LLM_MODEL_DEFAULT (Llama 3.3 70B).
        temperature: 0 for deterministic agent reasoning; raise for creative tasks.
    """
    return ChatGroq(
        model=model or LLM_MODEL_DEFAULT,
        api_key=GROQ_API_KEY,
        temperature=temperature,
        # Keep response sizes reasonable for free-tier TPM budget
        # (Llama 3.3 70B free tier has ~6k TPM; this keeps headroom)
        max_tokens=1024,
        timeout=60,
    )


def get_lite_llm(temperature: float = 0.0) -> ChatGroq:
    """Cheaper / higher-RPM model for routing & classification."""
    return get_llm(model=LLM_MODEL_LITE, temperature=temperature)


def invoke_with_retry(
    llm: ChatGroq,
    prompt: Any,
    max_retries: int = 4,
    base_delay: float = 2.0,
) -> str:
    """Invoke an LLM with exponential backoff on rate-limit / transient errors.

    Returns the response content as a string. Re-raises after exhausting retries.
    """
    last_err: Exception | None = None
    for attempt in range(max_retries):
        try:
            resp = llm.invoke(prompt)
            return resp.content if hasattr(resp, "content") else str(resp)
        except Exception as e:  # broad: SDK raises a variety of types
            msg = str(e).lower()
            is_retriable = (
                "429" in msg
                or "rate" in msg
                or "quota" in msg
                or "timeout" in msg
                or "503" in msg
                or "502" in msg
                or "overloaded" in msg
            )
            last_err = e
            if not is_retriable or attempt == max_retries - 1:
                raise
            delay = base_delay * (2 ** attempt)
            log.warning(
                "LLM call failed (attempt %d/%d, retriable). Sleeping %.1fs. err=%s",
                attempt + 1, max_retries, delay, str(e)[:200],
            )
            time.sleep(delay)
    raise last_err if last_err else RuntimeError("LLM retry exhausted")
