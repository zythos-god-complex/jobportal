-- AI title sorting: titles that match none of the owner's phrases are sorted into a role (or "none") by the AI
-- once, in batches, and the answer is kept here for good.
-- title_verdicts: core = the title reduced to its essentials (pipeline.titles.title_core). role = a role key,
--        or '' when the title is none of the roles. source = 'ai' or 'user' (the owner's own choice; the AI
--        never replaces it). sample = one real title that produced this core, for display.
-- title_pending: new jobs waiting for the AI to sort their title (one row per job, grouped by core when sent).
-- Do not put BEGIN/COMMIT in migration files: the runner wraps each file in one transaction.

CREATE TABLE title_verdicts (
    core        TEXT PRIMARY KEY,
    role        TEXT NOT NULL DEFAULT '',
    unsure      INTEGER NOT NULL DEFAULT 0,
    source      TEXT NOT NULL DEFAULT 'ai',
    model       TEXT,
    sample      TEXT NOT NULL DEFAULT '',
    decided_at  TEXT NOT NULL
) WITHOUT ROWID;
CREATE INDEX idx_title_verdicts_time ON title_verdicts(decided_at);

CREATE TABLE title_pending (
    core        TEXT NOT NULL,
    company_id  INTEGER NOT NULL,
    job_id      TEXT NOT NULL,
    title       TEXT NOT NULL,
    queued_at   TEXT NOT NULL,
    attempts    INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (core, company_id, job_id)
) WITHOUT ROWID;
CREATE INDEX idx_title_pending_time ON title_pending(queued_at)
