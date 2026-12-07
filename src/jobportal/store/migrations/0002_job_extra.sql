-- Persist what an adapter needs to talk about a stored job again after a restart.
-- extra: JobListing.extra as JSON (Workday keeps its externalPath there). Detail retries and liveness
--        checks rebuild the JobListing from the row, so without this they cannot work after a restart.
-- ats_group_key: JobListing.group_key (the ATS's own id shared by one job posted in several places),
--        kept so a later re-upsert does not lose the grouping.
-- Do not put BEGIN/COMMIT in migration files: the runner wraps each file in one transaction.

ALTER TABLE jobs ADD COLUMN extra TEXT NOT NULL DEFAULT '{}';
ALTER TABLE jobs ADD COLUMN ats_group_key TEXT;
