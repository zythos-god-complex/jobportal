"""Longer SQL strings used by repo.py. Named parameters (:name) throughout."""
from __future__ import annotations

# Column list for loading a full JobRow (jobs j joined with companies c).
JOB_SELECT = """
SELECT j.id, j.company_id, j.job_id, j.url, j.title, j.role, j.role_keyword, j.locations, j.countries,
       j.location_status, j.workplace, j.employment_type, j.department, j.posted_at, j.first_seen_at,
       j.last_seen_at, j.last_checked_at, j.group_key, j.source_family, j.facts_json, j.ai_state, j.ai_model,
       j.ai_attempts, j.details_fetched, j.shown, j.hidden_reasons, j.labels, j.description_compressed,
       j.state, j.closed_at, j.extra, j.ats_group_key, j.backfilled,
       c.name AS company_name, c.groups AS company_groups, c.ats_type AS company_ats_type,
       c.baseline_at AS company_baseline_at, c.is_delayed_source AS company_is_delayed
FROM jobs j JOIN companies c ON c.id = j.company_id
"""

# Feed: collapse jobs sharing a group_key into one row (the earliest-seen member), newest group first.
# "Newest" is first_seen_at, except for backfilled jobs (shown by the show_posted_since backfill), which sort by
# their own posted_at (never later than first_seen_at) so today's postings come out in posting order.
# {where} adds " AND ..." filter clauses on j/c; {since} is "" or "AND group_updated_at > :since".
FEED_SQL = """
WITH base AS (
    SELECT j.id, j.company_id, j.job_id, j.url, j.title, j.role, j.role_keyword, j.locations, j.countries,
           j.location_status, j.workplace, j.employment_type, j.posted_at, j.first_seen_at, j.updated_at,
           j.group_key, j.min_years, j.max_years, j.sponsorship, j.labels, j.ai_state, j.shown,
           j.us_person_hidden,
           CASE WHEN j.backfilled = 1 AND j.posted_at IS NOT NULL THEN MIN(j.posted_at, j.first_seen_at)
                ELSE j.first_seen_at END AS sort_at,
           c.name AS company_name, c.groups AS company_groups,
           c.is_delayed_source AS is_delayed_source, c.ats_type AS ats_type
    FROM jobs j JOIN companies c ON c.id = j.company_id
    WHERE j.state = 'open' AND (j.shown = 1 OR (:inc_us = 1 AND j.us_person_hidden = 1)) {where}
), ranked AS (
    SELECT base.*,
           ROW_NUMBER() OVER (PARTITION BY group_key ORDER BY first_seen_at ASC, id ASC) AS rn,
           COUNT(*) OVER (PARTITION BY group_key) AS member_count,
           MAX(updated_at) OVER (PARTITION BY group_key) AS group_updated_at
    FROM base
)
SELECT * FROM ranked WHERE rn = 1 {since}
ORDER BY sort_at DESC, id DESC
LIMIT :limit OFFSET :offset
"""

# Members of the groups on a feed page (same visibility rule as the feed, no other filters).
GROUP_MEMBERS_SQL = """
SELECT j.id, j.group_key, j.url, j.locations, j.countries, j.first_seen_at
FROM jobs j
WHERE j.state = 'open' AND (j.shown = 1 OR (:inc_us = 1 AND j.us_person_hidden = 1))
  AND j.group_key IN ({placeholders})
ORDER BY j.first_seen_at ASC, j.id ASC
"""

FEED_STAMP_SQL = """
SELECT COUNT(*) AS n, COALESCE(MAX(updated_at), '') AS last_change
FROM jobs WHERE state = 'open' AND (shown = 1 OR (:inc_us = 1 AND us_person_hidden = 1))
"""

COMPANY_HEALTH_SQL = """
SELECT c.id, c.name, c.groups, c.status, c.status_reason, c.ats_type, c.ats_id, c.state, c.enabled,
       c.is_delayed_source, c.careers_url, c.baseline_at, c.last_success_at, c.last_attempt_at,
       c.open_jobs_seen, c.consecutive_failures, c.cooloff_until, c.last_error,
       COALESCE(m.matches, 0) AS matches
FROM companies c
LEFT JOIN (SELECT company_id, COUNT(*) AS matches FROM jobs WHERE state = 'open' AND shown = 1
           GROUP BY company_id) m ON m.company_id = c.id
WHERE c.in_csv = 1 {where}
ORDER BY CASE c.status WHEN 'working' THEN 1 ELSE 0 END, c.name COLLATE NOCASE
"""

PROBLEM_WHERE = "AND (c.enabled = 1 AND (c.status != 'working' OR c.consecutive_failures > 0))"

COVERAGE_BY_STATUS_SQL = """
SELECT status, COUNT(*) AS companies, SUM(CASE WHEN state != 'live' THEN 1 ELSE 0 END) AS baselining
FROM companies WHERE in_csv = 1 AND enabled = 1 GROUP BY status
"""

COVERAGE_BY_FAMILY_SQL = """
SELECT CASE WHEN ats_type = '' THEN '(not detected)' ELSE ats_type END AS family, status, COUNT(*) AS companies
FROM companies WHERE in_csv = 1 AND enabled = 1 GROUP BY family, status
"""

# Rows to re-screen after the user adds role keywords: open jobs first seen after baseline that
# failed the title check. (company_id, job_id, title, posted_at, group_key)
UNMATCHED_TITLES_SQL = """
SELECT s.company_id, s.job_id, s.title, s.posted_at, s.group_key
FROM seen_jobs s JOIN companies c ON c.id = s.company_id
WHERE s.state = 'open' AND s.is_old = 0 AND s.title_matched = 0 AND c.in_csv = 1 AND c.enabled = 1
ORDER BY s.first_seen_at DESC
"""

# Purge closed rows older than a cutoff. Jobs first (they reference nothing), then seen ids.
PURGE_JOBS_SQL = "DELETE FROM jobs WHERE state = 'closed' AND closed_at < :cutoff"
PURGE_SEEN_SQL = "DELETE FROM seen_jobs WHERE state = 'closed' AND closed_at < :cutoff"

# Backfill pass (show_posted_since): open, dated seen ids of live companies that were never screened (title_matched
# NULL: seen silently during a baseline, or skipped as "posted before the baseline") and have no jobs row.
# A posting date at exactly 00:00:00 UTC is a day-precision date and is compared by calendar day (:day, YYYY-MM-DD);
# anything else is a timestamp compared with :start (UTC start of the owner's local day). Newest postings first.
BACKFILL_CANDIDATES_SQL = """
SELECT s.company_id, s.job_id
FROM seen_jobs s JOIN companies c ON c.id = s.company_id
WHERE s.state = 'open' AND s.title_matched IS NULL AND s.posted_at IS NOT NULL
  AND (s.posted_at >= :start OR (substr(s.posted_at, 12, 8) = '00:00:00' AND substr(s.posted_at, 1, 10) >= :day))
  AND c.in_csv = 1 AND c.enabled = 1 AND c.state = 'live' AND c.status IN ('working', 'needs_review')
  AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.company_id = s.company_id AND j.job_id = s.job_id)
ORDER BY s.posted_at DESC
"""

# The same candidates as ids + titles, read in keyset pages (newest first, ties by company_id, job_id) so the
# backfill can apply the local title screen before any cap. :after_posted NULL = first page; otherwise only rows
# strictly after the cursor (:after_posted, :after_company, :after_job) in that order.
BACKFILL_SCAN_SQL = """
SELECT s.company_id, s.job_id, s.title, s.posted_at
FROM seen_jobs s JOIN companies c ON c.id = s.company_id
WHERE s.state = 'open' AND s.title_matched IS NULL AND s.posted_at IS NOT NULL
  AND (s.posted_at >= :start OR (substr(s.posted_at, 12, 8) = '00:00:00' AND substr(s.posted_at, 1, 10) >= :day))
  AND c.in_csv = 1 AND c.enabled = 1 AND c.state = 'live' AND c.status IN ('working', 'needs_review')
  AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.company_id = s.company_id AND j.job_id = s.job_id)
  AND (:after_posted IS NULL OR s.posted_at < :after_posted
       OR (s.posted_at = :after_posted AND (s.company_id > :after_company
            OR (s.company_id = :after_company AND s.job_id > :after_job))))
ORDER BY s.posted_at DESC, s.company_id, s.job_id
LIMIT :limit
"""

# Same rule for one company (used while it is still baselining, when rescreen requests are not read).
BACKFILL_COMPANY_SQL = """
SELECT s.job_id
FROM seen_jobs s
WHERE s.company_id = :company_id AND s.state = 'open' AND s.title_matched IS NULL AND s.posted_at IS NOT NULL
  AND (s.posted_at >= :start OR (substr(s.posted_at, 12, 8) = '00:00:00' AND substr(s.posted_at, 1, 10) >= :day))
  AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.company_id = s.company_id AND j.job_id = s.job_id)
ORDER BY s.posted_at DESC
LIMIT :limit
"""
