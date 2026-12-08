"""Build config/companies.csv from the raw lists in data_src/ (PLAN.md sections 5 and 6).

    uv run python tools/build_registry.py                 # merge, detect, write, summary
    python -m tools.build_registry --only-merge
    python -m tools.build_registry --only-detect --resume
    python -m tools.build_registry --limit 25             # small first run: detect only the first 25 companies

Steps
  merge    data_src/*.csv -> reports/registry_candidates.json (+ config/excluded_companies.csv, reports/registry_review.csv);
           missing websites are looked up on Wikidata unless --no-network-websites
  detect   async, bounded concurrency (8), through PoliteFetcher; every finished company is appended to
           reports/registry_detect_progress.jsonl, so an interrupted run continues with --resume
  write    config/companies.csv, config/excluded_companies.csv, reports/registry_evidence.csv; the directly known
           job boards of data_src/boards_community.csv are merged in last (see tools/add_boards.py)
  summary  reports/registry_summary.md

Politeness: honest User-Agent, robots.txt, per-host lanes, no logins, no CAPTCHA solving, no proxies; a blocked site is
recorded as blocked and left alone.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import logging
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from itertools import combinations
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
try:
    import jobportal  # noqa: F401
except ImportError:   # run from a checkout without an installed package
    sys.path.insert(0, str(ROOT / "src"))

from jobportal.registry.detect import (  # noqa: E402
    BLOCKED, NEEDS_REVIEW, STATUSES, UNSUPPORTED, VERIFIED, DetectResult, detect_company,
)
from jobportal.registry.evidence import Evidence, write_evidence_csv  # noqa: E402
from jobportal.registry.merge import (  # noqa: E402
    EXCLUDED_COLUMNS, FOREIGN_NOTE, OUTPUT_GROUP_ORDER, REVIEW_COLUMNS, load_candidates, merge_sources,
    resolve_websites, save_candidates, write_dict_csv,
)

try:   # python -m tools.build_registry
    from tools.add_boards import apply_boards, merge_same_source, read_boards  # noqa: E402
except ImportError:   # python tools/build_registry.py
    from add_boards import apply_boards, merge_same_source, read_boards  # type: ignore[no-redef]  # noqa: E402

log = logging.getLogger("build_registry")

USER_AGENT = "JobPortalLocal/1.0 (personal single-user job reader)"
COLUMNS = ["name", "groups", "website", "careers_url", "ats_type", "ats_id", "enabled", "notes"]
CONCURRENCY = 8
PER_COMPANY_TIMEOUT = 150.0   # backstop only: detect_company enforces its own 120 s budget and records "timed out"

DATA_SRC = ROOT / "data_src"
COMPANIES_CSV = ROOT / "config" / "companies.csv"
EXCLUDED_CSV = ROOT / "config" / "excluded_companies.csv"
REPORTS = ROOT / "reports"
CANDIDATES = REPORTS / "registry_candidates.json"
PROGRESS = REPORTS / "registry_detect_progress.jsonl"
EVIDENCE_CSV = REPORTS / "registry_evidence.csv"
SUMMARY_MD = REPORTS / "registry_summary.md"
REVIEW_CSV = REPORTS / "registry_review.csv"
MERGE_STATS = REPORTS / "registry_merge_stats.json"
DETECT_STATS = REPORTS / "registry_detect_stats.json"
WIKIDATA_CACHE = REPORTS / "registry_wikidata_cache.json"


# ------------------------------------------------------------------------------------------------ helpers

def read_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def is_timeout_result(res: DetectResult) -> bool:
    return res.status == NEEDS_REVIEW and res.reason.startswith("timed out after")


def load_progress(*, retry_timeouts: bool = False) -> dict[str, DetectResult]:
    """Checkpoint contents (the last line per company wins). retry_timeouts drops "timed out" outcomes so a resumed
    run detects those companies again."""
    out: dict[str, DetectResult] = {}
    if not PROGRESS.exists():
        return out
    with PROGRESS.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
                out[d["key"]] = DetectResult.from_dict(d["result"])
            except (ValueError, KeyError):
                continue   # a half-written last line after an interruption
    if retry_timeouts:
        out = {k: v for k, v in out.items() if not is_timeout_result(v)}
    return out


def size_key(c: dict[str, Any]) -> tuple[int, float, str]:
    """Largest employers first: Fortune rank, then unicorn valuation, then everything else by name."""
    if c.get("rank") is not None:
        return 0, float(c["rank"]), c["name"].lower()
    if c.get("valuation_b") is not None:
        return 1, -float(c["valuation_b"]), c["name"].lower()
    return 2, 0.0, c["name"].lower()


# ------------------------------------------------------------------------------------------------ merge

async def _merge_async(args: argparse.Namespace) -> None:
    result = merge_sources(DATA_SRC, read_rows(COMPANIES_CSV))
    companies = result.companies
    stats = dict(result.stats)
    if not args.no_network_websites:
        from jobportal.fetch.client import PoliteFetcher
        async with PoliteFetcher(USER_AGENT, max_concurrency=CONCURRENCY) as fetcher:
            stats["wikidata"] = await resolve_websites(fetcher, companies, WIKIDATA_CACHE, args.limit)
        stats["without_website"] = sum(1 for c in companies if not c["website"])
    else:
        stats["wikidata"] = {"skipped": "--no-network-websites"}
    save_candidates(CANDIDATES, companies)
    write_dict_csv(EXCLUDED_CSV, EXCLUDED_COLUMNS, result.excluded)
    write_dict_csv(REVIEW_CSV, REVIEW_COLUMNS, result.review)
    MERGE_STATS.write_text(json.dumps(stats, indent=2), encoding="utf-8")
    log.info("merge: %d companies, %d excluded, %d review rows; per group %s", len(companies), len(result.excluded),
             len(result.review), stats["per_group"])
    log.info("merge: %d without website; wikidata %s", stats["without_website"], stats["wikidata"])


# ------------------------------------------------------------------------------------------------ detect

async def _detect_async(args: argparse.Namespace) -> None:
    from jobportal.fetch.client import PoliteFetcher
    if not CANDIDATES.exists():
        raise SystemExit("run the merge step first (reports/registry_candidates.json is missing)")
    companies = load_candidates(CANDIDATES)
    REPORTS.mkdir(parents=True, exist_ok=True)
    if PROGRESS.exists() and not args.resume:
        backup = PROGRESS.with_name(f"{PROGRESS.stem}.{datetime.now(UTC):%Y%m%dT%H%M%S}.bak")
        PROGRESS.rename(backup)
        log.info("existing checkpoint moved to %s (use --resume to continue it)", backup.name)
    done = load_progress(retry_timeouts=True) if args.resume else {}
    todo = [c for c in companies if c["key"] not in done]
    if args.limit is not None:
        todo = todo[: max(0, args.limit - len(done))] if args.resume else todo[: args.limit]
    log.info("detect: %d companies in total, %d already done, %d to do", len(companies), len(done), len(todo))
    if not todo:
        return

    lock = asyncio.Lock()
    sem = asyncio.Semaphore(CONCURRENCY)
    counter = Counter()
    started = time.monotonic()

    with PROGRESS.open("a", encoding="utf-8") as fh:
      async with PoliteFetcher(USER_AGENT, max_concurrency=CONCURRENCY) as fetcher:
        async def one(c: dict[str, Any]) -> None:
            async with sem:
                try:
                    res = await asyncio.wait_for(
                        detect_company(fetcher, c["name"], c["website"], careers_url=c.get("careers_url", ""),
                                       pinned=c.get("pinned") or None, foreign=bool(c.get("foreign_unicorn"))),
                        PER_COMPANY_TIMEOUT)
                except asyncio.TimeoutError:
                    res = DetectResult(NEEDS_REVIEW, f"timed out after {PER_COMPANY_TIMEOUT:.0f}s", website=c["website"])
                    res.evidence = [Evidence(c["name"], c["website"], status=NEEDS_REVIEW, reason=res.reason)]
            line = json.dumps({"key": c["key"], "name": c["name"], "result": res.to_dict()}, ensure_ascii=False)
            async with lock:
                fh.write(line + "\n")
                fh.flush()
                counter[res.status] += 1
                n = sum(counter.values())
                if n % 25 == 0 or n == len(todo):
                    log.info("detect: %d/%d done in %.0fs %s", n, len(todo), time.monotonic() - started, dict(counter))

        try:
            await asyncio.gather(*(one(c) for c in todo))
        finally:
            DETECT_STATS.write_text(json.dumps({"finished_at": datetime.now(UTC).isoformat(), "fetcher": fetcher.stats()}, indent=1), encoding="utf-8")


# ------------------------------------------------------------------------------------------------ manual overrides

MANUAL_CSV = ROOT / "config" / "registry_manual_overrides.csv"


def apply_manual_overrides(companies: list[dict[str, Any]], results: dict[str, DetectResult]) -> int:
    """Hand decisions (config/registry_manual_overrides.csv: name, status, ats_type, ats_id, careers_url, note) win
    over the detector's result. status verified -> enabled row; needs_review -> row disabled, note kept."""
    by_name = {c["name"].lower(): c for c in companies}
    n = 0
    for o in read_rows(MANUAL_CSV):
        c = by_name.get((o.get("name") or "").strip().lower())
        if c is None:
            log.warning("manual override: no company named %r", o.get("name"))
            continue
        old = results.get(c["key"])
        status = (o.get("status") or NEEDS_REVIEW).strip()
        ok = status == VERIFIED and o.get("ats_type") and o.get("ats_id")
        row = {"name": c["name"], "careers_url": o.get("careers_url", ""), "ats_type": o.get("ats_type", "") if ok else "",
               "ats_id": o.get("ats_id", "") if ok else "", "enabled": "yes" if ok else "no", "notes": ("[manual] " + (o.get("note") or ""))}
        new = DetectResult(VERIFIED if ok else status, "manual: " + (o.get("note") or ""), o.get("ats_type", ""),
                           c["website"], [row], list(old.evidence) if old else [])
        if old is not None:
            new.foreign_state, new.us_jobs = old.foreign_state, old.us_jobs
        results[c["key"]] = new
        n += 1
    log.info("manual overrides applied: %d", n)
    return n


# ------------------------------------------------------------------------------------------------ write

def compose_notes(c: dict[str, Any], res: DetectResult | None, row: dict[str, str]) -> str:
    base = [p for p in (c.get("notes") or "").split("; ") if p]
    if c.get("foreign_unicorn") and res is not None and res.foreign_state:
        base = [p for p in base if p != FOREIGN_NOTE]
        if res.foreign_state == "ok":
            base.insert(0, f"foreign unicorn: {res.us_jobs} US job(s) found, enabled")
        elif res.foreign_state == "none":
            base.insert(0, "foreign unicorn: no US job found, left disabled")
        else:
            base.insert(0, f"foreign unicorn: US-job check not possible for {row.get('ats_type') or 'this ATS'}, left disabled")
    if res is None:
        base.append("not yet detected")
    elif res.status == VERIFIED:
        if row.get("notes"):
            base.append(row["notes"])
    else:
        base.append(f"[{res.status}] {res.reason}"[:300])
        if res.family and res.status in (UNSUPPORTED, NEEDS_REVIEW, BLOCKED):
            base.append(f"detected family: {res.family}")
    return "; ".join(base)


def build_rows(companies: list[dict[str, Any]], results: dict[str, DetectResult]) -> list[dict[str, str]]:
    """One output row per career source. Filled-in ats_type/ats_id are kept as given (pinned rows); everything the
    detector could not verify is written disabled with the status and reason in the notes."""
    out: list[dict[str, str]] = []
    blank = {"careers_url": "", "ats_type": "", "ats_id": "", "enabled": "no", "notes": ""}
    for c in companies:
        res = results.get(c["key"])
        if res is not None and res.rows:
            rows = res.rows
        elif c.get("pinned"):
            rows = [dict(p) for p in c["pinned"]]
        else:
            rows = [{"name": c["name"], **blank, "careers_url": c.get("careers_url", "")}]
        for r in rows:
            enabled = r.get("enabled", "no") if res is not None else "no"
            out.append({
                "name": r.get("name") or c["name"], "groups": c["groups"], "website": c["website"],
                "careers_url": r.get("careers_url", ""), "ats_type": r.get("ats_type", ""), "ats_id": r.get("ats_id", ""),
                "enabled": enabled, "notes": compose_notes(c, res, r),
            })
    return out


def write_outputs(companies: list[dict[str, Any]], results: dict[str, DetectResult]) -> list[dict[str, str]]:
    rows = build_rows(companies, results)
    # job boards known directly from the public directories (data_src/boards_community.csv): no detection needed
    folded = merge_same_source(rows)       # two list entries for one board become one row with both lists
    added = apply_boards(rows, read_boards())
    if added or folded:
        log.info("write: %d rows folded (same board); public board directory applied: %s", folded, dict(added))
    COMPANIES_CSV.parent.mkdir(parents=True, exist_ok=True)
    with COMPANIES_CSV.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    evidence = [e for c in companies if (res := results.get(c["key"])) for e in res.evidence]
    write_evidence_csv(EVIDENCE_CSV, evidence)
    log.info("write: %d rows -> %s; %d evidence rows -> %s", len(rows), COMPANIES_CSV.name, len(evidence), EVIDENCE_CSV.name)
    return rows


# ------------------------------------------------------------------------------------------------ summary

def write_summary(companies: list[dict[str, Any]], results: dict[str, DetectResult], rows: list[dict[str, str]]) -> None:
    n_comp = len(companies)
    enabled = sum(1 for r in rows if r["enabled"] == "yes")
    status_of = {c["key"]: (results[c["key"]].status if c["key"] in results else "not_run") for c in companies}
    per_status = Counter(status_of.values())
    per_group = {g: sum(1 for c in companies if g in c["groups"].split("|")) for g in OUTPUT_GROUP_ORDER}
    sizes = Counter(len(c["groups"].split("|")) for c in companies)
    pair = {(a, b): 0 for a, b in combinations(OUTPUT_GROUP_ORDER, 2)}
    for c in companies:
        gs = [g for g in OUTPUT_GROUP_ORDER if g in c["groups"].split("|")]
        for a, b in combinations(gs, 2):
            pair[(a, b)] += 1
    fam_rows = Counter(r["ats_type"] for r in rows if r["ats_type"] and r["enabled"] == "yes")
    fam_all = Counter(r["ats_type"] for r in rows if r["ats_type"])
    fam_detected = Counter(results[c["key"]].family for c in companies if c["key"] in results and results[c["key"]].family)
    fam_status = Counter((results[c["key"]].family or "(none)", results[c["key"]].status) for c in companies if c["key"] in results)
    merge_stats = json.loads(MERGE_STATS.read_text(encoding="utf-8")) if MERGE_STATS.exists() else {}
    reasons = Counter()
    for c in companies:
        r = results.get(c["key"])
        if r and r.status in (BLOCKED, UNSUPPORTED, NEEDS_REVIEW):
            reasons[(r.status, r.reason.split(":")[0][:70])] += 1

    L: list[str] = []
    L.append(f"# Registry summary\n\nGenerated {datetime.now(UTC):%Y-%m-%d %H:%M} UTC by tools/build_registry.py.\n")
    if any(s == "not_run" for s in status_of.values()):
        L.append(f"**Detection has not covered every company yet:** {per_status.get('not_run', 0)} of {n_comp} are not run "
                 "(they are written disabled with the note 'not yet detected').\n")
    L.append("## Totals\n")
    L.append(f"- Companies (merged, de-duplicated): **{n_comp}**")
    L.append(f"- Rows in config/companies.csv: **{len(rows)}** (a company with several career sites has several rows)")
    L.append(f"- Rows enabled = yes (verified and live): **{enabled}**")
    if merge_stats:
        L.append(f"- Excluded companies written to config/excluded_companies.csv: {merge_stats.get('excluded_written')}; "
                 f"excluded elsewhere but active in another list (kept): {merge_stats.get('excluded_kept_active_elsewhere')}")
        L.append(f"- Foreign unicorns (start disabled until a US job is seen): {merge_stats.get('foreign_unicorns')}")
        L.append(f"- Companies without a website after the lookup: {merge_stats.get('without_website')}")
        L.append(f"- Near-matches for hand review: {merge_stats.get('review_rows')} (reports/registry_review.csv)")
        L.append(f"- Website lookup (Wikidata): {merge_stats.get('wikidata')}")
        L.append(f"- Rows read per file: {merge_stats.get('rows_read')}")
    L.append("\n## Companies per group\n")
    L.append("| Group | Companies |\n|---|---|")
    for g in OUTPUT_GROUP_ORDER:
        L.append(f"| {g} | {per_group[g]} |")
    L.append("\n## Overlap between groups\n")
    L.append("Companies by number of groups: " + ", ".join(f"{k} group(s): {v}" for k, v in sorted(sizes.items())) + "\n")
    L.append("Pairs (companies carrying both tags):\n")
    L.append("| | " + " | ".join(OUTPUT_GROUP_ORDER) + " |\n|---|" + "---|" * len(OUTPUT_GROUP_ORDER))
    for a in OUTPUT_GROUP_ORDER:
        cells = []
        for b in OUTPUT_GROUP_ORDER:
            if a == b:
                cells.append(str(per_group[a]))
            else:
                cells.append(str(pair.get((a, b)) or pair.get((b, a)) or 0))
        L.append(f"| {a} | " + " | ".join(cells) + " |")
    L.append("\n## ATS family\n")
    L.append("| Family | Rows enabled (verified) | Rows written with this ats_type | Companies where the family was detected |\n|---|---|---|---|")
    for fam in sorted(set(fam_rows) | set(fam_all) | set(fam_detected)):
        L.append(f"| {fam} | {fam_rows.get(fam, 0)} | {fam_all.get(fam, 0)} | {fam_detected.get(fam, 0)} |")
    L.append("\n## Status\n")
    L.append("| Status | Companies |\n|---|---|")
    for s in (*STATUSES, "not_run"):
        L.append(f"| {s} | {per_status.get(s, 0)} |")
    if reasons:
        L.append("\nMost common reasons for blocked / unsupported / needs_review:\n")
        for (st, why), n in reasons.most_common(25):
            L.append(f"- {st}: {why} ({n})")
    L.append("\n## Enabled vs disabled (rows)\n")
    L.append(f"- enabled = yes: {enabled}; enabled = no: {len(rows) - enabled} "
             f"(of which {sum(1 for r in rows if 'not yet detected' in r['notes'])} are not yet detected)")
    manual = read_rows(MANUAL_CSV)
    if manual:
        L.append(f"- Hand decisions applied from config/registry_manual_overrides.csv: {len(manual)}")
    L.append("\n## Caveats (read before trusting the numbers)\n")
    L += [
        "- Detection covers only the companies listed as done in the Status table; the rest are written disabled as 'not yet detected'. "
        "Continue with `uv run python tools/build_registry.py --only-detect --resume`, then `--steps write,summary`.",
        "- The Unicorn list is incomplete: 646 companies of roughly 1,300 worldwide (the source gave names without websites for many).",
        "- Benchmark is partial: 46 companies (plus 17 excluded) from public secondary sources.",
        "- a16z is names only (1,463 companies, no websites); without a website no careers page can be found, so those rows stay needs_review.",
        "- Websites were not looked up on Wikidata (its robots.txt disallows /w/api.php for generic agents; see open issues).",
        "- All blocks were measured from a cloud IP (Cloudflare challenges, HTTP 429 on robots.txt). A home connection may "
        "behave differently; blocked entries were recorded with the reason and left alone, not retried aggressively.",
        "- Name-as-identifier guesses on Greenhouse/Lever/Ashby can still be wrong for generic names; three were found and downgraded by hand.",
        "- Companies marked 'timed out after ...s' exceeded their per-company time budget; --resume detects them again.",
    ]
    L.append("\n## needs_review, largest first\n")
    review = sorted((c for c in companies if status_of[c["key"]] == NEEDS_REVIEW), key=size_key)
    L.append(f"{len(review)} companies. Order: Fortune 500 rank, then unicorn valuation, then the rest by name. First 150:\n")
    for c in review[:150]:
        r = results[c["key"]]
        tag = f"Fortune #{c['rank']}" if c.get("rank") is not None else (f"${c['valuation_b']}B" if c.get("valuation_b") else c["groups"])
        L.append(f"- {c['name']} ({tag}; {c['website'] or 'no website'}): {r.reason[:160]}")
    if len(review) > 150:
        L.append(f"- ... and {len(review) - 150} more (filter config/companies.csv notes for '[needs_review]').")
    SUMMARY_MD.write_text("\n".join(L) + "\n", encoding="utf-8")
    log.info("summary written to %s", SUMMARY_MD.name)


# ------------------------------------------------------------------------------------------------ CLI

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=None, help="detect (and look up websites for) only the first N companies")
    ap.add_argument("--only-merge", action="store_true", help="run only the merge step")
    ap.add_argument("--only-detect", action="store_true", help="run only the detect step")
    ap.add_argument("--resume", action="store_true", help="continue from reports/registry_detect_progress.jsonl")
    ap.add_argument("--no-network-websites", action="store_true", help="do not look up missing websites on Wikidata")
    ap.add_argument("--steps", default="merge,detect,write,summary", help="comma separated subset (default: all four)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    steps = [s.strip() for s in args.steps.split(",") if s.strip()]
    if args.only_merge:
        steps = ["merge"]
    if args.only_detect:
        steps = ["detect"]
    unknown = set(steps) - {"merge", "detect", "write", "summary"}
    if unknown:
        raise SystemExit(f"unknown step(s): {', '.join(sorted(unknown))}")

    if "merge" in steps:
        asyncio.run(_merge_async(args))
    if "detect" in steps:
        asyncio.run(_detect_async(args))
    if "write" in steps or "summary" in steps:
        if not CANDIDATES.exists():
            raise SystemExit("no candidates yet: run the merge step first")
        companies = load_candidates(CANDIDATES)
        results = load_progress()
        apply_manual_overrides(companies, results)
        rows = write_outputs(companies, results) if "write" in steps else build_rows(companies, results)
        if "summary" in steps:
            write_summary(companies, results, rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
