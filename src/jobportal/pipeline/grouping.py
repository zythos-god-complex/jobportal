"""Group the same job posted for several locations into one feed row (PLAN.md section 9)."""
from __future__ import annotations

import hashlib
import re

from jobportal.models import JobListing
from jobportal.pipeline.titles import normalise_title

_LOCATION_LINE = re.compile(r"^\s*(?:work\s+|office\s+|job\s+)?locations?\b\s*[:\-]?", re.IGNORECASE)
_OFFICE_LINE = re.compile(r"^\s*(?:offices?|where)\s*:", re.IGNORECASE)


def _norm_company(company: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", company.lower()).split())


def _squash(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def description_fingerprint(description: str, locations: list[str]) -> str:
    """Hash of the description with location lines removed, so postings that differ only by place match."""
    known = {_squash(loc) for loc in locations if loc.strip()}
    kept = [ln for ln in description.splitlines()
            if not (_LOCATION_LINE.match(ln) or _OFFICE_LINE.match(ln) or _squash(ln) in known)]
    return hashlib.sha256(_squash(" ".join(kept)).encode()).hexdigest()[:16]


def group_key(company: str, listing: JobListing) -> str:
    """The ATS's shared id when there is one; else title plus description fingerprint.
    Without a description nothing can show two postings are the same job, so the posting stands alone."""
    prefix = _norm_company(company)
    if listing.group_key:
        return f"{prefix}|ats|{listing.group_key}"
    if not (listing.description or "").strip():
        return f"{prefix}|job|{listing.job_id}"
    fingerprint = description_fingerprint(listing.description, listing.locations)
    return f"{prefix}|text|{normalise_title(listing.title)}|{fingerprint}"
