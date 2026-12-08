"""Merge the raw list files in data_src/ into one candidate row per company (PLAN.md section 5).

Matching: registrable website domain FIRST, then normalised name. A company that sits in several lists becomes one
row carrying every group tag. Near-matches the rules cannot settle are returned separately for hand review.
Websites that are missing can be filled from Wikidata (network, polite, optional).
"""
from __future__ import annotations

import csv
import difflib
import json
import logging
import re
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .names import normalise_name, registrable_domain, site_url

log = logging.getLogger(__name__)

# Also the merge priority. New lists go at the END: a company keeps the name and key the earlier lists gave it,
# so detection results already stored for it stay valid.
GROUP_ORDER = ("fortune500", "unicorn", "vc-sequoia", "vc-accel", "vc-benchmark", "vc-a16z",
               "sp500", "cloud100", "ai50", "fast500")
OUTPUT_GROUP_ORDER = ("fortune500", "sp500", "unicorn", "cloud100", "ai50", "fast500", "vc-sequoia", "vc-a16z", "vc-accel",
                      "vc-benchmark", "community")

# (file stem, group, is_excluded_file)
SOURCES: tuple[tuple[str, str, bool], ...] = (
    ("fortune500", "fortune500", False),
    ("unicorns", "unicorn", False),
    ("vc_sequoia", "vc-sequoia", False),
    ("vc_accel", "vc-accel", False),
    ("vc_benchmark", "vc-benchmark", False),
    ("vc_a16z", "vc-a16z", False),
    ("sp500", "sp500", False),
    ("forbes_cloud100", "cloud100", False),
    ("forbes_ai50", "ai50", False),
    ("deloitte_fast500", "fast500", False),
    ("unicorns_excluded", "unicorn", True),
    ("vc_sequoia_excluded", "vc-sequoia", True),
    ("vc_accel_excluded", "vc-accel", True),
    ("vc_benchmark_excluded", "vc-benchmark", True),
    ("vc_a16z_excluded", "vc-a16z", True),
)

# placeholder sites that appear in a source (Sequoia shows 'domain.com' for three companies): never a company website
BOGUS_DOMAINS = frozenset({"domain.com", "example.com", "example.org", "localhost"})
FOREIGN_NOTE = "foreign unicorn: US-job check pending"
NO_WEBSITE_NOTE = "no website found"
_US_NAMES = ("united states", "usa", "u.s.", "us")


@dataclass
class Cand:
    """One row of one source file."""
    name: str
    website: str
    group: str
    source_file: str
    source_url: str = ""
    note: str = ""
    extra: dict[str, str] = field(default_factory=dict)
    excluded: bool = False


@dataclass
class Entry:
    """One merged company."""
    key: str = ""
    name: str = ""
    groups: set[str] = field(default_factory=set)
    website: str = ""
    domain: str = ""
    names: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    foreign_unicorn: bool = False
    hq_country: str = ""
    rank: int | None = None            # Fortune rank (smaller = larger employer)
    valuation_b: float | None = None   # unicorn valuation, USD billions
    wikidata: str = ""                 # Wikidata id when a source supplied one
    sources: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)   # exclusion reasons (excluded entries only)

    def ordered_groups(self) -> list[str]:
        return [g for g in OUTPUT_GROUP_ORDER if g in self.groups]


@dataclass
class MergeResult:
    companies: list[dict[str, Any]]
    excluded: list[dict[str, str]]
    review: list[dict[str, str]]
    stats: dict[str, Any]


# ------------------------------------------------------------------------------------------------ reading

def parse_extra(raw: str) -> dict[str, str]:
    """'k=v;k2=v2' -> dict. A piece without '=' belongs to the previous value (descriptions may contain ';')."""
    out: dict[str, str] = {}
    last: str | None = None
    for piece in (raw or "").split(";"):
        if "=" in piece and re.match(r"^\s*[a-z_]+=", piece):
            k, _, v = piece.partition("=")
            last = k.strip()
            out[last] = v.strip()
        elif last and piece.strip():
            out[last] += ";" + piece
    return out


def _clean_site(raw: str) -> str:
    site = site_url(raw)
    return "" if registrable_domain(site) in BOGUS_DOMAINS else site


def read_source(path: Path, group: str, excluded: bool) -> list[Cand]:
    if not path.exists():
        log.warning("missing source file %s", path)
        return []
    out: list[Cand] = []
    with path.open(newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            name = (row.get("name") or "").strip()
            if not name:
                continue
            out.append(Cand(
                name=name,
                website=_clean_site(row.get("website") or ""),
                group=group,
                source_file=path.name,
                source_url=(row.get("source_url") or "").strip(),
                note=(row.get("rank_or_note") or "").strip(),
                extra=parse_extra(row.get("extra") or ""),
                excluded=excluded,
            ))
    return out


def _is_us(country: str) -> bool:
    return any(part.strip().lower().startswith(("united states", "usa", "u.s")) or part.strip().lower() == "us"
               for part in country.split("|"))


# ------------------------------------------------------------------------------------------------ merging

class _Index:
    def __init__(self) -> None:
        self.entries: list[Entry] = []
        self.by_domain: dict[str, Entry] = {}
        self.by_name: dict[str, list[Entry]] = defaultdict(list)

    def add(self, entry: Entry, key: str) -> None:
        self.entries.append(entry)
        self.by_name[key].append(entry)
        if entry.domain:
            self.by_domain.setdefault(entry.domain, entry)


def _fill(entry: Entry, c: Cand) -> None:
    entry.groups.add(c.group)
    if c.name not in entry.names:
        entry.names.append(c.name)
    if not entry.website and c.website:
        entry.website = c.website
    if c.source_file not in entry.sources:
        entry.sources.append(c.source_file)
    ex = c.extra
    if c.group == "fortune500" and entry.rank is None:
        try:
            entry.rank = int(c.note)
        except ValueError:
            pass
    if c.group == "unicorn":
        country = ex.get("hq_country", "").strip()
        if country:
            entry.hq_country = country
        try:
            v = float(ex.get("valuation_usd_b", "").rstrip("+"))
            entry.valuation_b = max(v, entry.valuation_b or 0.0)
        except ValueError:
            pass
    if ex.get("wikidata") and not entry.wikidata:
        entry.wikidata = ex["wikidata"]
    if c.excluded:
        reason = ex.get("exclusion_reason") or ex.get("reason") or ex.get("exit_reason") or c.note
        why = f"{c.group}: {reason}".strip(": ")
        if why not in entry.reasons:
            entry.reasons.append(why)


def _merge_pass(cands: list[Cand], review: list[dict[str, str]], label: str) -> _Index:
    idx = _Index()
    for c in cands:
        key = normalise_name(c.name)
        dom = registrable_domain(c.website)
        target: Entry | None = idx.by_domain.get(dom) if dom else None
        if target is None:
            same = idx.by_name.get(key, [])
            if dom:
                free = [e for e in same if not e.domain]
                clash = [e for e in same if e.domain and e.domain != dom]
                if free:
                    target = free[0]
                elif clash:
                    review.append({
                        "kind": "same name, different website", "name": c.name, "other": clash[0].name,
                        "detail": f"{c.website} vs {clash[0].website}; kept as two companies ({label})",
                        "sources": f"{c.source_file}; {','.join(clash[0].sources)}",
                    })
            elif len(same) == 1:
                target = same[0]
            elif len(same) > 1:
                review.append({   # not merged: guessing which of the namesakes this is would be a coin flip
                    "kind": "ambiguous name, no website", "name": c.name, "other": "; ".join(e.website for e in same),
                    "detail": f"{len(same)} companies share this name; kept as a separate row ({label})",
                    "sources": c.source_file,
                })
        if target is None:
            target = Entry(name=c.name)
            _fill(target, c)
            target.domain = dom
            idx.add(target, key)
            continue
        _fill(target, c)
        if dom and not target.domain:
            target.domain = dom
            idx.by_domain.setdefault(dom, target)
        if dom and target.domain == dom and c.name != target.name and normalise_name(c.name) != normalise_name(target.name):
            note = f"also listed as '{c.name}'"
            if note not in target.notes:
                target.notes.append(note)
    return idx


def _near_matches(idx: _Index, review: list[dict[str, str]]) -> None:
    """Fuzzy name pairs where at least one side has no website (so the domain rule could not decide)."""
    by_key: dict[str, list[Entry]] = defaultdict(list)
    for e in idx.entries:
        by_key[normalise_name(e.name)].append(e)
    for k, es in by_key.items():
        for suffix in ("ai", "io", "com"):
            for ea in es:
                for eb in by_key.get(f"{k} {suffix}", []):
                    review.append({
                        "kind": f"name differs by trailing '{suffix}'", "name": ea.name, "other": eb.name,
                        "detail": f"kept apart (could be one company, e.g. Mistral / Mistral AI, or two, e.g. Luma / Luma AI); "
                                  f"websites '{ea.website}' / '{eb.website}'",
                        "sources": f"{','.join(ea.sources)}; {','.join(eb.sources)}",
                    })
    by_first: dict[str, list[tuple[str, Entry]]] = defaultdict(list)
    for e in idx.entries:
        by_first[normalise_name(e.name)[:1]].append((normalise_name(e.name), e))
    for bucket in by_first.values():
        bucket.sort(key=lambda t: t[0])
        for i, (ka, ea) in enumerate(bucket):
            for kb, eb in bucket[i + 1:]:
                if ka == kb or abs(len(ka) - len(kb)) > 3 or min(len(ka), len(kb)) < 6:
                    continue
                if ea.domain and eb.domain:
                    continue
                sm = difflib.SequenceMatcher(None, ka, kb)
                if sm.real_quick_ratio() < 0.93 or sm.quick_ratio() < 0.93 or sm.ratio() < 0.93:
                    continue
                review.append({
                    "kind": "near name match", "name": ea.name, "other": eb.name,
                    "detail": f"{ka!r} ~ {kb!r} (ratio {sm.ratio():.2f}); websites '{ea.website}' / '{eb.website}'",
                    "sources": f"{','.join(ea.sources)}; {','.join(eb.sources)}",
                })


def merge_sources(data_dir: Path, existing_rows: list[dict[str, str]] | None = None) -> MergeResult:
    """Read every file in data_dir and merge. existing_rows: rows of an earlier config/companies.csv; the ones with a
    filled ats_type and ats_id are pinned (they win over detection)."""
    review: list[dict[str, str]] = []
    main: list[Cand] = []
    excl: list[Cand] = []
    per_file: dict[str, int] = {}
    for stem, group, is_excl in SOURCES:
        rows = read_source(data_dir / f"{stem}.csv", group, is_excl)
        per_file[f"{stem}.csv"] = len(rows)
        (excl if is_excl else main).extend(rows)
    main.sort(key=lambda c: GROUP_ORDER.index(c.group))   # stable: keeps file order inside a group

    idx = _merge_pass(main, review, "main")
    _near_matches(idx, review)
    eidx = _merge_pass(excl, review, "excluded")

    # excluded companies that are still active elsewhere stay in the main list (with a note)
    excluded_out: list[dict[str, str]] = []
    kept_active = 0
    for e in eidx.entries:
        match = idx.by_domain.get(e.domain) if e.domain else None
        if match is not None and not _same_brand(match.name, e.name):
            match = None   # shared parent domain only (e.g. an acquired company pointing at microsoft.com): not the same company
        if match is None:
            cands = idx.by_name.get(normalise_name(e.name), [])
            match = next((m for m in cands if not (m.domain and e.domain and m.domain != e.domain)), None)
        if match is not None:
            note = "also in an excluded list (" + "; ".join(e.reasons) + ")"
            match.notes.append(note[:200])
            kept_active += 1
            continue
        excluded_out.append({
            "name": e.name,
            "groups": "|".join(e.ordered_groups()),
            "website": e.website,
            "reason": "; ".join(e.reasons),
            "source_file": ", ".join(e.sources),
        })

    companies: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    for e in idx.entries:
        if "unicorn" in e.groups and e.hq_country and not _is_us(e.hq_country):
            e.foreign_unicorn = True
        elif "unicorn" in e.groups and not e.hq_country and not (e.groups - {"unicorn"}):
            e.notes.append("unicorn HQ country not given in source")
        key = e.domain or f"n:{normalise_name(e.name)}"
        while key in seen_keys:
            key += "+"
        seen_keys.add(key)
        e.key = key
        notes = list(e.notes)
        if e.foreign_unicorn:
            notes.insert(0, FOREIGN_NOTE)
        if not e.website:
            notes.append(NO_WEBSITE_NOTE)
        companies.append({
            "key": key, "name": e.name, "groups": "|".join(e.ordered_groups()), "website": e.website,
            "careers_url": "", "ats_type": "", "ats_id": "", "enabled": "no" if e.foreign_unicorn else "yes",
            "notes": "; ".join(notes), "foreign_unicorn": e.foreign_unicorn, "rank": e.rank,
            "valuation_b": e.valuation_b, "wikidata": e.wikidata, "hq_country": e.hq_country, "pinned": [],
        })

    pinned = _apply_pinned(companies, existing_rows or [])
    group_counts = {g: sum(1 for c in companies if g in c["groups"].split("|")) for g in OUTPUT_GROUP_ORDER}
    stats = {
        "rows_read": per_file, "main_candidates_read": len(main), "excluded_candidates_read": len(excl),
        "companies": len(companies), "per_group": group_counts, "excluded_written": len(excluded_out),
        "excluded_kept_active_elsewhere": kept_active, "review_rows": len(review),
        "foreign_unicorns": sum(1 for c in companies if c["foreign_unicorn"]),
        "without_website": sum(1 for c in companies if not c["website"]), "pinned_rows": pinned,
    }
    return MergeResult(companies, excluded_out, review, stats)


def _same_brand(a: str, b: str) -> bool:
    ka, kb = normalise_name(a), normalise_name(b)
    return ka == kb or ka.startswith(kb + " ") or kb.startswith(ka + " ")


def _apply_pinned(companies: list[dict[str, Any]], existing: list[dict[str, str]]) -> int:
    """Rows already carrying ats_type + ats_id (set by hand or by an earlier run) win over detection."""
    by_dom = {registrable_domain(c["website"]): c for c in companies if c["website"]}
    by_key = {normalise_name(c["name"]): c for c in companies}
    n = 0
    for row in existing:
        if not (row.get("ats_type") or "").strip() or not (row.get("ats_id") or "").strip():
            continue
        dom = registrable_domain(row.get("website") or "")
        target = by_dom.get(dom) if dom else None
        if target is None:
            base = re.sub(r"\s+-\s+.*$", "", row.get("name") or "")
            target = by_key.get(normalise_name(base)) or by_key.get(normalise_name(row.get("name") or ""))
        if target is None:
            continue
        target["pinned"].append({k: (row.get(k) or "") for k in ("name", "careers_url", "ats_type", "ats_id", "enabled", "notes")})
        n += 1
    return n


# ------------------------------------------------------------------------------------------------ CSV output

REVIEW_COLUMNS = ["kind", "name", "other", "detail", "sources"]
EXCLUDED_COLUMNS = ["name", "groups", "website", "reason", "source_file"]


def write_dict_csv(path: Path, columns: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def save_candidates(path: Path, companies: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(companies, ensure_ascii=False, indent=0), encoding="utf-8")
    tmp.replace(path)


def load_candidates(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))


# ------------------------------------------------------------------------------------------------ Wikidata

_WD_API = "https://www.wikidata.org/w/api.php"
_COMPANY_WORDS = re.compile(
    r"compan|startup|corporation|software|platform|firm|service|developer|manufactur|brand|bank|technology|business|"
    r"provider|retail|marketplace|network|producer|maker|operator|insurer|insurance|app\b|website|e-commerce|fintech|"
    r"enterprise|vendor|studio|laborator|biotech|pharma", re.IGNORECASE)


async def resolve_websites(fetcher: Any, companies: list[dict[str, Any]], cache_path: Path, limit: int | None = None) -> dict[str, Any]:
    """Fill empty websites from Wikidata's 'official website' (P856). Polite: one lane per host through PoliteFetcher,
    results cached in cache_path so a rerun asks nothing twice. If robots.txt disallows the API (it does for generic
    crawlers at the time of writing) the lookup stops at the first refusal and every remaining company stays without a
    website (status needs_review in the detection step). Names are never turned into guessed domains."""
    from ..errors import BlockedError, FetchError, RateLimitedError, RobotsDisallowedError
    from .names import normalise_name as nn

    cache: dict[str, Any] = {}
    if cache_path.exists():
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cache = {}
    stats = {"asked": 0, "resolved": 0, "cached": 0, "stopped": ""}
    todo = [c for c in companies if not c["website"]]
    if limit is not None:
        todo = todo[:limit]

    def save() -> None:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")

    try:
        for c in todo:
            qid = c.get("wikidata") or ""
            ck = qid or nn(c["name"])
            if ck in cache:
                site = cache[ck]
                stats["cached"] += 1
            else:
                try:
                    stats["asked"] += 1
                    site = await _lookup_wikidata(fetcher, c["name"], qid)
                except (RobotsDisallowedError, BlockedError, RateLimitedError) as exc:
                    # refusal or persistent 429: stop for this run, do not retry other names against the same host
                    stats["stopped"] = f"Wikidata not queried further: {exc.reason}"
                    break
                except FetchError as exc:
                    log.warning("wikidata lookup failed for %s: %s", c["name"], exc.reason)
                    continue
                cache[ck] = site
                if stats["asked"] % 50 == 0:
                    save()
            if site:
                c["website"] = site
                c["notes"] = "; ".join(p for p in c["notes"].split("; ") if p and p != NO_WEBSITE_NOTE)
                c["notes"] = (c["notes"] + "; " if c["notes"] else "") + "website from Wikidata"
                stats["resolved"] += 1
    finally:
        save()
    return stats


async def _lookup_wikidata(fetcher: Any, name: str, qid: str) -> str:
    from .names import normalise_name as nn
    if not qid:
        r = await fetcher.get(_WD_API, params={"action": "wbsearchentities", "search": name, "language": "en",
                                                "type": "item", "limit": 5, "format": "json"}, expect_json=True)
        if r.status != 200:
            return ""
        hits = [h for h in r.json().get("search", []) if nn(h.get("label", "")) == nn(name)
                and _COMPANY_WORDS.search(h.get("description") or "")]
        if not hits:
            return ""
        qid = hits[0]["id"]
    r = await fetcher.get(_WD_API, params={"action": "wbgetclaims", "entity": qid, "property": "P856", "format": "json"},
                          expect_json=True)
    if r.status != 200:
        return ""
    for claim in r.json().get("claims", {}).get("P856", []):
        value = ((claim.get("mainsnak") or {}).get("datavalue") or {}).get("value")
        if isinstance(value, str) and claim.get("rank") != "deprecated":
            return site_url(value)
    return ""
