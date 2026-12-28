"""Sending chosen jobs to Zytheq, the owner's job-application helper (an outside service of his own).

A job is sent because the owner ticked it in the feed (or pressed the button on its page) and chose which candidate
it is for, or because it matches a filter he saved for a candidate and turned on (pipeline.autosend). Both ways end
in queue_jobs(), which builds the request body at that moment and stores it in the outbox table. ZytheqWorker, a
small asyncio task of its own, runs the saved filters, delivers the rows one at a time and records what the inbox
answered:

    2xx                      saved (also when the inbox says it already had the job)       -> sent
    400, 413, 422            the inbox will never take this body                            -> failed
    401, 403, 404, 405       the key or the address is wrong: stop for a while              -> waits, costs no try
    no answer at all         no connection: stop for a moment                               -> waits, costs no try
    anything else            safe to repeat                                                 -> tried again, eight times

The inbox address holds a key and is a secret. It comes from the .env file (ZYTHEQ_INBOX_URL), is never stored in
the database, never sent to the browser and never written to the log (logging_setup redacts it; the errors kept
here name a status code or an error class, never the address).

This is not job-site fetching: PoliteFetcher, robots.txt and the per-host limits are about other people's sites.
The owner's own endpoint gets an HTTP client of its own, at a few requests a second.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx

from jobportal.store import CompanyRow, GroupMember, JobRow, OutboxRow, Repository, utcnow
from jobportal.store.db import parse_ts, ts

log = logging.getLogger(__name__)

ENV_NAME = "ZYTHEQ_INBOX_URL"
MAX_JOBS_PER_SEND = 2000            # jobs in one click (the dashboard asks twice well below this)
MAX_CANDIDATES_PER_SEND = 10
DESCRIPTION_MAX = 30_000            # the inbox cuts a description here, so it is cut before sending
MAX_OTHER_POSTINGS = 30
HOLD_FOR_DESCRIPTION = timedelta(minutes=40)   # a job chosen before its description was read waits this long at most
HOLD_RECHECK_S = 60.0
RECHECK_OPEN_AFTER = timedelta(hours=1)        # a row older than this is only sent if its posting is still open
BATCH = 25
GAP_S = 0.25                        # between two sends: at most four a second
IDLE_POLL_S = 60.0
RETRY_S = (30, 120, 600, 1800, 3600, 3 * 3600, 6 * 3600)   # wait after try 1, 2, ...; after the last the row fails
PAUSE_UNREACHABLE_S = 30.0
PAUSE_REFUSED_S = 900.0
CANDIDATES_TTL_S = 300.0
AUTO_EVERY_S = 20.0                 # the saved filters are looked at no more often than this ...
AUTO_RECHECK_S = 600.0              # ... and at least this often, also when no job changed (a new day, the 6 hours are up)
MAX_CANDIDATES_LISTED = 200

ROLE_LABELS = {
    "product_manager": "Product Manager", "business_analyst": "Business Analyst", "ai_engineer": "AI Engineer",
    "software_engineer": "Software Engineer", "cybersecurity": "Cybersecurity",
}
SETUP_HINT = "Check the ZYTHEQ_INBOX_URL line in the .env file, then stop and start the app."


class ZytheqError(Exception):
    """A problem worth showing to the owner as it is (the text never contains the address or the key)."""


# --------------------------------------------------------------------------- the address

@dataclass(frozen=True)
class Inbox:
    url: str = field(repr=False)     # the whole address, key included: a secret
    host: str = ""


def inbox_from_env(env: Mapping[str, str]) -> tuple[Inbox | None, str]:
    """(inbox, problem). No variable: (None, ""). A variable that cannot work: (None, what is wrong with it)."""
    raw = (env.get(ENV_NAME) or "").strip().strip("'\"").strip()
    if not raw:
        return None, ""
    try:
        parts = urlsplit(raw)
        host = parts.hostname or ""
    except ValueError:
        return None, f"{ENV_NAME} in the .env file is not a web address."
    if parts.scheme.lower() != "https" or not host:
        return None, f"{ENV_NAME} in the .env file must be an address that starts with https://"
    if not any(name.lower() == "key" and value for name, value in parse_qsl(parts.query)):
        return None, f"{ENV_NAME} in the .env file has no key (the address must end with ?key=...)."
    return Inbox(url=raw, host=host), ""


# --------------------------------------------------------------------------- the request body

def https_url(url: str | None) -> str | None:
    """The posting address as the inbox accepts it (https only), or None when there is no usable one."""
    u = (url or "").strip()
    if u[:7].lower() == "http://":
        u = "https://" + u[7:]
    if u[:8].lower() != "https://":
        return None
    try:
        return u if urlsplit(u).hostname else None
    except ValueError:
        return None


def job_key(job: JobRow, company: CompanyRow | None) -> str:
    """The id Zytheq knows a job by: "<system>:<board id>:<the source's own job id>". The same posting always
    gets the same key, whatever happens to this database."""
    system = (job.company_ats_type or job.source_family or "site").strip().lower()
    board = ""
    if company is not None:
        board = (company.ats_id or company.csv_key or "").strip()
    key = f"{system}:{board or job.company_id}:{job.job_id}"
    if len(key) > 200:
        key = key[:150] + ":" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:24]
    return key


def needs_description(job: JobRow) -> bool:
    """True while an open job's description has simply not been read yet (it will be, at the next check)."""
    return job.state == "open" and not (job.description or "").strip() and not job.details_fetched


def build_body(job: JobRow, members: Sequence[GroupMember], all_locations: Sequence[str],
               company: CompanyRow | None) -> dict[str, Any] | None:
    """The inbox request for one posting, with "destination" left empty (it is set per candidate). `job` must
    be loaded with its description. None when the posting has no https address (the inbox refuses those)."""
    url = https_url(job.url)
    if url is None:
        return None
    locations: list[str] = []
    for loc in [*job.locations, *all_locations]:      # the chosen posting's own places first
        text = str(loc).strip()
        if text and text not in locations:
            locations.append(text)
    others = []
    for m in members:
        if m.id == job.id:
            continue
        other_url = https_url(m.url)
        if other_url and len(others) < MAX_OTHER_POSTINGS:
            others.append({"url": other_url, "locations": [str(x) for x in m.locations]})
    description = (job.description or "").strip()
    if not description:
        description_state = "not_read_yet" if needs_description(job) else "none"
    elif len(description) > DESCRIPTION_MAX:
        description, description_state = description[:DESCRIPTION_MAX], "cut"
    else:
        description_state = "full"
    facts = job.facts
    return {
        "id": job_key(job, company),
        "search": ROLE_LABELS.get(job.role or "", job.role or ""),
        "destination": "",
        "primary": {"title": job.title, "company": job.company_name, "url": url, "salary": None},
        "more": {
            "description": description,
            "description_state": description_state,          # full | cut | not_read_yet | none
            "location": "; ".join(locations),
            "locations": locations,
            "other_postings": others,                        # the same job in its other places
            "workplace": job.workplace or (facts.workplace if facts else None),
            "job_type": job.employment_type or (facts.job_type if facts else None),
            # Required years only; preferred ones are named in the notes ("experience preferred").
            "min_years": facts.min_years if facts and not facts.years_preferred else None,
            "max_years": facts.max_years if facts and not facts.years_preferred else None,
            "sponsorship": facts.sponsorship if facts else None,
            "citizens_only": facts.citizen_only if facts else None,
            "us_persons_only": facts.us_person_only if facts else None,
            "clearance": facts.clearance if facts else None,
            "facts_state": "not_read_yet" if facts is None else ("ai_still_reading" if job.ai_state == "pending" else "read"),
            "posted_at": ts(job.posted_at) if job.posted_at else None,
            "first_seen_at": ts(job.first_seen_at),
            "role": job.role,
            "role_matched_by": job.role_keyword,
            "department": job.department,
            "notes": list(job.labels),
            "company_lists": list(job.company_groups),
            "source_system": (job.company_ats_type or job.source_family or "").lower(),
            "source_job_id": job.job_id,
            "sent_by": "jobportal",
        },
    }


# --------------------------------------------------------------------------- queueing (called by the dashboard)

@dataclass
class QueueResult:
    queued: int = 0        # new sends
    requeued: int = 0      # sends that had failed (or were forced) and are waiting again
    already: int = 0       # left alone: that job is already waiting or sent for that candidate
    missing: int = 0       # jobs that are gone or closed
    no_link: int = 0       # jobs without an https posting address
    held: int = 0          # of the queued ones: waiting for their description to be read first
    jobs: int = 0          # jobs that produced at least one send


def queue_jobs(repo: Repository, job_ids: Sequence[int], candidates: Sequence[tuple[str, str]], now: datetime, *,
               force: bool = False, preset_id: int | None = None) -> QueueResult:
    """Put the chosen postings (jobs.id) into the outbox for the chosen candidates ((id, name) pairs).

    A job that is already waiting or sent for a candidate is left alone, also when it was sent as the same job
    in another place (unless force). Bodies are built first, from reads only; the rows are then written in one
    short transaction. Synchronous; the dashboard calls it from a worker thread. `preset_id`: the saved filter that
    chose them (pipeline.autosend)."""
    out = QueueResult()
    people: dict[str, str] = {}
    for cid, name in candidates:
        cid = str(cid or "").strip()
        if cid and cid not in people:
            people[cid] = str(name or "").strip() or cid
    companies: dict[int, CompanyRow | None] = {}
    pending: list[dict[str, Any]] = []
    drop: list[int] = []
    for pk in dict.fromkeys(int(i) for i in job_ids):
        detail = repo.job_detail(pk)
        if detail is None or detail.job.state != "open":
            out.missing += 1
            continue
        job = detail.job
        if job.company_id not in companies:
            companies[job.company_id] = repo.get_company(job.company_id)
        body = build_body(job, detail.members, detail.locations, companies[job.company_id])
        if body is None:
            out.no_link += 1
            continue
        hold = now + HOLD_FOR_DESCRIPTION if needs_description(job) else None
        existing = repo.outbox_for_jobs(repo.group_job_pks(job.group_key) or [job.id])
        added = False
        for cid, name in people.items():
            mine = [row for row in existing if row.candidate_id == cid]
            if not force and any(row.status != "failed" for row in mine):
                out.already += 1
                continue
            # a failed send of the same job in another place is replaced by this one
            drop += [row.id for row in mine if row.status == "failed" and row.job_key != body["id"]]
            pending.append({
                "job_key": body["id"], "job_pk": job.id, "company_name": job.company_name, "title": job.title,
                "url": body["primary"]["url"], "candidate_id": cid, "candidate_name": name,
                "payload": {**body, "destination": cid}, "hold_until": hold,
            })
            added = True
        out.jobs += int(added)
    with repo.transaction():
        repo.outbox_delete(drop)
        for item in pending:
            what = repo.outbox_put(now=now, force=force, preset_id=preset_id, **item)
            if what == "already":
                out.already += 1
                continue
            if what == "queued":
                out.queued += 1
            else:
                out.requeued += 1
            if item["hold_until"] is not None:
                out.held += 1
    return out


# --------------------------------------------------------------------------- the worker

def _retry_after(attempts_so_far: int, now: datetime) -> datetime | None:
    """When to try again after a failed try (attempts_so_far tries were made before it). None = give up."""
    if attempts_so_far >= len(RETRY_S):
        return None
    return now + timedelta(seconds=RETRY_S[attempts_so_far])


class ZytheqWorker:
    """Delivers the outbox. One request at a time; a wrong key or an unreachable service pauses it instead of
    burning through the rows."""

    def __init__(self, repo: Repository, inbox: Inbox, *, user_agent: str,
                 client: httpx.AsyncClient | None = None) -> None:
        self.repo, self.inbox = repo, inbox
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(connect=10.0, read=30.0, write=30.0, pool=10.0),
            headers={"User-Agent": user_agent, "Accept": "application/json"}, follow_redirects=False)
        self._stop = asyncio.Event()
        self._wake = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._pause_until: datetime | None = None
        self._down_streak = 0           # tries in a row that got no answer at all: each one doubles the pause
        self._purged_on = ""
        self._people: list[dict[str, str]] = []
        self._people_at: datetime | None = None
        self._auto_at: datetime | None = None       # the last look at the saved filters
        self._auto_stamp = ""
        self._auto_run: asyncio.Future[int] | None = None
        self.problem = ""               # shown on the dashboard while the inbox cannot be used

    # -- life cycle

    def start(self) -> asyncio.Task[None]:
        self._task = asyncio.create_task(self.run(), name="zytheq-worker")
        return self._task

    async def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        if self._auto_run is not None:          # it runs in a thread and still uses the database
            await asyncio.gather(self._auto_run, return_exceptions=True)
        if self._owns_client:
            await self._client.aclose()

    def wake(self) -> None:
        """Something was queued (or the owner asked for another try): look at the outbox now. Call on the
        worker's own event loop (web.wiring hands it over with call_soon_threadsafe)."""
        self._pause_until = None
        self._wake.set()

    def status(self) -> dict[str, Any]:
        paused = self._pause_until is not None and utcnow() < self._pause_until
        return {"enabled": True, "problem": self.problem, "paused": paused}

    async def run(self) -> None:
        while not self._stop.is_set():
            self._wake.clear()
            await self._auto()
            try:
                pause = await self.once()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("zytheq worker iteration failed")
                pause = 60.0
            if pause <= 0:
                await asyncio.sleep(0)
                continue
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=pause)
            except asyncio.TimeoutError:
                pass

    # -- the saved filters (pipeline.autosend)

    async def _auto(self) -> None:
        """Put new jobs that match a saved filter into the outbox, when there may be any."""
        from jobportal.pipeline import autosend      # autosend uses queue_jobs from this module

        now = utcnow()
        since = None if self._auto_at is None else (now - self._auto_at).total_seconds()
        if since is not None and since < AUTO_EVERY_S:
            return
        try:
            stamp = autosend.stamp(self.repo)
            if stamp == self._auto_stamp and since is not None and since < AUTO_RECHECK_S:
                return
            self._auto_at, self._auto_stamp = now, stamp
            if not stamp:
                return
            self._auto_run = asyncio.ensure_future(asyncio.to_thread(autosend.run_presets, self.repo, now))
            await asyncio.shield(self._auto_run)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("zytheq: the saved filters could not be run")

    # -- one pass over the outbox

    async def once(self) -> float:
        """Deliver the rows that are due (one batch). Returns the seconds to wait before the next look."""
        now = utcnow()
        day = now.strftime("%Y-%m-%d")
        if day != self._purged_on:
            self._purged_on = day
            try:
                self.repo.outbox_purge(now)
            except Exception:
                log.exception("zytheq: could not tidy the outbox")
        if self._pause_until is not None:
            left = (self._pause_until - now).total_seconds()
            if left > 0:
                return min(left, IDLE_POLL_S)
            self._pause_until = None
        rows = self.repo.outbox_due(now, BATCH)
        if not rows:
            wait = self.repo.outbox_wait_s(now)
            return IDLE_POLL_S if wait is None else min(max(wait, 1.0), IDLE_POLL_S)
        tally = {"sent": 0, "failed": 0, "retry": 0, "held": 0, "waiting": 0}
        for row in rows:
            if self._stop.is_set():
                break
            try:
                outcome = await self._deliver(row)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.exception("zytheq: sending outbox row %d failed unexpectedly", row.id)
                self.repo.outbox_tried(row.id, utcnow(), f"Unexpected error ({type(exc).__name__}).",
                                       next_try_at=_retry_after(row.attempts, utcnow()))
                outcome = "retry"
            tally[outcome if outcome in tally else "retry"] += 1
            if self._pause_until is not None:      # the key was refused or the service is down: stop this pass
                break
            if outcome != "held":
                await asyncio.sleep(GAP_S)
        if tally["sent"] or tally["failed"] or tally["retry"]:
            waiting = self.repo.outbox_counts()["waiting"]
            log.info("zytheq: %d sent, %d to try again, %d failed; %d still waiting",
                     tally["sent"], tally["retry"], tally["failed"], waiting)
        if self._pause_until is not None:
            return min(max((self._pause_until - utcnow()).total_seconds(), 1.0), IDLE_POLL_S)
        return 0.0 if len(rows) >= BATCH else 1.0

    def _pause(self, seconds: float, problem: str) -> None:
        self._pause_until = utcnow() + timedelta(seconds=seconds)
        if problem != self.problem:        # said once, not at every try
            log.warning("zytheq: %s", problem)
        self.problem = problem

    def _working(self) -> None:
        if self.problem:
            log.info("zytheq: working again")
        self.problem = ""
        self._down_streak = 0

    def _again(self, row: OutboxRow, now: datetime, error: str) -> str:
        next_try = _retry_after(row.attempts, now)
        self.repo.outbox_tried(row.id, now, error, next_try_at=next_try)
        return "retry" if next_try is not None else "failed"

    def _wait(self, row: OutboxRow, now: datetime, seconds: float, error: str, problem: str) -> str:
        """The fault is not this row's (no connection, a refused key): pause the worker and keep the row waiting
        without counting a try against it."""
        self._pause(seconds, problem)
        self.repo.outbox_tried(row.id, now, error, next_try_at=now + timedelta(seconds=seconds), counted=False)
        return "waiting"

    def _ready_body(self, row: OutboxRow, now: datetime) -> tuple[str, dict[str, Any] | None]:
        """For a row that waits for its description. ("hold", None) = keep waiting; ("closed", None) = the posting
        closed meanwhile; ("go", body) = send this body (rebuilt from the job as it is now, where possible)."""
        detail = self.repo.job_detail(row.job_pk)
        if detail is None:
            return "go", row.payload
        job = detail.job
        if job.state != "open":
            return "closed", None
        if needs_description(job) and row.hold_until is not None and now < row.hold_until:
            return "hold", None
        body = build_body(job, detail.members, detail.locations, self.repo.get_company(job.company_id))
        if body is None:
            return "go", row.payload
        return "go", {**body, "destination": row.candidate_id}

    async def _deliver(self, row: OutboxRow) -> str:
        """Send one row. Returns "sent", "failed", "retry" (a counted try), "waiting" (the fault was not the
        row's) or "held" (its description is not read yet)."""
        now = utcnow()
        payload = row.payload
        if row.hold_until is not None:
            what, body = self._ready_body(row, now)
            if what == "hold":
                self.repo.outbox_look_again(row.id, now + timedelta(seconds=HOLD_RECHECK_S))
                return "held"
            if what == "closed":
                self.repo.outbox_tried(row.id, now, "The posting closed before it could be sent.", next_try_at=None)
                return "failed"
            payload = body
            if payload is not None:
                self.repo.outbox_set_payload(row.id, payload, now, hold_until=None)
        else:
            created = parse_ts(row.created_at)
            if created is not None and now - created > RECHECK_OPEN_AFTER:
                job = self.repo.get_job(row.job_pk)
                if job is not None and job.state != "open":
                    self.repo.outbox_tried(row.id, now, "The posting closed before it could be sent.", next_try_at=None)
                    return "failed"
        if not payload:
            self.repo.outbox_tried(row.id, now, "The stored request could not be read. Send the job again from the feed.",
                                   next_try_at=None)
            return "failed"
        try:
            resp = await self._client.post(self.inbox.url, json=payload)
        except httpx.HTTPError as exc:
            # never str(exc): an httpx message can carry the address
            reason = f"Could not reach Zytheq ({type(exc).__name__})."
            seconds = min(PAUSE_UNREACHABLE_S * 2 ** min(self._down_streak, 10), PAUSE_REFUSED_S)
            self._down_streak += 1
            return self._wait(row, now, seconds, reason, reason + " Trying again shortly.")
        self._down_streak = 0
        status = resp.status_code
        if 200 <= status < 300:
            answer = _json_object(resp)
            if answer.get("ok") is False:
                return self._again(row, now, f"Zytheq answered HTTP {status} without taking the job.")
            self._working()
            assigned = _flag(answer.get("assigned"))
            self.repo.outbox_sent(row.id, now, assigned=assigned, duplicate=_flag(answer.get("duplicate")))
            if assigned is False and row.preset_id is not None:
                try:
                    from jobportal.pipeline import autosend

                    autosend.stop(self.repo, row.preset_id, "Turned off: Zytheq does not know this person any more.", now)
                except Exception:       # the job is delivered: nothing after that may make it look unsent
                    log.exception("zytheq: saved filter %d could not be turned off", row.preset_id)
            return "sent"
        if status in (400, 413, 422):
            reason = {400: "the request was not understood", 413: "the request was too large",
                      422: "the posting address is missing or is not https"}[status]
            self.repo.outbox_tried(row.id, now, f"Zytheq refused this job (HTTP {status}: {reason}).", next_try_at=None)
            return "failed"
        if status in (401, 403):
            reason = f"Zytheq refused the key (HTTP {status})."
            return self._wait(row, now, PAUSE_REFUSED_S, reason, f"{reason} {SETUP_HINT}")
        if status in (404, 405):
            reason = f"The Zytheq address answered HTTP {status}."
            return self._wait(row, now, PAUSE_REFUSED_S, reason, f"{reason} {SETUP_HINT}")
        if status == 429 or status >= 500:
            self._pause(PAUSE_UNREACHABLE_S, f"Zytheq answered HTTP {status}. Trying again shortly.")
        return self._again(row, now, f"Zytheq answered HTTP {status}.")

    # -- the candidate list

    async def candidates(self, force: bool = False) -> list[dict[str, str]]:
        """[{"id", "name"}] from the inbox (GET on the same address), kept for a few minutes."""
        now = utcnow()
        if (not force and self._people_at is not None
                and (now - self._people_at).total_seconds() < CANDIDATES_TTL_S):
            return list(self._people)
        try:
            resp = await self._client.get(self.inbox.url)
        except httpx.HTTPError as exc:
            raise ZytheqError(f"Could not reach Zytheq ({type(exc).__name__}). Is the internet connection up?") from None
        status = resp.status_code
        if status in (401, 403):
            self.problem = f"Zytheq refused the key (HTTP {status}). {SETUP_HINT}"
            raise ZytheqError(self.problem)
        if status in (404, 405):
            self.problem = f"The Zytheq address answered HTTP {status}. {SETUP_HINT}"
            raise ZytheqError(self.problem)
        if not 200 <= status < 300:
            raise ZytheqError(f"Zytheq answered HTTP {status}. Try again in a moment.")
        listed = _json_object(resp).get("candidates")
        if not isinstance(listed, list):
            raise ZytheqError("Zytheq's answer was not a candidate list.")
        people: list[dict[str, str]] = []
        seen: set[str] = set()
        for item in listed[:MAX_CANDIDATES_LISTED]:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()[:120]
            cid = str(item.get("id") or name).strip()[:120]
            if cid and cid not in seen:
                seen.add(cid)
                people.append({"id": cid, "name": name or cid})
        self._people, self._people_at = people, now
        self._working()
        return list(people)


def _json_object(resp: httpx.Response) -> dict[str, Any]:
    try:
        data = resp.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _flag(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None
