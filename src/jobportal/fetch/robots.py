"""RFC 9309 robots.txt parsing. Written by hand (not urllib.robotparser) for longest-match and wildcard semantics."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

ROBOTS_TTL_SECONDS = 24 * 3600
ROBOTS_RETRY_SECONDS = 60.0
MAX_ROBOTS_BYTES = 512 * 1024


def product_token(user_agent: str) -> str:
    """'JobPortalLocal/1.0 (...)' -> 'jobportallocal'."""
    return re.split(r"[/\s]", user_agent.strip(), maxsplit=1)[0].lower()


@dataclass(frozen=True)
class _Rule:
    allow: bool
    length: int
    regex: re.Pattern[str]


def _compile(pattern: str) -> re.Pattern[str]:
    anchored = pattern.endswith("$")
    body = pattern[:-1] if anchored else pattern
    regex = ".*".join(re.escape(part) for part in body.split("*"))
    return re.compile(regex + ("$" if anchored else ""), re.DOTALL)


@dataclass
class _Group:
    agents: list[str] = field(default_factory=list)
    rules: list[_Rule] = field(default_factory=list)
    crawl_delay: float | None = None
    signals: dict[str, bool] = field(default_factory=dict)


@dataclass(frozen=True)
class RobotsRules:
    rules: tuple[_Rule, ...] = ()
    crawl_delay: float | None = None
    signals: dict[str, bool] = field(default_factory=dict)

    def allowed(self, path_and_query: str) -> bool:
        """Longest matching pattern wins; Allow wins a tie; no match means allowed."""
        target = path_and_query if path_and_query.startswith("/") else "/" + path_and_query
        best: _Rule | None = None
        for rule in self.rules:
            if not rule.regex.match(target):
                continue
            if best is None or rule.length > best.length or (rule.length == best.length and rule.allow):
                best = rule
        return best is None or best.allow

    @property
    def ai_input_allowed(self) -> bool:
        return self.signals.get("ai-input", True)


def _parse_signals(value: str) -> dict[str, bool]:
    out: dict[str, bool] = {}
    for item in value.split(","):
        key, _, val = item.partition("=")
        if val.strip().lower() in ("yes", "no"):
            out[key.strip().lower()] = val.strip().lower() == "yes"
    return out


def _split_groups(text: str) -> list[_Group]:
    groups: list[_Group] = []
    current: _Group | None = None
    collecting_agents = False
    for raw in text.lstrip("﻿").splitlines():
        line = raw.split("#", 1)[0].strip()
        name, sep, value = line.partition(":")
        if not sep:
            continue
        name, value = name.strip().lower(), value.strip()
        if name == "user-agent":
            if not collecting_agents or current is None:
                current = _Group()
                groups.append(current)
            current.agents.append(value.lower())
            collecting_agents = True
            continue
        collecting_agents = False
        if current is None:
            continue
        if name in ("allow", "disallow") and value:
            current.rules.append(_Rule(name == "allow", len(value), _compile(value)))
        elif name == "crawl-delay" and current.crawl_delay is None:
            try:
                current.crawl_delay = max(0.0, float(value))
            except ValueError:
                pass
        elif name == "content-signal":
            current.signals.update(_parse_signals(value))
    return groups


def parse_robots(text: str, user_agent: str) -> RobotsRules:
    """Rules for our product token if any group names it, otherwise the '*' groups (same-name groups are merged)."""
    groups = _split_groups(text)
    token = product_token(user_agent)
    chosen = [g for g in groups if token in g.agents] or [g for g in groups if "*" in g.agents]
    rules = tuple(r for g in chosen for r in g.rules)
    delay = next((g.crawl_delay for g in chosen if g.crawl_delay is not None), None)
    signals: dict[str, bool] = {}
    for g in chosen:
        signals.update(g.signals)
    return RobotsRules(rules, delay, signals)
