"""Company logos for the dashboard: pictures the app itself fetched and keeps in data/logos (pipeline.logos).

The browser only ever loads them from here, so the page's Content-Security-Policy (img-src 'self') stays as it is.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from jobportal.pipeline.logos import MEDIA_TYPES, logo_files

router = APIRouter(prefix="/api")

_LIST_TTL_S = 60.0
_cache: dict[str, Any] = {"at": 0.0, "dir": None, "ids": []}


def _logos_dir(request: Request) -> Path | None:
    return getattr(request.app.state.deps, "logos_dir", None)


@router.get("/logos")
def get_logos(request: Request) -> JSONResponse:
    """{"ids": [company ids that have a picture]}. The folder is listed at most once a minute."""
    folder = _logos_dir(request)
    now = time.monotonic()
    if folder is None:
        ids: list[int] = []
    elif _cache["dir"] == folder and now - _cache["at"] < _LIST_TTL_S:
        ids = _cache["ids"]
    else:
        ids = sorted(cid for cid, (ext, _mtime) in logo_files(folder).items() if ext in MEDIA_TYPES)
        _cache.update(at=now, dir=folder, ids=ids)
    return JSONResponse({"ids": ids}, headers={"Cache-Control": "no-store"})


@router.get("/logo/{company_id}")
def get_logo(company_id: int, request: Request) -> FileResponse:
    folder = _logos_dir(request)
    if folder is not None and company_id >= 0:
        for ext, media_type in MEDIA_TYPES.items():
            path = folder / f"{company_id}.{ext}"
            if path.is_file():
                return FileResponse(path, media_type=media_type, headers={"Cache-Control": "max-age=86400"})
    raise HTTPException(status_code=404, detail="no logo")
