"""Add the job boards listed in data_src/boards_community.csv to config/companies.csv.

    uv run python tools/add_boards.py             # apply to config/companies.csv
    uv run python tools/add_boards.py --dry-run   # only say what would change

The boards come from public directories of company job boards on Greenhouse, Ashby and Lever (see
data_src/README_boards.md). Each row already says which system and which id, so nothing has to be detected.

What happens to a board (running this twice changes nothing more):
  * the same system and id is already in the file           -> nothing;
  * a company of that name is in the file without a source  -> that row gets the board (its lists are kept),
    unless the board's id does not look like that name (column attach_by_name = no: a likely namesake);
  * a company of that name is already watched elsewhere     -> nothing (one source per company);
  * otherwise                                               -> a new row in the group "community".
Names are compared strictly: "Gusto, Inc." is "Gusto", but "Post" is not "Post Holdings".

Rows that point at the very same board (two list entries for one company) are folded into one row that
carries the lists of both, so the same job is not shown twice.

tools/build_registry.py runs the same step at the end of its write step, so a full rebuild keeps the boards.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
try:
    import jobportal  # noqa: F401
except ImportError:   # run from a checkout without an installed package
    sys.path.insert(0, str(ROOT / "src"))

from jobportal.registry.names import name_tokens  # noqa: E402

COMPANIES_CSV = ROOT / "config" / "companies.csv"
BOARDS_CSV = ROOT / "data_src" / "boards_community.csv"
COLUMNS = ["name", "groups", "website", "careers_url", "ats_type", "ats_id", "enabled", "notes"]
GROUP = "community"
MIN_NAME_CHARS = 4      # shorter names ("Arc", "Go") are too ambiguous to match on the name alone
_NO = {"no", "n", "false", "0"}
_LEGAL_FORMS = {"inc", "incorporated", "llc", "ltd", "limited", "corp", "corporation", "co", "plc"}


def read_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8-sig") as fh:
        return [{k: (v or "") for k, v in row.items() if k} for row in csv.DictReader(fh)]


def read_boards(path: Path = BOARDS_CSV) -> list[dict[str, str]]:
    return read_rows(path)


def strict_key(name: str) -> str:
    """Letters and digits of the name without a leading 'The' and a trailing legal form. Deliberately keeps
    brand words such as Holdings, Group or Labs: "Post" must not match "Post Holdings"."""
    tokens = name_tokens(name)
    while len(tokens) > 1 and tokens[-1] in _LEGAL_FORMS:
        tokens.pop()
    if len(tokens) > 1 and tokens[0] == "the":
        tokens = tokens[1:]
    return "".join(tokens)


def _name_keys(name: str) -> set[str]:
    """The company's strict name key, and the same without a ' - division' ending."""
    base = re.sub(r"\s+-\s+.*$", "", name)
    return {strict_key(name), strict_key(base)} - {""}


def _board_id(ats_type: str, ats_id: str) -> tuple[str, str]:
    return ats_type.strip().lower(), ats_id.strip().lower()


def _is_on(row: dict[str, str]) -> bool:
    return (row.get("enabled") or "yes").strip().lower() not in _NO


def merge_same_source(rows: list[dict[str, str]]) -> int:
    """Fold rows that share one board (same system and id) into the first of them, in place. The kept row gets
    the lists of the others and is switched on if any of them was. Returns how many rows were removed."""
    first: dict[tuple[str, str], dict[str, str]] = {}
    drop: list[int] = []
    for i, row in enumerate(rows):
        if not (row.get("ats_type") and row.get("ats_id")):
            continue
        kept = first.setdefault(_board_id(row["ats_type"], row["ats_id"]), row)
        if kept is row:
            continue
        groups = [g for g in (kept.get("groups") or "").split("|") if g]
        groups += [g for g in (row.get("groups") or "").split("|") if g and g not in groups]
        kept["groups"] = "|".join(groups)
        if _is_on(row) and not _is_on(kept):
            kept["enabled"] = "yes"
        also = f"also listed as '{row.get('name', '').strip()}'"
        if row.get("name", "").strip() != kept.get("name", "").strip() and also not in (kept.get("notes") or ""):
            kept["notes"] = "; ".join(p for p in ((kept.get("notes") or "").strip(), also) if p)
        drop.append(i)
    for i in reversed(drop):
        del rows[i]
    return len(drop)


def apply_boards(rows: list[dict[str, str]], boards: list[dict[str, str]]) -> Counter[str]:
    """Merge the boards into rows (config/companies.csv rows as dicts), in place. Returns what was done."""
    stats: Counter[str] = Counter()
    known = {_board_id(r.get("ats_type", ""), r.get("ats_id", "")) for r in rows if r.get("ats_type")}
    by_name: dict[str, list[dict[str, str]]] = {}
    for r in rows:
        for key in _name_keys(r.get("name", "")):
            by_name.setdefault(key, []).append(r)

    for b in boards:
        name, ats_type, ats_id = (b.get("name") or "").strip(), (b.get("ats_type") or "").strip().lower(), (b.get("ats_id") or "").strip()
        if not (name and ats_type and ats_id):
            stats["skipped: row without name, system or id"] += 1
            continue
        if _board_id(ats_type, ats_id) in known:
            stats["already in the file"] += 1
            continue
        enabled = "yes" if _is_on(b) else "no"
        note = (b.get("note") or "").strip()
        url = (b.get("board_url") or "").strip()
        key = strict_key(name)
        same = by_name.get(key, [])
        if any(r.get("ats_type") and _is_on(r) for r in same):
            stats["company already watched through another source"] += 1
            continue
        blank = [r for r in same if not r.get("ats_type")]
        # attach_by_name "no": the board's id does not look like its name (Greenhouse board "Maven" with the id
        # "mavensecuritiesholdingltd"), so it may be a namesake of the list company; it gets a row of its own.
        may_attach = (b.get("attach_by_name") or "yes").strip().lower() not in _NO
        if len(blank) == 1 and len(key) >= MIN_NAME_CHARS and may_attach:
            row = blank[0]
            before = (row.get("notes") or "").strip()
            row.update(ats_type=ats_type, ats_id=ats_id, careers_url=url or row.get("careers_url", ""), enabled=enabled)
            row["notes"] = "; ".join(p for p in ("board from the public directory, matched by name", note,
                                                 f"before: {before[:160]}" if before else "") if p)
            stats["existing company got its board"] += 1
        else:
            row = {"name": name, "groups": GROUP, "website": "", "careers_url": url, "ats_type": ats_type,
                   "ats_id": ats_id, "enabled": enabled, "notes": note}
            rows.append(row)
            by_name.setdefault(key, []).append(row)
            stats["new company"] += 1
        known.add(_board_id(ats_type, ats_id))
    return stats


def write_rows(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="report only, do not write config/companies.csv")
    args = ap.parse_args(argv)
    rows = read_rows(COMPANIES_CSV)
    if not rows:
        raise SystemExit(f"{COMPANIES_CSV} is missing or empty")
    boards = read_boards()
    if not boards:
        raise SystemExit(f"{BOARDS_CSV} is missing or empty")
    before = len(rows)
    folded = merge_same_source(rows)
    stats = apply_boards(rows, boards)
    if folded:
        print(f"{folded:6d}  rows folded into another row for the same board")
    for what, n in stats.most_common():
        print(f"{n:6d}  {what}")
    print(f"{len(rows) - before} rows added, {len(rows)} rows in total, "
          f"{sum(1 for r in rows if r.get('ats_type') and _is_on(r))} with a source and switched on")
    if not args.dry_run:
        write_rows(COMPANIES_CSV, rows)
        print(f"written: {COMPANIES_CSV}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
