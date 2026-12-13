"""Logging for the single-process app: one rotating file (5 files x 5 MB = 25 MB at most) plus the console.

Every record passes through RedactFilter before it is written, so API keys never reach the log file or the
console, whatever the message, its arguments or an exception traceback contains. The same goes for the Zytheq
inbox address (ZYTHEQ_INBOX_URL), which carries its key in the address itself.
"""
from __future__ import annotations

import logging
import re
import sys
from collections.abc import Iterable, Mapping
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import unquote

import yaml

LOG_FILE_NAME = "jobportal.log"
MAX_BYTES = 5 * 1024 * 1024
BACKUP_COUNT = 4                 # jobportal.log + 4 backups = 5 files, 25 MB in total
REDACTED = "[redacted]"
MIN_SECRET_LEN = 6               # shorter values are not treated as secrets (they would mangle ordinary text)
DEFAULT_KEY_ENVS = ("GROQ_API_KEY", "ZYTHEQ_INBOX_URL", "LOGO_DEV_KEY")
_SECRET_PARAMS = ("key", "apikey", "api_key", "token", "secret")   # query parameters of an address that are secrets

_GROQ_KEY = re.compile(r"gsk_[A-Za-z0-9_\-]{6,}")
_BEARER = re.compile(r"(\bbearer\s+)[A-Za-z0-9._~+/=\-]{8,}", re.IGNORECASE)


def key_env_names(ai_chain_path: Path) -> list[str]:
    """Names of the environment variables that config/ai_chain.yaml says hold API keys (never their values).
    A missing or broken file is not an error here: the default name is used."""
    names: list[str] = list(DEFAULT_KEY_ENVS)
    try:
        data = yaml.safe_load(Path(ai_chain_path).read_text(encoding="utf-8-sig")) or {}
        for entry in data.get("chain") or []:
            if isinstance(entry, dict) and entry.get("key_env"):
                name = str(entry["key_env"])
                if name not in names:
                    names.append(name)
    except Exception:  # noqa: BLE001 - logging must come up even when the YAML is broken
        pass
    return names


def _address_secrets(value: str) -> set[str]:
    """For a secret that is a web address with a key in its query: the key on its own (as written and decoded),
    so it is also redacted where it turns up without the rest of the address."""
    out: set[str] = set()
    if "://" not in value or "?" not in value:
        return out
    query = value.split("?", 1)[1].split("#", 1)[0]
    for pair in query.split("&"):
        name, _, raw = pair.partition("=")
        if name.strip().lower() in _SECRET_PARAMS:
            for form in (raw, unquote(raw)):
                if len(form) >= MIN_SECRET_LEN:
                    out.add(form)
    return out


def collect_secrets(names: Iterable[str], env: Mapping[str, str]) -> list[str]:
    """The values of the named variables, longest first so a long secret is replaced before any prefix of it."""
    values: set[str] = set()
    for name in names:
        value = env.get(name)
        if not value:
            continue
        for form in (value, value.strip().strip("'\"").strip()):
            if len(form) >= MIN_SECRET_LEN:
                values.add(form)
            values |= _address_secrets(form)
    return sorted(values, key=len, reverse=True)


class RedactFilter(logging.Filter):
    """Replaces secret values and anything that looks like a Groq key (gsk_...) or bearer token."""

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        super().__init__()
        self._secrets = sorted({s for s in secrets if s and len(s) >= MIN_SECRET_LEN}, key=len, reverse=True)

    def redact(self, text: str) -> str:
        for secret in self._secrets:
            if secret in text:
                text = text.replace(secret, REDACTED)
        text = _BEARER.sub(lambda m: m.group(1) + REDACTED, text)
        return _GROQ_KEY.sub(REDACTED, text)

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = self.redact(record.getMessage())
            record.args = None
            if record.exc_info and not record.exc_text:
                record.exc_text = logging.Formatter().formatException(record.exc_info)
            if record.exc_text:
                record.exc_text = self.redact(record.exc_text)
            if record.stack_info:
                record.stack_info = self.redact(record.stack_info)
        except Exception:  # noqa: BLE001 - never lose a log line (or crash) because of the filter
            record.msg = "(log line suppressed: it could not be redacted safely)"
            record.args = None
            record.exc_info = record.exc_text = record.stack_info = None
        return True


def setup_logging(logs_dir: Path, secrets: Iterable[str] = (), *, console: bool = True,
                  level: int = logging.INFO) -> Path:
    """Configure the root logger. Safe to call again (old handlers are replaced). Returns the log file path."""
    logs_dir = Path(logs_dir)
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = logs_dir / LOG_FILE_NAME
    redactor = RedactFilter(secrets)
    formatter = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S")

    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
        try:
            handler.close()
        except Exception:  # noqa: BLE001
            pass
    root.setLevel(level)

    file_handler = RotatingFileHandler(log_path, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT,
                                       encoding="utf-8", delay=True)
    file_handler.setFormatter(formatter)
    file_handler.addFilter(redactor)
    root.addHandler(file_handler)

    # pythonw.exe (no console window) has no stderr at all.
    if console and sys.stderr is not None:
        console_handler = logging.StreamHandler(sys.stderr)
        console_handler.setFormatter(formatter)
        console_handler.addFilter(redactor)
        root.addHandler(console_handler)

    # Library chatter that would fill the file: httpx logs every request URL at INFO.
    for noisy in ("httpx", "httpcore", "hpack", "asyncio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.captureWarnings(True)
    return log_path
