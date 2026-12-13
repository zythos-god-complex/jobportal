"""FastAPI app factory for the dashboard. The caller binds it to 127.0.0.1."""
from __future__ import annotations

import mimetypes
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from jobportal.web import routes_feed, routes_health, routes_logos, routes_pages, routes_settings, routes_zytheq
from jobportal.web.deps import Deps
from jobportal.web.routes_pages import STATIC_DIR

# Windows reads these from the registry, where .js is sometimes text/plain (browsers then refuse the script) and
# .svg can be missing (the icon sprite is loaded with <use>, which needs image/svg+xml).
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("font/woff2", ".woff2")       # the bundled Geist / Instrument Serif fonts

LOCAL_HOSTS = ["127.0.0.1", "localhost", "[::1]", "testserver"]
_CSP = "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"


def create_app(deps: Deps) -> FastAPI:
    app = FastAPI(title="Job portal", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.deps = deps

    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=LOCAL_HOSTS)

    @app.middleware("http")
    async def guard(request: Request, call_next):  # type: ignore[no-untyped-def]
        # A web page on another origin must not be able to change settings or start runs.
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if origin and (urlparse(origin).hostname or "") not in ("127.0.0.1", "localhost", "::1", "testserver"):
                return JSONResponse({"detail": "cross-origin request refused"}, status_code=403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = _CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/static/"):
            # Always revalidate (a cheap 304 via ETag): after update.bat the page and its scripts must match.
            response.headers.setdefault("Cache-Control", "no-cache")
        return response

    app.include_router(routes_feed.router)
    app.include_router(routes_settings.router)
    app.include_router(routes_health.router)
    app.include_router(routes_zytheq.router)
    app.include_router(routes_logos.router)
    app.include_router(routes_pages.router)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app
