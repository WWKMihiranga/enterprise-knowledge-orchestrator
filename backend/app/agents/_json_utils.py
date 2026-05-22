"""Helpers for coercing LLM string output into JSON.

Gemini (like all LLMs) sometimes wraps JSON in markdown fences or
appends prose before/after. We extract robustly.
"""
from __future__ import annotations

import json
import re
from typing import Any


def extract_json(text: str) -> dict[str, Any]:
    """Pull the first JSON object out of an LLM response.

    Strategy:
      1. Strip ```json ... ``` fences.
      2. Find the first {...} balanced region.
      3. Parse it.
    Raises ValueError if nothing parseable is found.
    """
    if not text:
        raise ValueError("Empty response")

    # Strip markdown fences
    cleaned = re.sub(r"```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    cleaned = cleaned.replace("```", "").strip()

    # Try direct parse first
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    # Fallback: find first balanced { ... }
    start = cleaned.find("{")
    if start == -1:
        raise ValueError(f"No JSON object in response: {text[:200]}")

    depth = 0
    in_string = False
    escape = False
    for i in range(start, len(cleaned)):
        ch = cleaned[i]
        if escape:
            escape = False
            continue
        if ch == "\\":
            escape = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return json.loads(cleaned[start : i + 1])

    raise ValueError(f"Unbalanced JSON in response: {text[:200]}")
