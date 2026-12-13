"""Company logos for the dashboard (app.yaml: company_logos).

The owner asked for real logos and chose a free logo service for them. For every switched-on company that has
a website in companies.csv, this worker asks once for the icon of that website's domain and keeps the picture
in data/logos/<company id>.<ext>. The dashboard loads the pictures from this app only (web.routes_logos), so
the browser never contacts an outside site. A company without a usable picture gets a marker file
(<company id>.none) and keeps its letter tile; it is asked again after RETRY_DAYS.

Services (they are told the company's domain, nothing else):
  0. Logo.dev                   https://img.logo.dev/<domain>?token=<key>   only when LOGO_DEV_KEY is in .env;
                                real logos rather than browser-tab icons. The key is never logged.
  1. Google's favicon service   https://www.google.com/s2/favicons?domain=<domain>&sz=128        (no key)
  2. DuckDuckGo's icon service  https://icons.duckduckgo.com/ip3/<domain>.ico                    (no key)
Each is asked only when the one before it has nothing usable. The first time a Logo.dev key is present the
pictures fetched without it are thrown away once (the file data/logos/logodev.flag remembers that), so every
company gets the better picture.

This is not job-site fetching: like the AI and Zytheq clients it has an HTTP client of its own, at one request a
second. Runs as its own asyncio task, so it never delays a fetch cycle.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import time
from pathlib import Path

import httpx

from jobportal.registry.names import host_of
from jobportal.store import CompanyRow, Repository

log = logging.getLogger(__name__)

ENV_NAME = "LOGO_DEV_KEY"
LOGODEV_URL = "https://img.logo.dev/{domain}"
LOGODEV_FLAG = "logodev.flag"
GOOGLE_URL = "https://www.google.com/s2/favicons"
DUCK_URL = "https://icons.duckduckgo.com/ip3/{domain}.ico"
GAP_S = 1.0                  # between two requests
BATCH = 100                  # companies per pass
IDLE_S = 3600.0              # nothing to do: look again in an hour (new companies, markers that aged out)
DOWN_PAUSE_S = 900.0         # a service cannot be reached or refuses: stop for a while
RETRY_DAYS = 30              # a company without a picture is asked again after this
MIN_BYTES = 100
MAX_BYTES = 300_000
MIN_WIDTH = 32               # smaller pictures look worse than the letter tile
NONE_EXT = "none"
MEDIA_TYPES = {"png": "image/png", "jpg": "image/jpeg", "ico": "image/x-icon", "webp": "image/webp", "gif": "image/gif"}
_EXT_OF = {"image/png": "png", "image/jpeg": "jpg", "image/x-icon": "ico", "image/vnd.microsoft.icon": "ico",
           "image/webp": "webp", "image/gif": "gif"}
_PNG_MAGIC = bytes([0x89, 0x50, 0x4E, 0x47])
_ICO_MAGIC = bytes([0, 0, 1, 0])


class _ServiceDown(Exception):
    """The logo service could not be reached or refused: nothing is recorded for the company."""

    def __init__(self, reason: str, status: int | None = None) -> None:
        super().__init__(reason)
        self.status = status


def logo_files(logos_dir: Path) -> dict[int, tuple[str, float]]:
    """company id -> (extension, modification time) of what is stored, marker files included."""
    out: dict[int, tuple[str, float]] = {}
    try:
        entries = list(os.scandir(logos_dir))
    except OSError:
        return out
    for entry in entries:
        stem, _, ext = entry.name.rpartition(".")
        if not stem.isdigit() or (ext not in MEDIA_TYPES and ext != NONE_EXT):
            continue
        try:
            mtime = entry.stat().st_mtime
        except OSError:
            continue
        known = out.get(int(stem))
        if known is None or known[0] == NONE_EXT:        # a picture wins over a leftover marker
            out[int(stem)] = (ext, mtime)
    return out


def picture_width(data: bytes, ext: str) -> int | None:
    """Width in pixels for PNG and ICO (the two formats the services answer with); None when unknown."""
    if ext == "png" and len(data) >= 24 and data[:4] == _PNG_MAGIC:
        return int.from_bytes(data[16:20], "big")
    if ext == "ico" and len(data) >= 22 and data[:4] == _ICO_MAGIC:
        widths = [data[6 + 16 * i] or 256 for i in range(min(int.from_bytes(data[4:6], "little"), 20))
                  if 6 + 16 * i < len(data)]
        return max(widths) if widths else None
    return None


class LogoWorker:
    def __init__(self, repo: Repository, logos_dir: Path, *, user_agent: str, logo_dev_key: str = "",
                 client: httpx.AsyncClient | None = None) -> None:
        self.repo, self.dir = repo, Path(logos_dir)
        self._key = (logo_dev_key or "").strip()      # a secret: only ever sent to img.logo.dev, never logged
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(connect=10.0, read=20.0, write=10.0, pool=10.0),
            headers={"User-Agent": user_agent, "Accept": "image/*"}, follow_redirects=True, max_redirects=3)
        self._stop = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    def start(self) -> asyncio.Task[None]:
        self._task = asyncio.create_task(self.run(), name="logo-worker")
        return self._task

    async def stop(self) -> None:
        self._stop.set()
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        if self._owns_client:
            await self._client.aclose()

    async def run(self) -> None:
        await asyncio.sleep(20.0)          # let the first check get going before anything else starts
        while not self._stop.is_set():
            try:
                pause = await self.once()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("logo worker iteration failed")
                pause = DOWN_PAUSE_S
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=max(pause, 1.0))
            except asyncio.TimeoutError:
                pass

    def _start_over_for_logodev(self) -> None:
        """Once, when a Logo.dev key first appears: forget the pictures and markers fetched without it."""
        flag = self.dir / LOGODEV_FLAG
        if not self._key or flag.exists():
            return
        self.dir.mkdir(parents=True, exist_ok=True)
        for company_id, (ext, _mtime) in logo_files(self.dir).items():
            with contextlib.suppress(OSError):
                (self.dir / f"{company_id}.{ext}").unlink()
        flag.write_text("pictures from here on were asked from Logo.dev first\n", encoding="utf-8")
        log.info("logos: a Logo.dev key is set; fetching every company's logo again")

    def _todo(self) -> list[CompanyRow]:
        self._start_over_for_logodev()
        have = logo_files(self.dir)
        retry_before = time.time() - RETRY_DAYS * 86400
        out = []
        for company in self.repo.list_companies(only_active=True):
            if not company.website:
                continue
            known = have.get(company.id)
            if known is None or (known[0] == NONE_EXT and known[1] < retry_before):
                out.append(company)
        return out

    async def once(self) -> float:
        """Fetch pictures for one batch of companies. Returns the seconds to wait before the next pass."""
        todo = await asyncio.to_thread(self._todo)
        if not todo:
            return IDLE_S
        self.dir.mkdir(parents=True, exist_ok=True)
        got = 0
        for company in todo[:BATCH]:
            if self._stop.is_set():
                break
            try:
                got += int(await self._one(company))
            except _ServiceDown as exc:
                log.warning("logos: the logo service is not answering (%s); trying again later", exc)
                return DOWN_PAUSE_S
            await asyncio.sleep(GAP_S)
        log.info("logos: %d of %d companies got a picture, %d still to ask", got, min(len(todo), BATCH),
                 max(len(todo) - BATCH, 0))
        return 1.0 if len(todo) > BATCH else IDLE_S

    async def _fetch(self, url: str, params: dict[str, str] | None = None) -> tuple[bytes, str] | None:
        """(picture bytes, extension), or None when the service has no picture for the domain."""
        try:
            resp = await self._client.get(url, params=params)
        except httpx.HTTPError as exc:
            raise _ServiceDown(type(exc).__name__) from None     # never str(exc): it can carry the address and key
        if resp.status_code in (400, 404):
            return None
        if resp.status_code != 200:
            raise _ServiceDown(f"HTTP {resp.status_code}", resp.status_code)
        ext = _EXT_OF.get(resp.headers.get("content-type", "").split(";")[0].strip().lower())
        data = resp.content
        if ext is None or not MIN_BYTES <= len(data) <= MAX_BYTES:
            return None
        width = picture_width(data, ext)
        if width is not None and width < MIN_WIDTH:
            return None
        return data, ext

    async def _from_logodev(self, domain: str) -> tuple[bytes, str] | None:
        if not self._key:
            return None
        try:
            return await self._fetch(LOGODEV_URL.format(domain=domain),
                                     {"token": self._key, "size": "128", "format": "png", "fallback": "404"})
        except _ServiceDown as exc:
            if exc.status in (401, 403):
                # A wrong key must not stop logos altogether: carry on with the free services until a restart.
                log.warning("logos: Logo.dev refused the key (HTTP %s). Check the %s line in the .env file, then "
                            "stop and start the app. Using the free icon services meanwhile.", exc.status, ENV_NAME)
                self._key = ""
                return None
            raise

    async def _one(self, company: CompanyRow) -> bool:
        domain = host_of(company.website)
        found: tuple[bytes, str] | None = None
        if domain and "." in domain:
            found = await self._from_logodev(domain)
            if found is None and self._key:
                await asyncio.sleep(GAP_S)
            if found is None:
                found = await self._fetch(GOOGLE_URL, {"domain": domain, "sz": "128"})
            if found is None:
                await asyncio.sleep(GAP_S)
                found = await self._fetch(DUCK_URL.format(domain=domain))
        await asyncio.to_thread(self._store, company.id, found)
        return found is not None

    def _store(self, company_id: int, found: tuple[bytes, str] | None) -> None:
        data, ext = found if found is not None else (b"", NONE_EXT)
        target = self.dir / f"{company_id}.{ext}"
        tmp = self.dir / f"{company_id}.{ext}.tmp"
        tmp.write_bytes(data)
        os.replace(tmp, target)
        for other in (*MEDIA_TYPES, NONE_EXT):
            if other != ext:
                with contextlib.suppress(OSError):
                    (self.dir / f"{company_id}.{other}").unlink()
