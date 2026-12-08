"""Static pages. Each page is a plain HTML file; common.js (shared) and one script per page (feed.js, job.js,
settings.js, health.js) pick behaviour from <body data-page>."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

STATIC_DIR = Path(__file__).parent / "static"

router = APIRouter()


def _page(name: str) -> FileResponse:
    return FileResponse(STATIC_DIR / name, media_type="text/html; charset=utf-8",
                        headers={"Cache-Control": "no-cache"})


@router.get("/", include_in_schema=False)
@router.get("/index.html", include_in_schema=False)
def index() -> FileResponse:
    return _page("index.html")


@router.get("/job", include_in_schema=False)
@router.get("/job.html", include_in_schema=False)
def job_page() -> FileResponse:
    return _page("job.html")


@router.get("/settings", include_in_schema=False)
@router.get("/settings.html", include_in_schema=False)
def settings_page() -> FileResponse:
    return _page("settings.html")


@router.get("/health", include_in_schema=False)
@router.get("/health.html", include_in_schema=False)
def health_page() -> FileResponse:
    return _page("health.html")
