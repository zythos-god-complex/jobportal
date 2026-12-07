"""Exceptions shared across the app. Adapters and the fetcher raise these; the pipeline maps them to company status."""


class FetchError(Exception):
    """Base class for anything that went wrong talking to a source."""

    def __init__(self, reason: str, *, url: str | None = None, status: int | None = None):
        super().__init__(reason)
        self.reason = reason
        self.url = url
        self.status = status


class BlockedError(FetchError):
    """The site refused us: 401/403, bot challenge, CAPTCHA, or HTML where JSON was expected.
    Company is marked BLOCKED. Never retried inside a cycle, never worked around."""


class RobotsDisallowedError(BlockedError):
    """robots.txt disallows the URL for our user agent."""


class RateLimitedError(FetchError):
    """429 persisted after in-fetcher backoff. retry_after is seconds if the server said."""

    def __init__(self, reason: str, *, retry_after: float | None = None, **kw):
        super().__init__(reason, **kw)
        self.retry_after = retry_after


class ServerError(FetchError):
    """5xx persisted after in-fetcher backoff."""


class NetworkError(FetchError):
    """DNS/connect/timeout failures."""


class ParseError(Exception):
    """Response arrived but is not in the shape the adapter expects (format changed). Company -> NEEDS_REVIEW."""

    def __init__(self, reason: str, *, url: str | None = None):
        super().__init__(reason)
        self.reason = reason
        self.url = url
