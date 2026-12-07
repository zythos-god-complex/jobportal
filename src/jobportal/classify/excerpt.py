"""Builds the short excerpt sent to the AI for unsure fields, and the cache key for its answer."""
from __future__ import annotations

import hashlib

from jobportal.classify.patterns import FIELD_TRIGGERS
from jobportal.classify.rules import segment


def build_excerpt(text: str, unsure: list[str], max_chars: int = 2500) -> str:
    """Only sentences containing trigger words for the unsure fields, one neighbouring sentence on each
    side, and the requirement-section heading each of them sits under. Hard-capped at max_chars.
    Deterministic: output is in text order; under the cap, trigger sentences win over headings,
    headings over neighbours, earlier over later."""
    triggers = [FIELD_TRIGGERS[f] for f in dict.fromkeys(unsure) if f in FIELD_TRIGGERS]
    if not triggers or max_chars <= 0:
        return ""
    sents = segment(text)
    heading_of: list[int | None] = []
    current: int | None = None
    for i, s in enumerate(sents):
        if s.heading:
            current = i if s.section is not None else None
        heading_of.append(current)

    hits = [i for i, s in enumerate(sents) if any(rx.search(s.text) for rx in triggers)]
    hit_set = set(hits)
    headings = sorted({h for i in hits if (h := heading_of[i]) is not None} - hit_set)
    taken = hit_set.union(headings)
    neighbours = sorted(
        {j for i in hits for j in (i - 1, i + 1) if 0 <= j < len(sents)} - taken
    )

    chosen: dict[int, str] = {}
    used = 0
    for i in (*hits, *headings, *neighbours):
        piece = sents[i].text
        cost = len(piece) + (1 if chosen else 0)
        if used + cost <= max_chars:
            chosen[i] = piece
            used += cost
        elif not chosen:
            chosen[i] = piece[:max_chars]
            used = max_chars
    return "\n".join(chosen[i] for i in sorted(chosen))


def excerpt_hash(excerpt: str, prompt_version: str) -> str:
    """Cache key: SHA-256 of the prompt version and the exact text sent."""
    return hashlib.sha256(f"{prompt_version}\x00{excerpt}".encode("utf-8")).hexdigest()
