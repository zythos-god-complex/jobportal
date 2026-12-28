-- Sources the app finds by itself, and descriptions that cannot be read.
-- companies.found_for:    not empty when ats_type / ats_id were found by the source finder (pipeline.finder) and not
--                         taken from companies.csv. It holds what the file says for this row: "none" when the file
--                         names no source, else "<ats_type>|<ats_id>" of the source that stopped working. As long as
--                         the file still says that, the found source stays in force; when the file changes, it wins.
-- companies.last_find_at: when the finder last looked for this company's career site.
-- jobs.detail_failures:   how often reading this job's own page failed. Kept across restarts, so a page that never
--                         gives a description is not asked for ever.
-- Do not put BEGIN/COMMIT in migration files: the runner wraps each file in one transaction.

ALTER TABLE companies ADD COLUMN found_for TEXT NOT NULL DEFAULT '';
ALTER TABLE companies ADD COLUMN last_find_at TEXT;
ALTER TABLE jobs ADD COLUMN detail_failures INTEGER NOT NULL DEFAULT 0;
