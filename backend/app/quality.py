"""Deterministic post-checks for synthesizer outputs.

The synthesizer LLM produces chart specs and key findings. LLMs are weak at
two specific things:

1. Chart shape when data has multiple grouping dimensions — e.g., grouping by
   (region, product) but choosing only `region` as x_axis, producing duplicate
   X labels.

2. Superlative claims ("highest", "lowest", "largest") — easy for the LLM
   to assert based on intuition rather than the actual rows.

This module applies deterministic checks AFTER synthesis to catch these
without re-running the LLM (which costs another API call).
"""
from __future__ import annotations

import re
from typing import Any

from app.logging_setup import get_logger

log = get_logger("quality.postchecks")

_SUPERLATIVES = [
    "highest", "lowest", "largest", "smallest", "biggest",
    "most", "least", "best", "worst", "top", "bottom",
    "leading", "trailing",
]


# ---------- Chart fixes ----------

def _detect_duplicate_x_labels(spec: dict[str, Any], rows: list[dict[str, Any]]) -> bool:
    """Return True if rows have duplicate values on spec['x_axis']."""
    x_key = spec.get("x_axis")
    if not x_key or not rows:
        return False
    if x_key not in rows[0]:
        return False
    values = [row.get(x_key) for row in rows]
    return len(values) != len(set(values))


def _composite_x_axis(rows: list[dict[str, Any]], current_x: str) -> str | None:
    """Find a second column that, combined with current_x, makes labels unique.

    Returns the column name to add, or None if no improvement possible.
    """
    if not rows:
        return None
    other_cols = [k for k in rows[0].keys() if k != current_x]
    for col in other_cols:
        # Skip numeric-looking columns; we want a categorical label
        sample = rows[0].get(col)
        if isinstance(sample, (int, float)):
            continue
        composite = [f"{r.get(current_x)} - {r.get(col)}" for r in rows]
        if len(composite) == len(set(composite)):
            return col
    return None


def fix_chart_spec(spec: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Return a possibly-rewritten chart spec.

    If duplicates are found and a composite label resolves them, we:
      1. Add a 'label' column to each row in `rows` (caller passes by ref).
      2. Switch spec['x_axis'] to 'label'.

    If no fix is possible, set spec['_warning'] so the frontend can display.
    """
    if not isinstance(spec, dict) or not rows:
        return spec

    if not _detect_duplicate_x_labels(spec, rows):
        return spec

    current_x = spec["x_axis"]
    composite_col = _composite_x_axis(rows, current_x)

    if composite_col:
        # Mutate rows to add a composite label column
        for row in rows:
            row["label"] = f"{row.get(current_x)} - {row.get(composite_col)}"
        spec = dict(spec)
        spec["x_axis"] = "label"
        log.info(
            "Chart fix: duplicate x-labels on %r, composited with %r -> 'label'",
            current_x, composite_col,
        )
        return spec

    # Couldn't resolve; surface a warning rather than silently shipping bad chart
    spec = dict(spec)
    spec["_warning"] = (
        f"Duplicate values on x-axis '{current_x}'; chart may be misleading."
    )
    log.warning("Chart fix: duplicate x-labels on %r and no resolution found", current_x)
    return spec


# ---------- Superlative claim verification ----------

def _extract_numeric_columns(rows: list[dict[str, Any]]) -> dict[str, list[tuple[Any, float]]]:
    """For each numeric column, return list of (row_label, value).

    The "row_label" is the value of the first non-numeric column in that row.
    """
    if not rows:
        return {}
    cols = list(rows[0].keys())
    label_col = next((c for c in cols if not isinstance(rows[0].get(c), (int, float))), cols[0])

    result: dict[str, list[tuple[Any, float]]] = {}
    for col in cols:
        if col == label_col:
            continue
        values = []
        for row in rows:
            v = row.get(col)
            if isinstance(v, (int, float)):
                values.append((row.get(label_col), float(v)))
        if values:
            result[col] = values
    return result


def check_superlative_claims(
    summary: str,
    findings: list[str],
    sql_rows: list[dict[str, Any]],
) -> list[str]:
    """Return a list of warnings if superlative claims look unsupported.

    Approach: split the text into sentences, then within each sentence look
    for patterns where a specific label is claimed as the superlative.

    We require that the label and superlative word appear in CLOSE proximity
    (within ~6 words of each other) and that no other candidate label sits
    between them — this avoids matching "Japan had the highest revenue but
    India had the lowest" as if it claimed India is highest.
    """
    if not sql_rows:
        return []

    text = " ".join([summary or ""] + (findings or []))
    if not text.strip():
        return []

    text_lower = text.lower()
    if not any(w in text_lower for w in _SUPERLATIVES):
        return []

    warnings: list[str] = []
    numeric_cols = _extract_numeric_columns(sql_rows)
    if not numeric_cols:
        return []

    # Split into rough sentences
    sentences = re.split(r"(?<=[.!?])\s+", text)

    HIGH_WORDS = {"highest", "largest", "biggest", "most", "top", "leading", "best"}
    LOW_WORDS = {"lowest", "smallest", "least", "bottom", "trailing", "worst"}

    for col_name, pairs in numeric_cols.items():
        values_by_label = {str(lbl): val for lbl, val in pairs if lbl is not None}
        if len(values_by_label) < 2:
            continue
        max_label = max(values_by_label, key=values_by_label.get)
        min_label = min(values_by_label, key=values_by_label.get)
        all_labels = set(values_by_label.keys())

        for sentence in sentences:
            tokens = re.findall(r"[A-Za-z0-9_]+", sentence)
            tokens_lower = [t.lower() for t in tokens]

            # Find label positions and superlative positions in this sentence
            label_positions: list[tuple[int, str]] = []
            for i, tok in enumerate(tokens):
                if tok in all_labels:
                    label_positions.append((i, tok))

            for i, tok_low in enumerate(tokens_lower):
                if tok_low not in HIGH_WORDS and tok_low not in LOW_WORDS:
                    continue
                # Find the nearest label within 6 tokens that isn't separated
                # by another label
                closest = None
                closest_dist = 999
                for lp_idx, lp_label in label_positions:
                    dist = abs(lp_idx - i)
                    if dist > 6:
                        continue
                    # Check no other label lies strictly between them
                    lo, hi = min(lp_idx, i), max(lp_idx, i)
                    intervening = [
                        l for (p, l) in label_positions
                        if lo < p < hi and l != lp_label
                    ]
                    if intervening:
                        continue
                    if dist < closest_dist:
                        closest_dist = dist
                        closest = lp_label

                if not closest:
                    continue

                is_high = tok_low in HIGH_WORDS
                actual_winner = max_label if is_high else min_label
                if closest == actual_winner:
                    continue  # claim matches reality

                warnings.append(
                    f"Claim that {closest!r} is {tok_low} in {col_name!r} is inconsistent with data "
                    f"({actual_winner!r} = {values_by_label[actual_winner]:,.0f} "
                    f"{'>' if is_high else '<'} {closest!r} = {values_by_label[closest]:,.0f})."
                )

    return list(dict.fromkeys(warnings))
