-- One-time "show today's postings" backfill (app.yaml: show_posted_since).
-- jobs.backfilled: 1 for a job that was shown through the backfill (it existed, or was posted before the
--        company's baseline, when the app first looked). The feed orders such jobs by their own posted_at.
--        The flag is never cleared by later updates.
-- idx_seen_unscreened: lets the once-per-cycle backfill pass find open, dated, never-screened seen ids cheaply.
-- Do not put BEGIN/COMMIT in migration files: the runner wraps each file in one transaction.

ALTER TABLE jobs ADD COLUMN backfilled INTEGER NOT NULL DEFAULT 0;
CREATE INDEX idx_seen_unscreened ON seen_jobs(posted_at)
    WHERE state = 'open' AND title_matched IS NULL AND posted_at IS NOT NULL;
