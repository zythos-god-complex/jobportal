-- Zytheq outbox: jobs the owner chose in the feed to send to the Zytheq job inbox (an outside service of his own).
-- One row per (job, candidate). The body is built when the job is chosen and kept here, because the jobs table
-- drops a description when a job is hidden or closed. A background worker (pipeline.zytheq) sends the rows.
-- job_key:    the id sent to Zytheq, "<system>:<board id>:<the source's own job id>". It stays the same for the
--             life of the posting, also if this database is rebuilt (jobs.id would start again at 1).
-- job_pk:     jobs.id of the posting that was sent. Not a foreign key: the row outlives a purged job.
-- payload:    zlib-compressed JSON body. Emptied once the row is sent.
-- hold_until: set while the row waits for the job's description to be read (a job chosen minutes after it
--             appeared). It is sent as soon as the description is stored, or at this time without one.
-- assigned / duplicate: what Zytheq answered (NULL until sent).
-- Do not put BEGIN/COMMIT in migration files: the runner wraps each file in one transaction.

CREATE TABLE zytheq_outbox (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    job_key         TEXT NOT NULL,
    job_pk          INTEGER NOT NULL,
    company_name    TEXT NOT NULL DEFAULT '',
    title           TEXT NOT NULL DEFAULT '',
    url             TEXT NOT NULL DEFAULT '',
    candidate_id    TEXT NOT NULL,
    candidate_name  TEXT NOT NULL DEFAULT '',
    payload         BLOB NOT NULL,
    status          TEXT NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'sent', 'failed')),
    attempts        INTEGER NOT NULL DEFAULT 0,
    next_try_at     TEXT,
    hold_until      TEXT,
    last_error      TEXT NOT NULL DEFAULT '',
    assigned        INTEGER,
    duplicate       INTEGER,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL,
    sent_at         TEXT,
    UNIQUE (job_key, candidate_id)
);
CREATE INDEX idx_zytheq_outbox_due ON zytheq_outbox(next_try_at) WHERE status = 'waiting';
CREATE INDEX idx_zytheq_outbox_job ON zytheq_outbox(job_pk);
CREATE INDEX idx_zytheq_outbox_time ON zytheq_outbox(updated_at)
