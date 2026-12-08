"""Request bodies and response shaping for the JSON API."""
from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field, field_validator

from jobportal.classify.facts import FACT_FIELDS
from jobportal.store import FeedRow, JobDetail

_MAX_FILTERS_BYTES = 20_000
_SCALARS = (str, int, float, bool, type(None))


class UiStateBody(BaseModel):
    last_filters: dict[str, Any] | None = None
    mark_all_seen: bool = False

    @field_validator("last_filters")
    @classmethod
    def _check_filters(cls, v: dict[str, Any] | None) -> dict[str, Any] | None:
        if v is None:
            return v
        for key, value in v.items():
            ok = isinstance(value, _SCALARS) or (
                isinstance(value, list) and all(isinstance(x, _SCALARS) for x in value))
            if not ok:
                raise ValueError(f"filter {key!r} must be a scalar or a list of scalars")
        if len(json.dumps(v)) > _MAX_FILTERS_BYTES:
            raise ValueError("filters too large")
        return v


MAX_DESCRIPTION_IDS = 500


class DescriptionsBody(BaseModel):
    """The feed's Export asks for stored description texts in chunks of job ids."""
    ids: list[int] = Field(default_factory=list, max_length=MAX_DESCRIPTION_IDS)


def feed_row_json(row: FeedRow) -> dict[str, Any]:
    """Compact feed row: member postings are only sent when the row stands for several."""
    d = row.to_dict()
    d["members"] = ([[m.id, m.url, m.locations] for m in row.members] if row.member_count > 1 else [])
    return d


def job_detail_json(detail: JobDetail) -> dict[str, Any]:
    job = detail.job.to_dict()
    job.pop("description", None)
    facts = detail.job.facts
    fact_rows: list[dict[str, Any]] = []
    if facts is not None:
        for name in FACT_FIELDS:
            source = facts.source.get(name)
            fact_rows.append({
                "field": name,
                "value": getattr(facts, name),
                "evidence": facts.evidence.get(name, ""),
                "source": source or "",
                "model": detail.job.ai_model if source == "ai" else None,
                "unsure": name in facts.unsure,
            })
    job["fact_rows"] = fact_rows
    job["members"] = [{"id": m.id, "url": m.url, "locations": m.locations} for m in detail.members]
    job["all_locations"] = detail.locations
    return job
