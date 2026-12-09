# Job portal: briefing for a new chat

This is a self-contained description of the project for someone (or another Claude chat) who has not seen it.
It was written on 2026-12-09 from the code as it stands at commit `1b46da9`. Where this file and the code
disagree, the code wins.

## 1. What it is

A personal, single-user job portal that runs on the owner's Windows 11 PC (on 24/7). Every 15 minutes it reads
the job boards of about 3,800 companies and shows, in a local web dashboard, only the postings that are **new
since it first looked at each company** and that pass the owner's filters (five roles, US only, experience
range, job type, clearance and citizenship rules). Rules decide first; a free AI model (Groq) is asked only for
what the rules cannot settle. Nothing is hosted: the database, the dashboard and the keys are all on that PC.

## 2. The owner, and the rules he set

He is not a programmer, is comfortable with tech, writes casually and wants speed. Write to him in plain words.

Rules that are still in force (several were said more than once):

- **Budget $0. Everything local. One user.** One deliberate exception, by his own decision: jobs he ticks in
  the feed are sent to his own Zytheq inbox (section 12a). Nothing is ever sent by itself.
- **Sources:** only each company's own career site or the hiring system (ATS) behind it. No LinkedIn, no
  Indeed, no job boards, no staffing sites.
- **Polite fetching:** honest User-Agent, a pace per site, robots.txt respected, logged out. No logins, no
  CAPTCHA solving, no proxy rotation, no way around a block. A site that blocks is marked blocked and left
  alone (it is retried once a day).
- **Keys** live in `.env`. Never log them, commit them or ask for them in chat. The Zytheq inbox address
  (`ZYTHEQ_INBOX_URL`) carries its key in the address and is treated the same way.
- **No testing, ever.** Do not run the app, the test suite or project code. He tests on his own PC and sends
  the log back. Syntax checks only: `python -m compileall` and `node --check`. Say plainly in every hand-over
  that nothing was run.
- **No agents or multi-agent workflows.** Do the work yourself and be quick.
- **The UI must look designed, not generated.** He rejected a first version as "AI slop". The current look is
  the "night desk" theme (section 12).
- **Delivery:** commit and push to the one branch; he then runs `update.bat` on his PC.

## 3. Stack and how it runs

- Python (3.11+; his PC runs 3.13 through `uv`), one process, one asyncio loop: scheduler, fetch cycle, AI
  workers and the web server (FastAPI + uvicorn) together. Entry point `python -m jobportal`
  (`src/jobportal/main.py`).
- SQLite in WAL mode (`data/jobportal.db`), numbered migrations in `src/jobportal/store/migrations/`.
- HTTP client `httpx` behind the project's own `PoliteFetcher`.
- Dashboard: plain HTML, CSS and JavaScript in `src/jobportal/web/static/`. No framework, no build step.
- Libraries: httpx, fastapi, uvicorn, pyyaml, beautifulsoup4, lxml, python-dotenv, tzdata, brotli. No Docker.
- The dashboard listens on `127.0.0.1:8765` only.

## 4. Repository

GitHub `zythos-god-complex/jobportal`, single branch `claude/happy-euler-isokb8` (there is no other branch, so
no pull requests).

```
PLAN.md                 the original plan plus section 0, the real build status (read section 0 first)
README.md               what the owner reads: install, start, settings, what each page means
docs/UI_PLAN.md         the UI/UX plan (layout and behaviour still apply; the colours were replaced)
config/app.yaml         port, cycle length, show_posted_since, first_look_days, AI title token cap
config/ai_chain.yaml    the ordered list of AI models
config/companies.csv    the company list the app reads (6,862 rows)
data_src/               the raw company lists and the board directory, with README_*.md on where each came from
tools/build_registry.py builds companies.csv from data_src (merge, detect the hiring system, write, summary)
tools/add_boards.py     adds the directly known boards of data_src/boards_community.csv to companies.csv
install.bat start.bat stop.bat update.bat autostart-off.bat start_hidden.vbs scripts/autostart.ps1
src/jobportal/
  main.py config.py models.py errors.py logging_setup.py
  fetch/      client.py (PoliteFetcher) limiter.py robots.py challenge.py types.py
  adapters/   one file per hiring system, base.py, _common.py
  registry/   loader.py (reads companies.csv) detect.py merge.py names.py evidence.py
  pipeline/   scheduler.py cycle.py company_check.py background.py decision.py titles.py locations.py
              grouping.py settings_model.py ai_worker.py title_worker.py reports.py zytheq.py
  classify/   rules.py patterns.py facts.py excerpt.py ai.py ai_prompt.py ai_validate.py title_ai.py
  store/      db.py repo.py queries.py migrations/
  web/        app.py deps.py wiring.py schemas.py routes_feed.py routes_settings.py routes_health.py
              routes_zytheq.py routes_pages.py static/
tests/                  early unit tests for fetch, adapters and filters; never run
reports/                written at run time and by the registry tool; ignored by git
```

About 15,000 lines of Python.

## 5. How one check works

`pipeline/scheduler.py` starts a cycle every 15 minutes (measured from the previous start; a tick every 30 s
notices a PC that woke up). `pipeline/cycle.py` runs it:

1. Reload `companies.csv` if the file changed. Read the filter settings.
2. `queue_backfill`: the retroactive part of `show_posted_since` (section 8).
3. Take the companies that are due and split them with `plan_queue`:
   - **main queue**: every company from the owner's own lists;
   - **directory queue**: companies whose only group is `community` (boards taken from public directories).
4. Run the main queue through a worker pool (64 tasks). Each company goes through
   `pipeline/company_check.py`: list its jobs, find the ones not seen before, screen them, record everything
   as seen, close what disappeared.
5. Then two things at once: the directory queue in a pool of its own, and the **background step**
   (`pipeline/background.py`): detect systems for rows without one, fetch descriptions still missing, continue
   first looks of paged sources, the daily full sweep of paged sources, liveness checks of shown jobs, the
   daily retry of blocked companies, purging old closed jobs.
6. Write `reports/coverage.csv` and the run row.

Time limits per cycle: no new background work after 10 minutes, no new work at all after 13, 45 seconds of
grace for work in flight. Companies not reached are carried over and go first next time.

**Sharing a host.** Greenhouse, Ashby and Lever each serve every company from one API host, and all Workday
tenants are treated as one. Requests to such a host go one at a time at a fixed pace, so `plan_queue` places
those companies in the queue at that pace (otherwise one host would hold every worker), and a semaphore per
host keeps the waiting short. List requests may use at most 8 of a cycle's 15 minutes on one shared host. The
owner's companies always fit; the directory boards take turns, the most overdue first, larger boards more often
(`_turn_score`). A board left out is not an error.

## 6. Companies

`config/companies.csv` columns: `name, groups, website, careers_url, ats_type, ats_id, enabled, notes`. One row
is one career source. The identity of a row is `name|ats_type|ats_id`. The app picks up an edited file at the
next cycle; a broken file keeps the last good list in force.

Groups: `fortune500, sp500, unicorn, cloud100, ai50, fast500, vc-sequoia, vc-a16z, vc-accel, vc-benchmark,
community`.

Today: 6,862 rows, **3,806 switched on with a source**. By system: Ashby 1,744, Greenhouse 1,698, Lever 133,
Workday 74, Phenom 55, Oracle 35, SuccessFactors 21, Eightfold 20, iCIMS 10, generic 6, SmartRecruiters 5,
Taleo 4, Jobvite 1. About 3,050 rows have no source (the system could not be found automatically).

Where the rows come from: the list files in `data_src/` (Fortune 500, S&P 500, unicorns, Forbes Cloud 100 and
AI 50, Deloitte Fast 500, the portfolios of Sequoia, a16z, Accel, Benchmark) go through
`tools/build_registry.py`, which merges them (website domain first, then name), detects the hiring system
politely, and writes the file. 2,813 `community` rows come from public directories of Greenhouse, Ashby and
Lever boards (`data_src/boards_community.csv`; credit and licence in `data_src/README_boards.md`), chosen by a
one-time check for US jobs with matching titles; staffing firms, aggregators and demo boards were left out.
`tools/add_boards.py` applies that file and is also run at the end of the builder.

## 7. Reading a source: adapters and the fetcher

`adapters/base.py` defines the interface: `detect(url)`, `list_jobs(fetcher, source, is_seen, state)`,
`get_details(...)`, `probe(...)`. Each returns the shared types in `models.py` (`JobListing`, `JobDetails`,
`ListResult`).

| System | List | Notes |
|---|---|---|
| Greenhouse | whole list, one request | conditional requests (ETag, 304); description needs one request per job |
| Ashby | whole list, one request | conditional requests; description, country and pay come inline |
| Lever | whole list, one request | no conditional requests; description inline |
| Jobvite | whole list | |
| Workday, Oracle, Phenom, SuccessFactors, iCIMS, Taleo, SmartRecruiters, Eightfold, Workable | paged, newest first | a normal check stops at a page where every id is known; a full sweep runs about once a day |
| generic | sitemap plus JobPosting data on the job page | for companies with their own site |

`fetch/client.py` (`PoliteFetcher`) is the only way out to the network: robots.txt per origin, one lane per
host (`fetch/limiter.py`: one request at a time, default one a second with jitter; Greenhouse API 3 a second,
Ashby API 2, Lever API 1, all Workday hosts together 1), 16 requests at once overall, retries with backoff, the
pace halved for an hour after a "too many requests" answer, and detection of bot challenges and login redirects
(`BlockedError`). A caller never waits more than 45 seconds for a lane; past that the request fails as "host
busy".

## 8. "New only"

Per company: `new` → `baselining` → `live` (`companies.state`, `companies.baseline_at` = when the first look
started).

- **First look.** Everything found is recorded in `seen_jobs` silently. Exception, `first_look_days` (default
  2): a posting whose own date is no more than 2 days older than the first look is screened like a new job.
- **Live.** A job id not in `seen_jobs` is new, unless its own date is before the baseline (then it is old).
- **`show_posted_since`** (`config/app.yaml`, a calendar day, stops working by itself two days later): every
  posting dated on or after that day counts as new, for every company. Its retroactive part re-screens jobs
  that were already recorded silently, through "rescreen requests" kept in the `settings` table.
- Jobs shown under either exception are stored with `jobs.backfilled = 1`, which waives the "older than the
  baseline" rule for good.
- **Closing.** Whole-list sources: missing from two complete lists in a row. Paged sources: the job's own page
  is re-checked about every 6 hours, plus the daily sweep. A partial list never closes anything. Closed jobs
  are deleted after 45 days.
- **Surge guard.** A live company that suddenly shows many undated new jobs (more than 25 or 40% of its known
  open jobs) is held and marked for review instead of flooding the feed.
- **One row per job.** Postings that differ only by place share a `group_key` (the system's own id where it
  has one, otherwise title plus a fingerprint of the description).

`seen_jobs` holds every id ever seen (with title, own date, whether it was screened and how far).
`jobs` holds only what passed the title and is not clearly outside the US, shown or hidden, with its facts.

## 9. Filters and the decision

`pipeline/decision.py::decide()` is a pure function, in this order:

1. **Role from the title** (`pipeline/titles.py`): phrase lists per role with include, exclude,
   include-requires and exclude-unless. Roles: `product_manager, business_analyst, ai_engineer,
   software_engineer, cybersecurity`. No phrase hit: the AI's stored verdict for the title is used (section 11).
   No role: not shown, not stored.
2. **Location** (`pipeline/locations.py`): hidden only when every location is positively outside the US.
   Unclear locations are kept.
3. **Older than the company's baseline**: hidden, with the exceptions of section 8.
4. **Job type**: hidden when not among the types shown. Not stated is kept.
5. **Facts from the description**: clearance required → hidden; US citizens only → hidden; "US persons only"
   → hidden unless the owner turns it on; experience against his range (3 to 6 years) under one of three modes
   (`open_ended_show_all` is his choice: any "N+ years" posting is shown); no visa sponsorship → a label, or
   hidden if he ticks that.

Settings live in the `settings` table and are edited on the Settings page.
`pipeline/cycle.py::apply_settings_change()` is the only place that saves them; it re-decides every stored job
at once.

## 10. Reading descriptions: rules, then AI

`classify/rules.py` and `patterns.py` extract the facts (`classify/facts.py`: `min_years, max_years,
sponsorship, citizen_only, us_person_only, clearance, job_type, workplace`), each with the sentence it came
from, and list the fields they could not settle (`unsure`).

Only for unsure fields of a job that would be shown, `pipeline/ai_worker.py` sends a short excerpt (at most
2,500 characters, the sentences around trigger words, `classify/excerpt.py`) to the AI chain
(`classify/ai.py`): Groq's OpenAI-compatible API, models in order `openai/gpt-oss-120b`, `openai/gpt-oss-20b`,
`qwen/qwen3.8-27b`, key from `GROQ_API_KEY` in `.env`. Strict JSON schema answers, validated
(`ai_validate.py`: the evidence must be a quote from the text), cached by excerpt (`ai_cache`). Free limits
per model: 30 requests a minute, 1,000 a day, 8,000 tokens a minute, 200,000 a day. A local pacer stays at 90%
of those; a model that is rate-limited cools down and the next one is used. With no key the app runs on rules
alone.

## 11. Titles the AI sorts

Phrase lists cannot cover every title, so a new job whose title matches no phrase is sent to the AI **once per
distinct title**: `titles.title_core()` strips level words, brackets, requisition numbers and work-mode words
("Senior Software Engineer II, Payments (Remote)" → "software engineer payments"). `pipeline/title_worker.py`
sends about 50 cores per request and stores the verdict for good (`title_verdicts`; waiting ones in
`title_pending`). When a verdict is one of the roles, the jobs with that title are screened again. The owner's
exclude phrases still win, and he can overrule a verdict in Settings ("AI titles"). Budget: 150,000 tokens a
day (`title_ai_tokens_per_day`).

## 12. Dashboard

Four pages, served as static files with `Cache-Control: no-cache`: Feed (`/`), Job (`/job?id=`), Settings,
Health.

- **Feed** (`feed.js`, `feed.css`): `GET /api/feed` returns the whole shown feed once; `GET /api/changes` is
  polled every 20 seconds. **All filtering and counting happen in the browser.** Filters: search, role,
  location (states and cities read from location text by `places.js`), arrangement, posted within, level (from
  title words), experience, group, company, job type, source system, what was sent to Zytheq, visa and flags,
  new only. They are remembered through `/api/ui-state`. **Export** (`export.js`) turns the filtered jobs into CSV, text or JSON with chosen fields.
  **Select** puts a tick box on every row and a bar at the bottom (Send to Zytheq, Export).
- **Job**: the facts with the quoted sentence behind each, and "why you are seeing this". A "Send to Zytheq"
  button, and who the job was already sent for.
- **Settings**: roles and phrases, experience, job types, toggles, the AI's title verdicts.
- **Health**: companies working and blocked, first-look progress, the last 24 hours of checks, AI models,
  a company table.

Conventions: the Content-Security-Policy is `default-src 'self'; img-src 'self' data:`, so no inline scripts
or styles (setting `element.style.x` from JavaScript is fine). All third-party text goes in through
`textContent` (the `el()` helper in `common.js`); links only through `safeUrl`. Fonts are bundled (Geist, Geist
Mono, Instrument Serif). Look: dark by default with a light and a system option, an ember gradient accent, a
floating glass header, a hero with a countdown ring, company monogram tiles.

## 12a. Zytheq (sending chosen jobs out)

Zytheq is the owner's own job-application helper (a Chrome extension with an inbox endpoint; another chat
builds it). `docs/ZYTHEQ-REPLY.md` is the portal's side of that conversation: the exact request body, the
retry rules and the open points.

- The owner ticks rows in the feed (or uses the button on a Job page), picks one or more people in the send
  window, and presses Send. The browser calls `POST /api/zytheq/send`; it never sees the inbox address.
- `pipeline/zytheq.py`: `queue_jobs()` builds the request body at that moment and writes one row per job and
  person to the table `zytheq_outbox`. `ZytheqWorker`, an asyncio task of its own (started and stopped with the
  AI workers), posts the rows one at a time with its own `httpx` client. It is not part of the fetch cycle and
  does not use `PoliteFetcher`.
- The address comes from `.env` (`ZYTHEQ_INBOX_URL`). Without it the worker does not exist and the send window
  explains the setup. `logging_setup` redacts the address and the key inside it.
- The id sent is `<system>:<board id>:<source job id>`. A job chosen before its description was read is held
  up to 40 minutes. A job already waiting or sent for a person is not queued again.
- `zytheq.js` (feed and Job page): the send window, the outbox window, the marks on rows.

## 13. Web API (all under `/api`, JSON, local only)

| Method and path | What |
|---|---|
| `GET /feed` | the whole shown feed plus run info (ETag) |
| `GET /changes?since=&count=` | cheap poll: changed rows and current keys |
| `GET /job/{id}` | one job with facts, evidence and members |
| `POST /descriptions` `{ids}` | stored description text for up to 500 job ids (for Export) |
| `GET /status?since=` | header pill: running, next check, new count, verdict |
| `GET /settings`, `PUT /settings` | filter settings (the PUT re-decides stored jobs) |
| `GET /titles?q=&role=&limit=&offset=`, `PUT /titles` `{core, role}` | AI title verdicts and the owner's corrections |
| `GET /ui-state`, `PUT /ui-state` | saved feed filters and the last-visit marker |
| `GET /health` | everything the Health page shows |
| `POST /run-now` | start a check now |
| `POST /health/retest-ai/{entry}` | re-test one AI model |
| `GET /zytheq/state` | Zytheq set up or not, what is wrong, outbox counts, limits |
| `GET /zytheq/candidates?refresh=` | the people a job can be sent for (read from the inbox, kept 5 minutes) |
| `POST /zytheq/send` `{job_ids, candidates, force}` | queue chosen jobs for chosen people (writes the outbox, wakes the worker) |
| `GET /zytheq/sent?job=` | the marks on feed rows: job, person, state (ETag) |
| `GET /zytheq/outbox` | failed, waiting and the latest sent rows |
| `POST /zytheq/retry` `{ids}` | failed rows back to waiting, and try everything waiting now |

Requests that change something are refused unless they come from the local origin.

## 14. Database tables

`companies` (registry row, status `working|blocked|unsupported|needs_review`, state, baseline, validators,
failure counters, cool-off), `seen_jobs`, `jobs` (description stored compressed; dropped when a job is hidden or
closed), `detection_evidence`, `ai_cache`, `ai_chain_state`, `title_verdicts`, `title_pending`, `runs` (one row
per cycle with counts and notes), `settings` (filter settings and internal queues), `ui_state`,
`zytheq_outbox` (one row per chosen job and person: the stored request body, state `waiting|sent|failed`,
tries, what the inbox answered).
Access goes through `store/repo.py`; each public method is one transaction.

## 15. Running it on Windows

`install.bat` (installs through `uv`, sets a start-at-login shortcut), `start.bat` (starts hidden, opens the
dashboard), `stop.bat` (asks for a clean stop through `data/stop.request`), `update.bat` (git pull, sync,
restart), `autostart-off.bat`. Log: `data/logs/jobportal.log` (rotating, 25 MB at most, keys redacted).
`reports/coverage.csv` is rewritten every cycle with one line per company. Those two files are what to ask the
owner for when something looks wrong.

## 16. State of things on 2026-12-09

**Nothing has ever been run in the development environment.** The owner started it on his PC on 2026-12-08;
his log and coverage file from the first day showed real bugs, fixed in commit `1b46da9` and **not yet
confirmed**:

- backfill requests were announced every check but never saved (about 48 matching jobs never screened);
- fourteen very large boards could never finish their first look and were read in full every check, so every
  check ran to the time limit;
- 42 of 74 Workday companies were refused with "too many requests" (dozens of tenants asked at once); all
  Workday hosts now share one lane;
- two jobs were closed and reopened every check; one odd Workday posting failed a whole list;
- the Health chart turned red for a single failed company.

Known limits that remain:

- Nine Eightfold sites refuse his PC (HTTP 403) and stay blocked, by his rule.
- About fifteen Phenom sites (CVS, TJX, Humana, Lowe's and others) give no readable description; their jobs
  show without facts.
- Request volume: by design about 120,000 requests a day to Greenhouse and 80,000 to Ashby from one home
  address, mostly "not modified" answers. He was offered halving the directory traffic and has not decided.
- Paged readers cannot resume; they stop at a page cap on very large boards.
- Company names for Ashby and Lever directory boards are built from the board id and can look odd.
- The location and level filters in the feed read free text and will misplace some jobs.
- AI title verdicts are kept for ever, even after role phrases change.
- The app starts at Windows sign-in only, not at boot.

Ideas he has seen and not asked for yet: a "best first" feed order, a view of what was hidden and why, marking
reposts and hiding "talent community" postings, level choices in Settings, a banner when the AI key is missing,
a weekly re-check of boards that went quiet, starting at boot. He also asked whether the feed could be put on
Vercel while the work stays on his PC; the answer was yes (the PC would upload the feed after each check) and
he dropped it for now.

## 17. Working on it

- A new feed filter or anything visual: `web/static/feed.js` and friends. The feed row fields are `FeedRow` in
  `store/repo.py`.
- A new hiring system: a file in `adapters/` with `@register`, then rows in `companies.csv`.
- A schema change: a new numbered file in `store/migrations/`.
- A change to what is shown: `pipeline/decision.py`, and keep `apply_settings_change`, the background
  description step and the AI worker consistent (they all decide again later, through
  `company_check.effective_baseline`).
- Keep `README.md` in step with anything the owner can see or change, and note real findings in `PLAN.md`
  section 0.
- Commit, push to `claude/happy-euler-isokb8`, tell him plainly what changed and that it was not run.
