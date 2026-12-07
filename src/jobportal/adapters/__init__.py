"""Adapter registry. Each adapter module calls register() at import; load_all() imports every module in this package."""
from __future__ import annotations

import importlib
import pkgutil

from .base import Adapter

ADAPTERS: dict[str, type[Adapter]] = {}


def register(cls: type[Adapter]) -> type[Adapter]:
    ADAPTERS[cls.family] = cls
    return cls


def load_all() -> dict[str, type[Adapter]]:
    for m in pkgutil.iter_modules(__path__):
        if m.name not in ("base",):
            importlib.import_module(f"{__name__}.{m.name}")
    return ADAPTERS


def get_adapter(family: str) -> Adapter:
    load_all()
    return ADAPTERS[family]()


def detect_family(url: str) -> tuple[str, str] | None:
    """Run every adapter's fingerprint over a URL. Returns (family, ats_id) or None."""
    load_all()
    for fam, cls in ADAPTERS.items():
        ats_id = cls.detect(url)
        if ats_id:
            return fam, ats_id
    return None
