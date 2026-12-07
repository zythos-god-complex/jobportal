"""Pure functions that decide whether a response is a refusal or bot challenge. No I/O."""
from __future__ import annotations

from collections.abc import Mapping

# Statuses on which bot-protection vendors serve challenge pages (503 is used by Cloudflare "Just a moment").
_CHALLENGE_STATUSES = frozenset({403, 429, 503})
_MARKERS = (
    "security check",
    "enable javascript and cookies",
    "just a moment",
    "px-captcha",
    "hcaptcha",
    "recaptcha",
    "captcha",
    "access denied",
    "attention required",
)
_BODY_SCAN_BYTES = 64 * 1024


def find_challenge_marker(body: bytes) -> str | None:
    """First known challenge phrase present in the start of the body, lower-cased, or None."""
    text = body[:_BODY_SCAN_BYTES].decode("utf-8", errors="replace").lower()
    return next((m for m in _MARKERS if m in text), None)


def looks_like_html(headers: Mapping[str, str], body: bytes) -> bool:
    first = body.lstrip(b"\xef\xbb\xbf \t\r\n")[:1]
    if first in (b"{", b"["):
        return False  # a JSON body served with a wrong Content-Type is still JSON
    if "text/html" in headers.get("content-type", "").lower():
        return True
    return first == b"<"


def detect_block(status: int, headers: Mapping[str, str], body: bytes, *, expect_json: bool = False) -> str | None:
    """Return a human-readable reason if the response means we were blocked, else None.

    `headers` must have lower-cased keys (as HttpResponse.headers does).
    """
    if "challenge" in headers.get("cf-mitigated", "").lower():
        return f"bot challenge (cf-mitigated: challenge, HTTP {status})"
    if status in (401, 403):
        return f"HTTP {status}: access refused"
    if status in _CHALLENGE_STATUSES:
        marker = find_challenge_marker(body)
        if marker:
            return f"bot challenge page (HTTP {status}, body contains '{marker}')"
    if expect_json and 200 <= status < 300 and looks_like_html(headers, body):
        return "HTML returned where JSON was expected (likely a bot challenge or login page)"
    return None
