"""Automatic sending: a saved filter per candidate; new jobs that match it go to that candidate's Zytheq inbox.

The owner sets the feed's filters, picks a candidate and turns the saved filter on (autosend.js). From then on
ZytheqWorker calls run_presets() about once a minute. A job is sent when

  - the app first saw it after the saved filter was turned on (or its filter was changed),
  - its description has been read and the AI is done with it, so that experience, visa and the like are known
    (after SETTLE_AT_MOST it goes with what is known),
  - the feed would show it with that filter on (pipeline.feed_filter),
  - it was never sent to that candidate before, by hand or automatically, whatever became of it, and
  - the saved filter has not reached its number of jobs for today. What is left over goes the next day, newest first.

It then takes the same way as a job sent by hand: zytheq.queue_jobs, the outbox, the worker. A job that matches the
filters of two candidates goes to both.

The saved filters are one entry in the settings table (KEY). Names of candidates are never written to the log.
"""
from __future__ import annotations

import logging
import threading
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field, fields, replace
from datetime import datetime, timedelta
from typing import Any

from jobportal.pipeline.feed_filter import RowFilter, clean_filter, narrows
from jobportal.pipeline.zytheq import https_url, queue_jobs
from jobportal.store import FeedFilters, FeedRow, Repository
from jobportal.store.db import parse_ts, ts

log = logging.getLogger(__name__)

KEY = "zytheq_presets"
MAX_PRESETS = 50
PER_DAY_DEFAULT = 25
PER_DAY_MAX = 200
LOOK_BACK = timedelta(days=7)            # older jobs are not sent any more, however long a filter has been on
SETTLE_AT_MOST = timedelta(hours=6)      # a job is not held back longer than this for its description or the AI
_CHANGE = threading.Lock()               # the dashboard's requests run in threads of their own


class PresetError(ValueError):
    """A saved filter that cannot be used; the text is for the owner."""


@dataclass(frozen=True)
class Preset:
    id: int
    candidate_id: str
    candidate_name: str
    filter: dict[str, Any]
    since: str                                          # only jobs first seen after this
    summary: list[str] = field(default_factory=list)    # the filter in words, as the feed's chips showed it
    enabled: bool = True
    per_day: int = PER_DAY_DEFAULT
    note: str = ""                                      # why it was turned off by itself


# --------------------------------------------------------------------------- the saved filters

def _load(repo: Repository) -> tuple[list[Preset], int]:
    data = repo.get_setting(KEY, {}) or {}
    known = {f.name for f in fields(Preset)}
    out: list[Preset] = []
    for item in data.get("items", []):
        try:
            preset = Preset(**{k: v for k, v in item.items() if k in known})
            out.append(replace(preset, filter=clean_filter(preset.filter)))
        except (TypeError, AttributeError):
            log.warning("a saved filter for automatic sending could not be read and is skipped")
    return out, max([int(data.get("next", 1)), *(p.id + 1 for p in out)])


def _store(repo: Repository, presets: Sequence[Preset], next_id: int, now: datetime) -> None:
    repo.set_setting(KEY, {"next": next_id, "items": [asdict(p) for p in presets]}, now)


def _checked(raw: Mapping[str, Any]) -> dict[str, Any]:
    cleaned = clean_filter(raw)
    if not narrows(cleaned):
        raise PresetError("Turn on at least one filter first, for example a role, a place or a level. "
                          "Without one, every new job would be sent.")
    return cleaned


def _in_words(summary: Sequence[Any]) -> list[str]:
    return [str(x).strip()[:80] for x in summary if str(x).strip()][:40]


def _limit(per_day: int) -> int:
    return max(1, min(int(per_day), PER_DAY_MAX))


def create(repo: Repository, candidate_id: str, candidate_name: str, raw_filter: Mapping[str, Any],
           summary: Sequence[str], per_day: int, now: datetime) -> Preset:
    cleaned = _checked(raw_filter)
    with _CHANGE:
        presets, next_id = _load(repo)
        if len(presets) >= MAX_PRESETS:
            raise PresetError(f"There are {MAX_PRESETS} saved filters already. Remove one first.")
        preset = Preset(id=next_id, candidate_id=candidate_id.strip(), candidate_name=candidate_name.strip() or candidate_id,
                        filter=cleaned, since=ts(now), summary=_in_words(summary), per_day=_limit(per_day))
        _store(repo, [*presets, preset], next_id + 1, now)
    return preset


def update(repo: Repository, preset_id: int, now: datetime, *, enabled: bool | None = None, per_day: int | None = None,
           raw_filter: Mapping[str, Any] | None = None, summary: Sequence[str] = ()) -> bool:
    """Change a saved filter. Turning it on, or giving it another filter, starts it afresh: only jobs found from
    then on are sent. False when it is gone."""
    changes: dict[str, Any] = {}
    if raw_filter is not None:
        changes.update(filter=_checked(raw_filter), summary=_in_words(summary), since=ts(now))
    if per_day is not None:
        changes["per_day"] = _limit(per_day)
    with _CHANGE:
        presets, next_id = _load(repo)
        old = next((p for p in presets if p.id == preset_id), None)
        if old is None:
            return False
        if enabled is not None:
            changes.update(enabled=enabled, note="")
            if enabled and not old.enabled:
                changes["since"] = ts(now)
        new = replace(old, **changes)
        _store(repo, [new if p.id == preset_id else p for p in presets], next_id, now)
    return True


def remove(repo: Repository, preset_id: int, now: datetime) -> bool:
    """Forget a saved filter. What it sent stays sent."""
    with _CHANGE:
        presets, next_id = _load(repo)
        left = [p for p in presets if p.id != preset_id]
        if len(left) == len(presets):
            return False
        _store(repo, left, next_id, now)
    return True


def stop(repo: Repository, preset_id: int, note: str, now: datetime) -> None:
    """Turn a saved filter off because it cannot work, and say why (shown in the window)."""
    with _CHANGE:
        presets, next_id = _load(repo)
        if any(p.id == preset_id and p.enabled for p in presets):
            _store(repo, [replace(p, enabled=False, note=note) if p.id == preset_id else p for p in presets], next_id, now)
            log.warning("zytheq: saved filter %d was turned off: %s", preset_id, note)


def _today(now: datetime) -> datetime:
    """Midnight on this PC's clock."""
    return now.astimezone().replace(hour=0, minute=0, second=0, microsecond=0)


def describe(repo: Repository, now: datetime) -> list[dict[str, Any]]:
    """The saved filters with what each has sent, for the dashboard."""
    counts = repo.outbox_preset_counts(_today(now))
    presets, _ = _load(repo)
    return [{**asdict(p), "today": counts.get(p.id, (0, 0))[0], "total": counts.get(p.id, (0, 0))[1]} for p in presets]


# --------------------------------------------------------------------------- sending

def stamp(repo: Repository) -> str:
    """Changes when there may be something new to send. "" while no saved filter is on."""
    presets, _ = _load(repo)
    if not any(p.enabled for p in presets):
        return ""
    return f"{repo.feed_stamp(True)}|{[(p.id, p.enabled, p.since, p.per_day) for p in presets]}"


def run_presets(repo: Repository, now: datetime) -> int:
    """One pass over the saved filters. Returns how many jobs were put into the outbox. Synchronous (reads the feed);
    the worker calls it in a thread."""
    presets = [p for p in _load(repo)[0] if p.enabled]
    if not presets:
        return 0
    oldest = max(min(p.since for p in presets), ts(now - LOOK_BACK))
    rows = repo.feed(FeedFilters(first_seen_after=parse_ts(oldest), include_us_person=any(p.filter["us"] for p in presets)))
    if not rows:
        return 0
    unread = repo.jobs_unread([r.id for r in rows])
    settled_by = ts(now - SETTLE_AT_MOST)
    rows = [r for r in rows if https_url(r.url) is not None
            and (r.first_seen_at <= settled_by or (r.ai_state != "pending" and r.id not in unread))]
    tried: dict[str, set[str]] = {}         # group key -> candidates that ever got the job, failed sends included
    live: dict[str, set[str]] = {}          # group key -> candidates it is waiting for or was sent to
    for mark in repo.outbox_marks():
        tried.setdefault(mark["group"], set()).add(mark["cid"])
        if mark["status"] != "failed":
            live.setdefault(mark["group"], set()).add(mark["cid"])
    counts = repo.outbox_preset_counts(_today(now))
    total = 0
    for preset in presets:
        room = preset.per_day - counts.get(preset.id, (0, 0))[0]
        if room <= 0:
            continue
        picked = _pick(preset, rows, tried, live, room, now)
        if not picked:
            continue
        choose = RowFilter(preset.filter, now)
        result = queue_jobs(repo, [choose.posting_for(r) for r in picked], [(preset.candidate_id, preset.candidate_name)], now,
                            preset_id=preset.id)
        for row in picked:                  # the next saved filter sees them as sent ("Not sent" in its filter)
            tried.setdefault(row.group_key, set()).add(preset.candidate_id)
            live.setdefault(row.group_key, set()).add(preset.candidate_id)
        total += result.queued
        if result.queued:
            log.info("zytheq: %d new jobs queued automatically (saved filter %d)", result.queued, preset.id)
    return total


def _pick(preset: Preset, rows: Sequence[FeedRow], tried: Mapping[str, set[str]], live: Mapping[str, set[str]],
          room: int, now: datetime) -> list[FeedRow]:
    """The newest rows that match, at most `room` of them."""
    row_filter = RowFilter(preset.filter, now)
    out: list[FeedRow] = []
    for row in rows:
        if row.first_seen_at < preset.since or preset.candidate_id in tried.get(row.group_key, ()):
            continue
        if row_filter.passes(row, live.get(row.group_key, ())):
            out.append(row)
            if len(out) >= room:
                break
    return out
