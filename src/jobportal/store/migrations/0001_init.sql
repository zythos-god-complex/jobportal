-- Initial schema (PLAN.md section 13). All timestamps are UTC ISO-8601 text ("2026-12-07T10:15:00Z"),
-- which sorts correctly as plain text. JSON columns hold JSON text.
-- Do not put BEGIN/COMMIT in migration files: the runner wraps each file in one transaction.

CREATE TABLE companies (
    id                  INTEGER PRIMARY KEY,
    csv_key             TEXT NOT NULL UNIQUE,            -- Company.key of the CSV row that created/owns this row
    name                TEXT NOT NULL,
    groups              TEXT NOT NULL DEFAULT '[]',      -- JSON list
    website             TEXT NOT NULL DEFAULT '',
    careers_url         TEXT NOT NULL DEFAULT '',
    ats_type            TEXT NOT NULL DEFAULT '',        -- effective adapter family ('' = not detected yet)
    ats_id              TEXT NOT NULL DEFAULT '',
    ats_from_csv        INTEGER NOT NULL DEFAULT 0,      -- 1 when ats_type/ats_id were filled in by the CSV (always wins)
    notes               TEXT NOT NULL DEFAULT '',
    enabled             INTEGER NOT NULL DEFAULT 1,
    in_csv              INTEGER NOT NULL DEFAULT 1,      -- 0 once the row disappears from the CSV
    is_delayed_source   INTEGER NOT NULL DEFAULT 0,      -- generic/sitemap sources that refresh slowly
    status              TEXT NOT NULL DEFAULT 'needs_review'
                        CHECK (status IN ('working', 'blocked', 'unsupported', 'needs_review')),
    status_reason       TEXT NOT NULL DEFAULT '',
    state               TEXT NOT NULL DEFAULT 'new' CHECK (state IN ('new', 'baselining', 'live')),
    baseline_at         TEXT,                            -- start of the first baselining attempt
    last_success_at     TEXT,
    last_attempt_at     TEXT,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    failing_since       TEXT,
    cooloff_until       TEXT,
    last_error          TEXT NOT NULL DEFAULT '',
    open_jobs_seen      INTEGER,
    etag                TEXT,
    last_modified       TEXT,
    last_sweep_at       TEXT,                            -- last complete listing used for the closure sweep
    last_probe_at       TEXT,                            -- last re-probe of a blocked source
    evidence_first_at   TEXT,
    evidence_last_at    TEXT,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
CREATE INDEX idx_companies_status ON companies(status);
CREATE INDEX idx_companies_name ON companies(name COLLATE NOCASE);
CREATE INDEX idx_companies_due ON companies(last_attempt_at) WHERE enabled = 1 AND in_csv = 1;

CREATE TABLE detection_evidence (
    id               INTEGER PRIMARY KEY,
    company_id       INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    recorded_at      TEXT NOT NULL,
    page_url         TEXT NOT NULL DEFAULT '',           -- page that was examined
    redirect_chain   TEXT NOT NULL DEFAULT '[]',         -- JSON list of URLs
    pattern          TEXT NOT NULL DEFAULT '',           -- fingerprint that matched
    snippet          TEXT NOT NULL DEFAULT '',
    ats_type         TEXT NOT NULL DEFAULT '',
    ats_id           TEXT NOT NULL DEFAULT '',
    probe_ok         INTEGER,                            -- NULL = no live test made
    probe_reason     TEXT NOT NULL DEFAULT '',
    probe_job_count  INTEGER,
    outcome          TEXT NOT NULL DEFAULT ''            -- verified | blocked | unsupported | needs_review
);
CREATE INDEX idx_evidence_company ON detection_evidence(company_id, recorded_at);

CREATE TABLE seen_jobs (
    company_id     INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    job_id         TEXT NOT NULL,
    title          TEXT NOT NULL,
    first_seen_at  TEXT NOT NULL,
    last_seen_at   TEXT NOT NULL,
    state          TEXT NOT NULL DEFAULT 'open' CHECK (state IN ('open', 'closed')),
    closed_at      TEXT,
    miss_count     INTEGER NOT NULL DEFAULT 0,           -- consecutive complete listings that lacked it
    posted_at      TEXT,
    group_key      TEXT,
    is_old         INTEGER NOT NULL DEFAULT 0,           -- seen during baseline or posted before baseline: never shown
    title_matched  INTEGER,                              -- NULL = not screened yet
    stage          TEXT NOT NULL DEFAULT 'seen',         -- last screening stage reached
    PRIMARY KEY (company_id, job_id)
) WITHOUT ROWID;
CREATE INDEX idx_seen_closed ON seen_jobs(closed_at) WHERE state = 'closed';
CREATE INDEX idx_seen_rescreen ON seen_jobs(company_id) WHERE state = 'open' AND is_old = 0 AND title_matched = 0;

CREATE TABLE jobs (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id              INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    job_id                  TEXT NOT NULL,
    url                     TEXT NOT NULL,
    title                   TEXT NOT NULL,
    role                    TEXT,
    role_keyword            TEXT,
    locations               TEXT NOT NULL DEFAULT '[]',
    countries               TEXT NOT NULL DEFAULT '[]',
    location_status         TEXT,                        -- us | unclear | non_us
    workplace               TEXT,
    employment_type         TEXT,
    department              TEXT,
    posted_at               TEXT,
    first_seen_at           TEXT NOT NULL,
    last_seen_at            TEXT NOT NULL,
    last_checked_at         TEXT,                        -- last liveness check of the job's own page
    updated_at              TEXT NOT NULL,
    group_key               TEXT NOT NULL,
    source_family           TEXT NOT NULL DEFAULT '',
    facts_json              TEXT,
    min_years               INTEGER,                     -- denormalised from facts for feed filtering
    max_years               INTEGER,
    sponsorship             TEXT,
    us_person_only          INTEGER NOT NULL DEFAULT 0,
    ai_state                TEXT NOT NULL DEFAULT 'not_needed',
    ai_model                TEXT,
    ai_attempts             INTEGER NOT NULL DEFAULT 0,
    details_fetched         INTEGER NOT NULL DEFAULT 0,
    shown                   INTEGER NOT NULL DEFAULT 0,
    us_person_hidden        INTEGER NOT NULL DEFAULT 0,  -- hidden only because of "US persons only"
    hidden_reasons          TEXT NOT NULL DEFAULT '[]',
    labels                  TEXT NOT NULL DEFAULT '[]',
    description_compressed  BLOB,                        -- zlib; only while the job is shown and open
    state                   TEXT NOT NULL DEFAULT 'open' CHECK (state IN ('open', 'closed')),
    closed_at               TEXT,
    UNIQUE (company_id, job_id)
);
CREATE INDEX idx_jobs_feed ON jobs(first_seen_at DESC, id DESC) WHERE state = 'open' AND (shown = 1 OR us_person_hidden = 1);
CREATE INDEX idx_jobs_group ON jobs(group_key);
CREATE INDEX idx_jobs_company ON jobs(company_id, state);
CREATE INDEX idx_jobs_updated ON jobs(updated_at);
CREATE INDEX idx_jobs_ai ON jobs(first_seen_at DESC) WHERE ai_state = 'pending' AND state = 'open';
CREATE INDEX idx_jobs_details ON jobs(first_seen_at DESC) WHERE details_fetched = 0 AND state = 'open' AND shown = 1;
CREATE INDEX idx_jobs_liveness ON jobs(last_checked_at) WHERE state = 'open' AND shown = 1;
CREATE INDEX idx_jobs_closed ON jobs(closed_at) WHERE state = 'closed';

CREATE TABLE ai_cache (
    cache_key       TEXT NOT NULL,                       -- hash of the text sent
    prompt_version  TEXT NOT NULL,
    result_json     TEXT NOT NULL,
    model           TEXT NOT NULL DEFAULT '',
    created_at      TEXT NOT NULL,
    PRIMARY KEY (cache_key, prompt_version)
) WITHOUT ROWID;

CREATE TABLE ai_chain_state (
    entry_key       TEXT PRIMARY KEY,                    -- e.g. "groq:openai/gpt-oss-120b"
    healthy         INTEGER NOT NULL DEFAULT 1,
    reason          TEXT NOT NULL DEFAULT '',
    unhealthy_until TEXT,                                -- timed unhealthy (3x 5xx): retest after this
    cooldown_until  TEXT,                                -- rate-limit cool-down
    fail_streak     INTEGER NOT NULL DEFAULT 0,
    calls_today     INTEGER NOT NULL DEFAULT 0,
    tokens_today    INTEGER NOT NULL DEFAULT 0,
    day             TEXT NOT NULL DEFAULT '',            -- YYYY-MM-DD the counters belong to
    updated_at      TEXT NOT NULL DEFAULT ''
);

CREATE TABLE runs (
    id                INTEGER PRIMARY KEY,
    kind              TEXT NOT NULL DEFAULT 'cycle',
    started_at        TEXT NOT NULL,
    finished_at       TEXT,
    duration_s        REAL,
    requests          INTEGER NOT NULL DEFAULT 0,
    not_modified      INTEGER NOT NULL DEFAULT 0,
    companies_checked INTEGER NOT NULL DEFAULT 0,
    new_jobs          INTEGER NOT NULL DEFAULT 0,
    matches           INTEGER NOT NULL DEFAULT 0,
    errors            INTEGER NOT NULL DEFAULT 0,
    deadline_hit      INTEGER NOT NULL DEFAULT 0,
    carried_over      TEXT NOT NULL DEFAULT '[]',        -- JSON list of unfinished work
    notes             TEXT NOT NULL DEFAULT ''
);
CREATE INDEX idx_runs_started ON runs(started_at);

CREATE TABLE settings (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,                           -- JSON
    updated_at  TEXT NOT NULL
) WITHOUT ROWID;

CREATE TABLE ui_state (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,                           -- JSON
    updated_at  TEXT NOT NULL
) WITHOUT ROWID;
