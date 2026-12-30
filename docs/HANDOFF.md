# Job portal: the complete handover

This file describes the whole project for someone who has never seen it: a new Claude chat, or a person. It replaces reading the
code file by file. Updated on 2026-12-30 from the code as it stood after pull request 10 (Workday waits out a pause).

## How to use this file

- Read **Part 0**. It is enough for most jobs, and it says which part and which function to open for the rest.
- Before touching a subsystem, read its part (4 to 20). Search this file for a function name to find where it is explained.
- **Part 21** is for diagnosing a problem from his log. **Parts 22 and 23** are history, his decisions, known limits. **Part 24** has recipes.
- Do not read `PLAN.md`, `docs/UI_PLAN.md` or `docs/UI-UX-HANDOFF.md`: what still matters from them is in here.

## Contents

| Part | Subject |
|---|---|
| 0 | **Start here**: rules, state, architecture, every file, where to go for what, traps |
| 1 | The owner, his rules, and how to work with him |
| 2 | The product in five minutes |
| 3 | Repository, branch and delivery |
| 4 | The process: start, the loop, stop |
| 5 | Configuration and files on disk |
| 6 | The 15-minute cycle |
| 7 | One company check and the "new only" logic |
| 8 | The background step |
| 9 | Fetching: the polite client |
| 10 | Adapters: one per hiring system |
| 11 | The company list: loader, detection, tools, source lists |
| 12 | Titles and roles |
| 13 | Locations |
| 14 | Reading descriptions with rules |
| 15 | The show-or-hide decision |
| 16 | AI: the model chain, the description worker, the title worker |
| 17 | The store: tables and repository |
| 18 | The web layer: every API route |
| 19 | The dashboard: pages, scripts, styles |
| 20 | Zytheq: sending chosen jobs out |
| 21 | Running on Windows, logs, reports, diagnosing |
| 22 | History |
| 23 | Known problems, limits and ideas not built |
| 24 | Changing things: recipes and allowed checks |
| A | Constants in one table |
| B | Keys in the `settings` and `ui_state` tables |
| C | Words used in this project |

---

# Part 0. Start here: enough for most jobs

**For a new Claude chat.** Read this part, then only the part it sends you to. Do not read the code file by file, do not
read the other documents, do not explore the repository. Open a source file only when you are about to change it, and then
only the functions named here. That is the whole point of this file: it saves the owner's tokens.

Two exceptions. If `git log --oneline -5` shows commits newer than the one that last changed this file, look at what those
commits changed. And where this file and the code disagree, the code wins.

## 0.1 The project in ten lines

A personal job portal on the owner's Windows PC. Every 15 minutes it reads the career pages of about 4,300 companies,
finds postings that are **new since it first looked at that company**, keeps those that pass his filters (five roles, US only,
years of experience, job type, clearance, citizenship, visa), and shows them at `http://127.0.0.1:8765`. He ticks jobs in the
feed and sends them to **Zytheq**, his other project, which helps candidates apply; a filter saved for a candidate can do that by
itself (20.8). He uses it for **mass applying**: volume and
speed matter to him more than detail about a single job. Python 3.11+, FastAPI, SQLite, plain HTML / CSS / JavaScript, no build
step. About 19,400 lines of Python and 7,900 of JavaScript. A free Groq key adds AI for what the rules cannot settle.

## 0.2 Where things stand (2026-12-30)

Everything is merged into `claude/happy-euler-isokb8`, the branch his PC updates from. No pull request is open and nothing is half done.

**Built on 2026-12-28.** His coverage file of 2026-12-30 confirmed a good part of the finding side (22.10): the new readers, the finder, the
slower Workday, no more checkout jobs. Experience and Auto-send are still unconfirmed.

| What | Pull request | Details |
|---|---|---|
| Finding: 305 more companies on, the source finder, a slower Workday, fewer titles for the AI, no shop checkout jobs | 3 | 22.6, 11.9 |
| Ten new readers (Amazon, Rippling, Gem, ...), five corrected ones, turns by matching jobs, "Posted to found" on Health | 4 | 22.7, 10 |
| Applied Materials, Micron, Northrop Grumman and Qualcomm read from their own Workday sites (Qualcomm back since, 22.10) | 5 | 22.4 |
| The company file filled in: 1,234 websites, 202 more companies on (153 large ones) | 6 | 22.8 |
| Years of experience that were missed; stored jobs are read once more | 7 | 22.9, 14 |
| Auto-send: a saved filter per candidate, new matches go to that candidate's Zytheq inbox | 8 | 20.8 |

**What comes next.** The log (`data\logs\jobportal.log`) was asked for on 2026-12-30. Look in it, in this order:

1. A traceback, or `startup_error.log`: nothing was run before release.
2. `experience: N stored descriptions read again, ...`, and no `reading the experience of job` errors.
3. iCIMS: when the `ConnectError` began, and what the sites answered before (22.10).
4. Workday first looks after pull request 10: 122 companies wait for theirs. `N Workday checks put off` should be rare now.
5. `finder:` lines: why most looks end with nothing usable.
6. `zytheq: N new jobs queued automatically (saved filter N)`, once he has turned one on.

**Open since earlier.** The dashboard redesign (merged 2026-12-14) and his second round of edits to it: he has not said how it looks. A
screenshot of 2026-12-28 showed the feed with its tinted rows working.

## 0.3 His rules, short (full text in 1.2)

1. **No testing, no running.** Allowed: `python -m compileall -q src/jobportal tools`, `node --check <file>`,
   `ruff check --select F`, reading. When asked to hand something over, hand it over: "no test, just hand me".
2. **No agents, no workflows.** One chat, quick. (Lifted once, for filling the company file: 22.8. The rule stands again.)
3. **Decide yourself.** No option lists, no rounds of questions. Do it, push it, say what changed in short plain sentences, say what
   he must do (usually: run `update.bat`), say that nothing was run.
4. **Keys only in `.env`**: `GROQ_API_KEY`, `ZYTHEQ_INBOX_URL`, `LOGO_DEV_KEY`. Never ask for one in chat, never log or commit one.
5. **Sources**: only companies' own career sites or the hiring system behind them. No LinkedIn, Indeed, job boards, staffing sites.
   Honest User-Agent, robots.txt, a pace per site. No logins, CAPTCHA solving, proxies or any way around a block.
6. **$0, local, one user.** No hosting, no paid service.
7. **The dashboard must look designed.** Use the tokens and components of `style.css` (19.11). His taste is in 22.5.
8. **The repository is public.** Nothing personal about him or anyone in files or commit messages. Mock data uses invented people.
9. **Do not add what he did not ask for.** He has turned down more feed filters and more AI features.

## 0.4 Architecture

```
 config/companies.csv      config/app.yaml      .env (keys)      config/ai_chain.yaml
          |                       |                  |                    |
          v                       v                  v                    v
+--------------------- one Python process, one asyncio loop (main.py) -----------------------+
|                                                                                            |
|  Scheduler --every 15 min--> run_cycle (pipeline/cycle.py)                                 |
|                                |  plan_queue: who is due, whose turn it is                 |
|                                v                                                           |
|     check_company (company_check.py), 64 at a time                                         |
|        list    adapters/<system>.py  -> PoliteFetcher (fetch/) -> company site             |
|        new?    seen_jobs: an id never recorded before                                      |
|        title   titles.py  --no phrase matches--> title_pending                             |
|        place   locations.py                                                                |
|        read    classify/rules.py -> Facts (unsure fields -> AI)                            |
|        decide  decision.py -> shown / hidden + reasons + labels                            |
|        store   store/repo.py -> data/jobportal.db (SQLite, WAL)                            |
|                                |  time left: background.py (details, sweeps, re-checks)    |
|                                v                                                           |
|  Workers, each its own task:                                                               |
|     AIWorker (unsure facts)   TitleWorker (titles)   LogoWorker   SourceFinder (finder.py) |
|     ZytheqWorker (outbox; about once a minute the saved filters, autosend.py)              |
|                                                                                            |
|  Web server (web/app.py, FastAPI, 127.0.0.1 only) --/api/*--> the browser                  |
+--------------------------------------------------------------------------------------------+
          Browser: index / job / settings / health .html + common.js + one script per page
          The feed is loaded once and filtered, counted and sorted entirely in the browser.
```

Four facts that explain most of the behaviour:

- **New** means "this job id was never recorded for this company". A company's first reading (the first look, or baseline) is
  recorded silently, except postings from the last `first_look_days` (2) days.
- **`decide()` is the only judge.** Rules and AI only fill in facts. Settings changes re-run `decide()` on stored facts, so the feed
  changes at once without fetching anything.
- **An unsure field is better than a wrong one.** The AI is asked only about unsure fields and must quote the posting.
- **NEW in the feed** is something else: first seen after his last visit (`visitSince`).

## 0.5 Every source file, one line each

Paths are under `src/jobportal/`. The number is the part of this file that covers it.

| File | What it does | Part |
|---|---|---|
| `main.py`, `__main__.py` | commands `run`, `migrate`, `coverage`; start, single-instance guard, stop | 4 |
| `config.py` | reads `app.yaml` and `.env`; date logic of `show_posted_since` | 5 |
| `models.py`, `errors.py` | shared data types; exceptions the pipeline maps to a company status | 7, 9 |
| `logging_setup.py` | rotating log; replaces keys with `[redacted]` | 21.2 |
| `fetch/client.py` | `PoliteFetcher`: robots.txt, lanes, retries, block detection | 9 |
| `fetch/limiter.py`, `robots.py`, `challenge.py`, `types.py`, `fake.py` | pace per host; robots parser; "is this a bot check?"; the interface; a stand-in for tests | 9 |
| `adapters/base.py`, `_common.py`, `_simple.py` | the adapter contract; helpers; the base of the one-document readers | 10 |
| `adapters/` `greenhouse` `ashby` `lever` `workday` `phenom` `oracle` `successfactors` `eightfold` `icims` `smartrecruiters` `taleo` `jobvite` `workable` `amazon` `rippling` `gem` `bamboohr` `pinpoint` `recruitee` `breezy` `teamtailor` `jazzhr` `paylocity` `generic` | one reader per hiring system | 10 |
| `registry/loader.py` | reads `companies.csv` into the database; keeps the last good copy | 11 |
| `registry/detect.py`, `merge.py`, `names.py`, `evidence.py` | finds a company's hiring system; merges the raw lists (used by the tools) | 11 |
| `pipeline/scheduler.py` | the 15-minute clock; survives sleep | 4.3 |
| `pipeline/cycle.py` | `run_cycle`, `plan_queue`, `apply_settings_change`, `AppRuntime` (creates everything) | 6 |
| `pipeline/company_check.py` | one company, one check; the "new only" logic; screening | 7 |
| `pipeline/background.py` | what runs with the time left: details, first looks, sweeps, re-checks, purge | 8 |
| `pipeline/titles.py`, `settings_model.py` | title matching; his settings and their defaults | 12 |
| `pipeline/locations.py`, `locations_data.py` | US or not | 13 |
| `pipeline/decision.py`, `grouping.py` | show or hide; one row for the same job in several places | 15, 7.11 |
| `pipeline/ai_worker.py`, `title_worker.py` | the two AI jobs | 16 |
| `pipeline/zytheq.py` | the outbox and its delivery | 20 |
| `pipeline/autosend.py`, `feed_filter.py` | saved filters per candidate, sent by themselves; the feed's filter rules in Python | 20.8 |
| `pipeline/logos.py` | fetches company logos once per company | 18.8 |
| `pipeline/finder.py` | looks for the career sites of companies without a source, or with a dead one | 11.9 |
| `pipeline/reports.py` | `coverage.csv` | 21.3 |
| `classify/rules.py`, `patterns.py`, `facts.py` | reads descriptions with fixed patterns | 14 |
| `classify/ai.py`, `ai_prompt.py`, `ai_validate.py`, `excerpt.py`, `title_ai.py` | the model chain, prompt, answer check, excerpt, title prompt | 16 |
| `store/db.py`, `repo.py`, `queries.py`, `migrations/` | SQLite; **all** SQL lives here | 17 |
| `web/app.py`, `deps.py`, `wiring.py`, `schemas.py` | the web app, its security headers, what it gets from the rest | 18 |
| `web/routes_feed.py` `routes_settings.py` `routes_health.py` `routes_zytheq.py` `routes_logos.py` `routes_pages.py` | the API and the four pages | 18 |
| `web/static/` | the dashboard | 19 |

## 0.6 He asks for something: where to go

| He says | Open | Part |
|---|---|---|
| the look of a feed row | `feed.js` `makeRow`, `buildHead`, `feedSkeleton`; `feed.css` "the list card" | 19.4 |
| row colours | `--tint-<role>` and `--tint-<role>-h` in `style.css`, **three** blocks: dark, light, system-light | 19.11 |
| bigger or smaller everything | recipe "Changing the scale" | 24.2 |
| the bar above the list, filters, chips | `feed.js` `buildBar`, `buildRail`, `buildActiveRow` | 19.4 |
| the job page | `job.js` `render` and the section function by name; `job.css` | 19.8 |
| Settings, Health | `settings.js` `build`; `health.js` `render...`; their css | 19.9, 19.10 |
| top bar, theme, status pill, toasts, any shared piece | `common.js`; the same header block in all four HTML files | 19.3 |
| logos | `pipeline/logos.py`, `JobsApp.monogram` | 18.8 |
| Export, Send, Outbox | `export.js`; `zytheq.js`; delivery in `pipeline/zytheq.py` | 19.6, 20 |
| Auto-send | `autosend.js`; `pipeline/autosend.py` | 20.8 |
| experience missing or wrong | `rules.py` `_apply_years`, `_years_context`; `YEARS_...` in `patterns.py`; then raise `EXPERIENCE_VERSION` | 14, 12.2 |
| a company is off, blank, or has a wrong address | its row in `companies.csv`; the finder | 11, 22.8 |
| "this job should (not) show" | `decision.py`; then rules, titles or locations | 15, then 14, 12, 13 |
| "a job is missing", "company shows nothing" | the symptom table | 21.5 |
| "checks are slow", "blocked" | ask for the log and `coverage.csv` | 21.4, 6.3 |
| more AI, a second key | he decided against it (22.4); Groq counts per account, so a second key adds nothing | 16.2 |
| a demo zip to look at | recipe "A demo without the app" | 24.2 |

## 0.7 Traps that have already cost time

1. **The branch.** Only `claude/happy-euler-isokb8` reaches his PC. A new session usually gets a branch of its own: merge it (3.2).
2. **Two names for one thing.** The dashboard says "check", the code says "cycle" and "run". "Workplace" on screen is `workplace` in
   code; "Applicant system" is `ats`; "Company list" is `group`; "Sent status" is `zy`; "Outbox" is Zytheq's.
3. **The Content-Security-Policy** forbids inline scripts, `style="..."` and `onclick="..."`. `element.style.x = ...` from a script is fine.
   `el()` silently ignores `style`, `innerHTML` and `outerHTML`.
4. **The css is already scaled by 1.12.** Write new sizes as they should appear; never run a scale over the files again.
5. **Two breakpoints live in both css and JavaScript**: 1231 px (filter drawer) in `feed.css` and in `narrowQuery` in `feed.js`.
6. **`icon(name, {size})` multiplies by `UI_SCALE`.** `size: 16` draws 18 px.
7. **Container queries, not the window, drop feed columns.** The card is narrower while the filter panel is open.
8. **`decide()` has four callers** (6.4). Change its inputs and all four must agree.
9. **The text of run notes is matched in `common.js` `runNotes`.** Reword one in `cycle.py` and the other must follow.
10. **Never edit an old migration**; add a new numbered file. His database has applied the old ones.
11. **Do not touch** `companies.csv`, `app.yaml` or `ai_chain.yaml` without need: his own edits there block `update.bat` (3.3).
12. **Old files in the browser.** When he says a change is not there, first ask whether he is looking at the right thing: once it was an
    old demo still running on the same port.
13. **The feed's filter rules exist twice**: in the browser (`feed.js`, `places.js`) and in `pipeline/feed_filter.py` for automatic sending.
    Change both, or a saved filter sends other jobs than the feed shows (20.8).
14. **Better rules do not reach stored jobs by themselves.** Raise `RULES_VERSION` (titles, places, the decision) or `EXPERIENCE_VERSION`
    (years) so that they are looked at again (12.2).
15. **What the rules cannot place must be marked unsure**, never stored as "not stated": the AI only sees unsure fields (22.9).

## 0.8 Finishing a job

1. `node --check` each changed script, or `compileall` and `ruff check --select F` for Python.
2. Update `README.md` if he can see or set something new, and **this file** if anything described here changed.
3. Commit: a plain sentence as the subject, the why in the body, the session's attribution lines at the end.
4. Pull request into `claude/happy-euler-isokb8`, then **merge it yourself**; he said "always merge" (3.2).
5. Tell him, short: what changed, what to do, nothing was run.

---

# Part 1. The owner, his rules, and how to work with him

## 1.1 Who he is

One person. He is not a programmer and is comfortable with technology. He runs the app on his own Windows 11 PC; jobs are
only found while it runs there. He writes short, casual messages, often with typing mistakes. Read them for what he
means. Two examples from this project: "ss" is screenshots, and "the extension" can mean this job portal even
though it is not a browser extension (his other project, Zytheq, is one).

What he uses it for: **mass applying**. He filters, ticks many jobs, sends them to Zytheq. He also wants the product to look right to
companies that apply on behalf of candidates, because he may sell it to them. Speed, volume and a professional look count; deeper
information about one job does not.

He wants speed and results. He does not want a list of options or a round of questions. Decide, do the work,
push, and tell him in a few plain sentences what changed and what he has to do.

## 1.2 Rules he set (all still in force)

These are his words where they are quoted.

1. **Budget $0. Everything runs on his PC. One user.** No hosting, no paid service, no accounts.
   One exception he decided himself: jobs he ticks in the feed are sent to his own Zytheq inbox (Part 20), and since
   2026-12-28 also new jobs that match a filter he saved for a person and turned on (20.8). Nothing else is sent by itself.
2. **Sources.** Only each company's own career site, or the hiring system (ATS) behind it.
   "Do not use LinkedIn, Indeed, or any job board or staffing site."
3. **Polite fetching.** An honest User-Agent, a pace per site, robots.txt respected, logged out.
   "No logins, no CAPTCHA solving, no proxy rotation or any other way around a block. If a site blocks us, mark
   it blocked and move on." A blocked site is retried quietly once a day and nothing more.
4. **Keys.** "Keys live in a .env file and are never logged or committed." Never ask him to paste a key in chat.
   The Zytheq inbox address (`ZYTHEQ_INBOX_URL`) carries its key inside the address and is treated as a key:
   only in `.env`, never in chat, logs, git, the database or the browser.
5. **No testing.** "dont do any testing at any point, onc everything is done ill test by my own."
   Do not start the app, do not run the test suite, do not import or execute project code, in any language.
   He tests on his PC and sends back the log. Part 24 lists the checks that are allowed (syntax only).
   Say plainly in every hand-over that nothing was run. On 2026-12-13, when a chat was clicking through a demo to
   check it, he stopped it: no test, just hand it over. The one exception is when **he asks for pictures** ("show me
   ui ss"): then the pages may be opened in the session's own browser with invented data (recipe in 24.2), without
   starting the app.
6. **No review loops.** "leave review verify and fix to me, when desing is done just push ill updat and check."
7. **No agents.** "no workflow ,you create no agnts be fast", and later "dont run agents tho". Do the work
   yourself in one chat. If the session shows a reminder that multi-agent mode ("ultracode", workflows) is on,
   his instruction still stands. He lifted it once, on 2026-12-28 and in his own words, for filling the company file (22.8). Such a
   permission covers that one task.
8. **The dashboard must look designed.** He rejected the first version as "AI slop", then accepted a dark glowing look, then replaced
   that on 2026-12-13 with a calm work surface (Part 19.11). New screens must use its tokens and components, not invent a look.
9. **Privacy.** His email address is private and must not be sent to any outside service. The folder path of
   the app on his PC contains his user name and is left out of every document. His Zytheq screenshots showed a
   real candidate's name, email, phone, city and visa status: none of that may be copied into a document, a
   commit or a reply. Mock screens use invented people.

## 1.3 How the work goes

1. He describes a problem or a wish, often with a screenshot, sometimes with `data\logs\jobportal.log` and
   `reports\coverage.csv` from his PC.
2. The chat changes the code, runs the allowed syntax checks, updates `README.md` when something he can see or
   set has changed, commits and pushes.
3. He double-clicks `update.bat` on his PC (stop, `git pull`, libraries, database, start) and looks.
4. If something is wrong he sends the log again.

Because nothing is ever run before he sees it, write defensively: read the code paths you touch from end to end,
keep changes small, and never assume a function behaves the way its name suggests without opening it.

## 1.4 How to write to him

- Plain words, short sentences, no programming terms where an ordinary word does the job.
- Start with what changed for him. Then what he must do: usually "run update.bat"; say so when `.env` or
  `config\app.yaml` needs an edit or a restart.
- Say that nothing was run.
- If something he reported cannot be explained from what he sent, name the one file or picture you need.
- When he says he wants nothing more, stop. Do not add features he did not ask for.
- His edits often come as a screenshot with red marks and numbers. Answer each number. "Be smart" means: apply the idea to the similar
  places too (he pointed at one page's empty margins and meant all pages).

## 1.5 What the session itself enforces

In the cloud sessions this project was built in, an automatic permission check refuses commands that run
project code. It refused a Python smoke test, a `node -e` run of one of the dashboard scripts, and a call to the
multi-agent workflow tool. It allowed: `python -m compileall`, `node --check`, `ruff check --select F`, reading
source text with Python's `ast` module, counting rows of a CSV, and rendering a static design mock to pictures
with the pre-installed browser. On 2026-12-13 it also allowed opening the static pages with invented answers in place of the API. Workflows of agents ran on 2026-12-28, because he had asked for them. Treat a refusal as his rule being applied, not as an obstacle to
route around.

---

# Part 2. The product in five minutes

**What it is.** A personal job portal. Every 15 minutes it reads the job boards of about 4,300 companies and
shows, in a web page that only his PC can open (`http://127.0.0.1:8765`), the postings that are **new since the
app first looked at each company** and that pass his filters: five roles, United States only, an experience
range, job types, and rules about clearance, citizenship and visa sponsorship.

**How a job gets into the feed.**

1. `config/companies.csv` lists the companies. Each row says which hiring system the company uses
   (`ats_type`, for example `greenhouse`) and the company's id in that system (`ats_id`).
2. One **adapter** per hiring system knows how to read that system's public job list (Part 10).
   All network traffic goes through one polite client (Part 9).
3. The first time a company is read, everything on its board is recorded silently (the **first look**, also
   called the baseline). From then on a job id that was never recorded is **new** (Part 7).
4. A new job is screened: its **title** must match one of his roles (Part 12), its **location** must not be
   clearly outside the US (Part 13). Only then is its description fetched and read by fixed **rules** (Part 14)
   that extract years of experience, sponsorship, citizenship, clearance, job type and workplace.
5. A pure function decides **show or hide** and attaches labels (Part 15). The job is stored either way, so a
   later change of settings takes effect at once without fetching again.
6. Where the rules were unsure and the job would be shown, a free **AI model** (Groq) reads a short excerpt in
   the background and fills in only the unsure fields. Titles that match no phrase are also sorted by the AI,
   once per distinct title (Part 16). With no key the app runs on rules alone.
7. The **dashboard** loads the whole feed once and filters it in the browser (Part 19).

**What runs.** One Python process, one asyncio loop: a scheduler, the fetch cycle, five background workers (AI
descriptions, AI titles, Zytheq sending with the saved filters, company logos, the source finder) and the web server. Data is one SQLite file. There is no build step, no
Docker, no framework in the browser.

**The four pages.** Feed (`/`), Job (`/job?id=`), Settings (`/settings`), Health (`/health`).

**Numbers on 2026-12-28.** `config/companies.csv` has 6,861 rows; 4,342 are switched on and have a source;
2,519 are switched off (no source found, or left out on purpose), 605 of them without a website. Switched on by system: Ashby 1,814,
Greenhouse 1,800, Workday 261, Lever 180, Phenom 61, SuccessFactors 59, Oracle 51, iCIMS 30, Eightfold 21, SmartRecruiters 17,
Gem 11, Rippling and Workable 7 each, generic 6, Taleo 5, JazzHR 3, Pinpoint and Teamtailor 2 each, Amazon, Jobvite, Paylocity,
Breezy and Recruitee 1 each. Of the 687 rows of the Fortune 500 and S&P 500, 527 are on. Of the 4,342, 2,989 are known only from
public directories or by name (group `community`); the other 1,353 come from his own lists. The finder (11.9) adds to this in the database only. About 19,400 lines of Python and 7,900
lines of JavaScript.

**State.** It has been running on his PC since 2026-12-08. Nothing has ever been run anywhere else. His second log (2026-12-28)
confirmed most fixes of the first day (23.1). Sending to Zytheq by hand works; he said so on 2026-12-09. What was built on 2026-12-28 is
unconfirmed (0.2).

---

# Part 3. Repository, branch and delivery

## 3.1 Where the code is

GitHub repository `zythos-god-complex/jobportal`. The branch that counts is `claude/happy-euler-isokb8`,
which is also the default branch. Sessions leave branches of their own (`claude/confident-lovelace-jnfu3v`); once merged they do not
matter. Pull request 1 was the dashboard redesign (2026-12-14), 2 to 8 the work of 2026-12-28 (0.2).

**The repository is public.** Treat every commit as published: no key, no address with a key, no personal
detail of his or of anyone else, in any file or commit message.

His PC has a clone of that branch. `update.bat` runs `git pull --ff-only` there, so **only commits on
`claude/happy-euler-isokb8` reach his PC**.

## 3.2 The branch trap for a new chat

A new cloud session is usually told by its environment to work on a branch of its own (a new `claude/...` name)
and to open a draft pull request. If it does that, `update.bat` on his PC will bring nothing, and he will
report that "nothing changed".

**What to do: always merge.** On 2026-12-28 he said "always merge". So push to the session's branch, open a pull request into
`claude/happy-euler-isokb8`, and when the work is finished mark it ready and merge it yourself, without asking. Then tell him to run
`update.bat`. This covers the work he asked for in that chat, not other people's pull requests, and not a merge with conflicts or
failing checks: solve those first. If the session refuses to merge, tell him to press **Ready for review** and **Merge** on GitHub.

More than one chat may work on this repository. Before you start, `git fetch` the branch and look at its last commits; on 2026-12-13 one
chat added the logos while another was rebuilding the dashboard, and the two had to be merged by hand. After a merge, start the next
piece of work from the fresh `claude/happy-euler-isokb8`.

Do not tell him to change the branch on his PC; that is harder for him than either of the above.

## 3.3 What `update.bat` can trip over

`git pull --ff-only` refuses to continue when a tracked file was edited on his PC **and** the incoming commits
change the same file. Nothing is overwritten; the update stops and the old version keeps running.

Tracked files he may have edited:

- `config/companies.csv` (he can add or switch off companies in Excel),
- `config/app.yaml` (`show_posted_since`, `first_look_days`, `port`),
- `config/ai_chain.yaml`.

So do not change those three files in a commit unless the task needs it, and when it does, tell him in advance
that his own edits to that file will block the update and how to keep them (copy the file away, run
`git checkout -- <file>`, update, put his edits back).

Not tracked, and therefore never touched by an update: `.env`, everything in `data/` (database, logs, pid file),
everything in `reports/`.

One more thing to know: on his first day the app's folder was a **ZIP download** of the branch from GitHub,
not a clone (his first log shows the folder name GitHub gives a ZIP). `git pull` cannot update such a folder.
He has received every later version, so he either cloned it afterwards or downloads it again each time; this
chat never learned which. If he reports that `update.bat` fails at "Getting the latest version" although he
edited nothing, that is the first thing to ask about. The fix is a `git clone` of the repository and moving
`.env` and the `data` folder across.

## 3.4 Layout

```
CLAUDE.md               read by Claude Code at the start of a session: his rules in short, and a pointer to this file
README.md               what the owner reads: install, start, settings, what each page means
PLAN.md                 the original plan; section 0 is the real build status and the first-day findings
docs/HANDOFF.md         this file
docs/UI-UX-HANDOFF.md   the plan the current dashboard was built from; superseded in places by his edits (Part 19 is what exists)
docs/UI_PLAN.md         the older plan, superseded
docs/ZYTHEQ-REPLY.md    the portal's side of the conversation with the chat that builds Zytheq
docs/zytheq-ui/         a UI plan, stylesheet and reference screens made FOR Zytheq (not used by this app)
config/app.yaml         port, cycle length, show_posted_since, first_look_days, AI title token cap
config/ai_chain.yaml    the ordered list of AI models
config/companies.csv    the company list the app reads
config/excluded_companies.csv          companies left out when the list was built, with the reason (not read by the app)
config/registry_manual_overrides.csv   hand-made detection results the registry tool applies (not read by the app)
data_src/               the raw company lists and the board directory, with README_*.md on where each came from
tools/build_registry.py builds companies.csv from data_src (merge, detect the hiring system, write, summary)
tools/add_boards.py     adds the directly known boards of data_src/boards_community.csv to companies.csv
install.bat start.bat stop.bat update.bat autostart-off.bat start_hidden.vbs scripts/autostart.ps1
pyproject.toml uv.lock .python-version .env.example .gitignore
src/jobportal/
  __main__.py main.py config.py models.py errors.py logging_setup.py
  fetch/      client.py (PoliteFetcher) limiter.py robots.py challenge.py types.py fake.py
  adapters/   __init__.py base.py _common.py and _simple.py and one file per hiring system (24)
  registry/   loader.py (reads companies.csv) detect.py merge.py names.py evidence.py
  pipeline/   scheduler.py cycle.py company_check.py background.py decision.py titles.py locations.py
              locations_data.py grouping.py settings_model.py ai_worker.py title_worker.py reports.py zytheq.py
              logos.py finder.py
  classify/   rules.py patterns.py facts.py excerpt.py ai.py ai_prompt.py ai_validate.py title_ai.py
  store/      db.py repo.py queries.py migrations/0001 ... 0007
  web/        app.py deps.py wiring.py schemas.py routes_feed.py routes_settings.py routes_health.py
              routes_zytheq.py routes_logos.py routes_pages.py static/
tests/                  early unit tests for the fetcher, adapters and filters. Never run. Probably stale.
data/  reports/         created at run time; ignored by git
```

Libraries (`pyproject.toml`): httpx, fastapi, uvicorn, pyyaml, beautifulsoup4, lxml, python-dotenv, tzdata,
brotli. Development group: pytest, pytest-asyncio, ruff. Python 3.11 or newer; his PC runs 3.13 through `uv`.

## 3.5 Commits

One commit per piece of work, a plain sentence as the subject, the body saying what changed and why in the
owner's terms. End the message with the attribution lines the session gives you. Never put a key, his email or
his PC's folder path in a commit, a document or code.

---

# Part 4. The process: start, the loop, stop

## 4.1 One process, one loop

`python -m jobportal` runs `src/jobportal/__main__.py`, which imports `jobportal.main` and calls `main()`.
An import failure is written to `data/logs/startup_error.log` (the app normally runs under `pythonw.exe`,
which has no console, so the error would otherwise vanish).

Commands (`main.build_parser`):

| Command | What |
|---|---|
| `run` (the default), optional `--no-browser` | start the app |
| `migrate` | create or upgrade the database, then exit (used by `install.bat` and `update.bat`) |
| `coverage` | print working / blocked / unsupported / needs_review counts per list and per system, then exit |

Everything lives in **one asyncio event loop**:

- the **scheduler** (`pipeline/scheduler.py`), which starts a fetch cycle every 15 minutes,
- the **fetch cycle** itself (`pipeline/cycle.py`), one at a time, guarded by the module-level `_RUN_LOCK`,
- four **workers**, each its own asyncio task: `AIWorker` (reads descriptions), `TitleWorker` (sorts titles),
  `ZytheqWorker` (delivers the outbox), `LogoWorker` (fetches company logos, 18.8),
- the **web server** (uvicorn serving a FastAPI app) on a socket that was bound before the loop started.

Route handlers written as plain `def` run in the web framework's worker threads. Everything they touch is
therefore thread-safe by construction: the `Repository` (Part 17), `Scheduler.request_run_now`, and the small
functions in `web/wiring.py` that hand work back to the loop with `call_soon_threadsafe` or
`run_coroutine_threadsafe`.

Database calls made by the cycle are synchronous and run on the loop thread. That is deliberate (one process,
one writer), and it means a long query briefly holds up the web server too.

## 4.2 Start (`main.cmd_run` and `main._serve`)

1. `load_config(root)`. The root is the folder in the environment variable `JOBPORTAL_HOME` if it is set,
   otherwise the repository folder. A configuration that cannot be read is reported to
   `data/logs/startup_error.log` and the process exits with code 2.
2. `setup_logging`: one rotating file `data/logs/jobportal.log` (5 files of 5 MB) plus the console. Every
   record passes `RedactFilter`, which replaces the values of the key variables (the names listed as `key_env`
   in `config/ai_chain.yaml`, plus `GROQ_API_KEY`, `ZYTHEQ_INBOX_URL` and `LOGO_DEV_KEY`), the key inside the Zytheq address,
   anything shaped like a Groq key (`gsk_...`) and bearer tokens with `[redacted]`.
3. `bind_listener(host, port)` binds `127.0.0.1:8765`. **This is the single-instance guard.** On Windows the
   socket is opened with `SO_EXCLUSIVEADDRUSE` so a second process cannot share the port. If the bind fails:
   when the address answers with this app's page (the text `data-page="feed"` is looked for) or the process in
   the pid file is alive, the second start just opens the dashboard and exits with 0; otherwise it reports that
   another program uses the port and exits with 2.
4. `asyncio.run(_serve(...))`:
   - Signal handlers for Ctrl+C, SIGTERM and (Windows) SIGBREAK set a stop event through
     `call_soon_threadsafe`. `loop.add_signal_handler` is not used because Windows lacks it.
   - A stale `data/stop.request` is removed and `data/jobportal.pid` is written.
   - `AppRuntime.create(cfg)` builds the long-lived objects: the `Repository` on `Database(cfg.db_path)` (this
     applies any migration not yet applied), the `PoliteFetcher`, the AI queue and worker (`build_ai`), the
     title worker, the Zytheq worker, the logo worker and the source finder. It also copies three run-time values onto the repository object,
     where every part of the pipeline reads them: `repo.show_posted_since`, `repo.first_look_window` and
     `repo.title_ai` (true while an AI chain exists). Stored title verdicts are loaded into memory with
     `set_title_verdicts`, so they keep working even without an AI key.
   - `runtime.startup()` closes runs that a crash left open (`mark_interrupted_runs`) and loads
     `companies.csv` (`RegistryLoader.reload`).
   - The `Scheduler` is created with `run_cycle(runtime)` as its job, `web.wiring.build_deps` builds what the
     web layer needs, and `web.app.create_app` builds the FastAPI app. uvicorn runs as `QuietServer`, a subclass
     that installs no signal handlers of its own (it would otherwise cut the app's own clean-up short), with
     `lifespan="off"`, HTTP/1.1 through `h11`, no websockets, no access log.
   - Tasks are started in this order: the web server, a watcher that looks for `data/stop.request` once a
     second, the workers (`runtime.start_ai_worker()` starts all of them despite its name), the
     scheduler. Unless `--no-browser` was given, the dashboard is opened in the default browser once the
     server answers.
5. The process then waits for the stop event.

## 4.3 The scheduler (`pipeline/scheduler.py`)

- Every 30 seconds (`TICK_SECONDS`) `_step` compares the wall clock with `next_run_at`. A PC that slept
  therefore notices at the first tick after waking, sees one overdue run, runs once, and does not replay the
  runs it missed.
- The **first cycle runs at start-up**.
- The next run is due one interval after the previous run **started**, so the rhythm stays at 15 minutes
  however long a cycle takes. When a run is due while the previous one is still going, that slot is skipped
  with a log line ("scheduled run skipped: the previous run is still in progress").
- `request_run_now(queue_if_running=False)` asks for a cycle as soon as possible and is safe from any thread.
  Normally it does nothing while a cycle is running. With `queue_if_running=True` (used after a settings change)
  a cycle starts right after the running one.
- `status()` returns `{"is_running", "next_run_at", "interval_minutes"}` for the dashboard.
- A clock that jumps backwards by more than two intervals reschedules instead of waiting.

## 4.4 Stop

`stop.bat` writes `data/stop.request`; the watcher sees it within a second. The order of shutdown:

1. the web server stops taking requests (up to 25 seconds, `SHUTDOWN_GRACE_S`),
2. the scheduler stops; a cycle in progress gets 20 seconds, then it is cancelled (the run row gets the note
   "cancelled"; companies not finished are simply checked again next time),
3. `runtime.aclose()`: the logo worker, the Zytheq worker, the title worker, the AI worker, the HTTP client, the database,
4. the socket is closed and the pid file removed.

If the process does not end within 30 seconds, `stop.bat` kills it. A killed process leaves a run row without
an end; the next start marks it interrupted.

---

# Part 5. Configuration and files on disk

## 5.1 `config/app.yaml` (read once at start; a change needs stop and start)

| Key | Default | Meaning |
|---|---|---|
| `host` | `127.0.0.1` | must be `127.0.0.1` or `localhost`; anything else is refused at start |
| `port` | 8765 | the dashboard's port; `start.bat` and `stop.bat` read it from this file with `findstr` |
| `cycle_minutes` | 15 | length of one cycle |
| `user_agent` | `JobPortalLocal/1.0 (personal single-user job reader; checks every 15 min)` | sent with every request; no contact address, by his choice |
| `max_concurrency` | 16 | requests in flight at once, over all hosts |
| `db_path` | `data/jobportal.db` | |
| `closed_job_retention_days` | 45 | closed jobs older than this are deleted |
| `show_posted_since` | a date, or empty | the one-time "show postings from this day on" (Part 7.6). The file in the repository says `"2026-12-08"`, which stopped working by itself on 2026-12-11 |
| `first_look_days` | 2 | a new company's postings from the last N days count as new (Part 7.5); 0 = off, at most 14 |
| `title_ai_tokens_per_day` | 150000 | daily cap for AI title sorting; 0 = no cap |

Accepted but not written in the file: `company_logos` (true or false, default true; Part 18.8), `find_sources` (true or false,
default true; Part 11.9), `companies_csv`, `ai_chain`, `reports_dir`, `logs_dir`, `company_tasks`
(companies checked at the same time, default `max_concurrency * 4` = 64), `soft_deadline_s` (600),
`hard_deadline_s` (780), `grace_s` (45). `load_config` insists on `0 < soft <= hard < cycle length`.

`config.py` also holds the date logic of the two "count as new" settings: `ShowSince` (the day and the start
of that day in the PC's local time, as UTC), `posted_on_or_after`, `active_show_since` (the setting is ignored
two days after its day, `SHOW_SINCE_GRACE_DAYS`), `DEFAULT_FIRST_LOOK_DAYS` and `MAX_FIRST_LOOK_DAYS`.

## 5.2 `.env` (not in git)

| Variable | Meaning |
|---|---|
| `GROQ_API_KEY` | the free AI key. Without it there is no AI chain and no AI worker; rules only |
| `LOGO_DEV_KEY` | optional: a Logo.dev **publishable** key (`pk_...`) for better company logos (Part 18.8) |
| `ZYTHEQ_INBOX_URL` | the whole Zytheq inbox address, key included. Must be `https` and contain `?key=`; otherwise the feature is off and the send window says what is wrong |

`load_env` reads `.env` and lets real environment variables win. The merged mapping lives in `AppConfig.env`,
which is excluded from `repr` so it cannot be logged by accident. `os.environ` is not modified.

## 5.3 `config/ai_chain.yaml`

```yaml
chain:
  - provider: groq
    model: openai/gpt-oss-120b
    key_env: GROQ_API_KEY
  - provider: groq
    model: openai/gpt-oss-20b
    key_env: GROQ_API_KEY
  - provider: groq
    model: qwen/qwen3.8-27b
    key_env: GROQ_API_KEY
providers:
  groq:
    base_url: https://api.groq.com/openai/v1
```

Entries are tried in order (Part 16). Groq counts its limits per organisation and per model, so a second key
from the same account adds nothing; more capacity comes from more models. Only the **name** of the key variable
is in this file.

## 5.4 `config/companies.csv`

Columns: `name, groups, website, careers_url, ats_type, ats_id, enabled, notes`. One row is one career source.
Only `name` is required. Part 11 describes how it is read and how it was built.

## 5.5 Files created at run time

| Path | What |
|---|---|
| `data/jobportal.db` (+ `-wal`, `-shm`) | the SQLite database |
| `data/jobportal.pid` | process id, for `stop.bat` |
| `data/stop.request` | written by `stop.bat` to ask for a clean stop |
| `data/logos/<company id>.<ext>`, `.none`, `logodev.flag` | company logos; markers for companies without one (Part 18.8) |
| `data/logs/jobportal.log` (+ `.1` to `.4`) | the log, 25 MB at most |
| `data/logs/startup_error.log` | errors from before logging exists |
| `reports/coverage.csv` | one line per company, rewritten at the end of every cycle (UTF-8 with BOM for Excel) |
| `reports/registry_evidence.csv` and others | written by `tools/build_registry.py` |

---

# Part 6. The 15-minute cycle (`pipeline/cycle.py`)

## 6.1 Entry

`run_cycle(app)` returns at once (with a log line) if `_RUN_LOCK` is held; otherwise `_run_locked`:

1. reads the previous run's `carried_over` list (company ids not reached last time),
2. inserts a row in `runs` (`kind = "cycle"`),
3. calls `_execute`,
4. in `finally`: fills the run row (duration, requests, "not modified" answers, companies checked, new jobs,
   matches, errors, `deadline_hit`, `carried_over`, `notes` joined with "; "), stores the setting
   `last_run_finished_at`, and logs one summary line:
   `cycle N done in S s: X companies, Y new jobs, Z shown, E errors, C carried over`.

`result.notes` is the place to look for what a cycle did. Notes that exist today:
`companies.csv not applied: ...`, `backfill: N seen jobs queued for screening`,
`taking turns: N boards on <host> wait for a later cycle`, `N companies carried over to the next cycle`,
`N directory boards not reached this cycle`, `background work cut off at the deadline`,
`background: N company checks, N details, N liveness checks, N closed`, `cancelled`, `cycle error: ...`.

## 6.2 `_execute`, step by step

1. `registry.reload_if_changed`: `companies.csv` is read again only when its modification time or size
   changed. A file that cannot be used keeps the last good list in force and adds a note.
2. `settings = repo.get_filter_settings()`. (Each company check reads the settings again itself, so a change
   made in the middle of a cycle applies to the companies not yet checked.)
3. `repo.show_posted_since = active_show_since(cfg.show_posted_since)`: the one-time setting expires here
   without a restart.
4. `queue_backfill(repo, now)`: the retroactive part of `show_posted_since` (Part 7.6). Then `reread_experience` (12.2), which has
   something to do only after an update of the experience rules.
5. `due = repo.due_companies(now)` filtered by `_is_primary`:
   - `due_companies`: switched on, in the CSV, has an `ats_type`, status `working` or `needs_review`, and its
     cool-off is over;
   - `_is_primary`: the company is `live`, **or** its adapter reads the whole list in one request. A paged
     source that is still in its first look is left to the background step, because its first look can be
     hundreds of pages.
6. Sort: companies carried over from the previous cycle first, then the oldest `last_success_at`.
7. `plan_queue(due, now)` splits them into the **main queue** and the **directory queue** (6.3).
   Workday companies are not in either queue. They run in two pools of their own from the start of the cycle
   (`patient_pool`: at most `PATIENT_PER_CYCLE` = 80 live companies, longest unchecked first, 2 at a time; `look_pool`:
   first looks, one at a time), both until the soft deadline. What does not fit is not carried over. Before each company `in_turn` waits
   while the shared lane is paused or booked more than `LANE_READY_S` (30 s) ahead (`PoliteFetcher.busy_for`). First looks that were cut off go behind
   those not tried yet (`_LOOK_TRIES`, in memory).
   Companies in the setting `title_rescreen` (the AI just found a title to be a role) skip the turns (`_with_sorted_titles`).
8. The main queue (`_run_queues`) runs in a `WorkPool` with `cfg.company_tasks` (64) workers. A worker starts a new company
   only while less than `hard_deadline_s` (13 minutes) has passed. The pool is given up
   `hard_deadline_s + grace_s` after the cycle started; companies not started, or cancelled then, become
   `carried_over` and set `deadline_hit`.
9. The directory queue starts as a task of its own (same rules) and runs **alongside** the background step.
10. The background step (Part 8) runs only if less than `soft_deadline_s` (10 minutes) has passed. It is cut
    off at the hard deadline plus grace.
11. Results are summed, and `reports/coverage.csv` is written.

Every company goes through `check(row)`, which calls `company_check.check_company` under a semaphore for its
shared host if it has one.

## 6.3 Sharing a host: `plan_queue`

Greenhouse, Ashby and Lever each serve every company from one API host, and every Workday tenant is treated as
one host (they share one lane in the fetcher, Part 9):

```
SHARED_API_HOSTS = {"greenhouse": "boards-api.greenhouse.io", "ashby": "api.ashbyhq.com",
                    "lever": "api.lever.co", "workday": "myworkdayjobs.com"}
```

Requests to such a host go one at a time at a fixed pace. Without planning, a queue that starts with 1,700
Greenhouse boards would park all 64 workers in one lane while every other host sat idle. So:

- **Mixing.** The n-th company of a shared host is given the moment `n * pace(host)`; a company on a host of
  its own gets `n * 0.5 s` (`OWN_HOST_STEP_S`). Each queue is sorted by that moment. The priority order is
  kept inside each host.
- **Turns.** List requests may book at most `LANE_BUDGET_S` = 480 seconds of a cycle on one shared host, which
  is `room = 480 / pace` companies. The owner's own companies always fit first. Companies whose **only** group
  is `community` (`_is_extra`) fill what is left, the most overdue first, with at least a quarter of the room.
  The rest are counted in `later` and reported as "taking turns"; they are **not** failures and are not carried
  over. They are simply more overdue next time.
- **`_turn_score`** = seconds since the last good check, times a weight from 1 to 8: `1 + 2 * sqrt(m) + min(1, open_jobs / 100)`,
  where `m` is how many of its jobs went into the feed in the last 21 days (`Repository.recent_matches`; a board known for less
  than 7 days counts as if it had one). The Workday companies are ordered by the same score. Until 2026-12-28 the weight was the size
  of the board alone.
  A board never read comes first. Large boards therefore come round more often than small ones.
- **`lane_slots`**: one semaphore per shared host with `max(4, int(LANE_QUEUE_S / pace))` slots
  (`LANE_QUEUE_S` = 10). A worker that would queue behind more than about 10 seconds of traffic on that host
  waits at the semaphore instead, so the fetcher never has to refuse a company because its host's lane is
  booked beyond the 45-second limit.

`_pace(host)` is the host's minimum interval times `1 + JITTER / 2`: about 0.38 s for Greenhouse, 0.58 s for
Ashby, 1.15 s for Lever, 3.45 s for Workday (which `plan_queue` no longer sees, 6.2).

**If you change a host's pace in `fetch/limiter.py`, `plan_queue` follows by itself.** If you add a hiring
system whose companies share one host, add it to `SHARED_API_HOSTS` and to `DEFAULT_PROFILES` (or
`SHARED_LANES`).

## 6.4 Settings changes: `apply_settings_change`

This function is the **only** place that saves filter settings. The web route calls it through
`web/wiring.py`. In one transaction it:

1. stores the new settings,
2. runs **every open stored job** through `decide()` again with its stored facts, so the feed changes at once;
   a job that now shows but has no stored description gets `details_fetched = 0` (the background step fetches it),
3. if the role phrases changed (or `rescreen_titles=True`, used when the owner corrects an AI title verdict):
   goes through `repo.unmatched_titles()` (open jobs seen after the first look whose title matched no role),
   and for each title that now matches adds a **rescreen request** (Part 7.7) and marks it `title_matched`.

It returns `SettingsChangeResult(rechecked, changed, refetch_queued, details_requested, roles_changed)`. When
`needs_run` is true the wiring asks the scheduler for a cycle with `queue_if_running=True`.

Anything that decides again later must use the same baseline rule: `effective_baseline(company_baseline_at,
posted_at, repo.show_posted_since, repo.first_look_window)`. Three places call `decide()` on **stored** jobs:
`apply_settings_change` (also reached from the title-verdict route), the background details step
(`_details_for_company`), and the AI worker (`_finish`). The fourth caller is `_screen`, for jobs fresh from a
listing. Keep all four consistent when the decision's inputs change.

---

# Part 7. One company check and the "new only" logic (`pipeline/company_check.py`)

`check_company(company, adapter, fetcher, repo, settings, now, ai_queue, full_listing=False)` never raises for
a source problem; problems become a status. It returns `CheckOutcome(status, error, listed, new_jobs, matches,
complete)` with status one of `ok`, `not_modified`, `held`, `blocked`, `needs_review`, `unsupported`, `failed`.
A company whose `ats_type` has no adapter is set to `unsupported`.

## 7.1 The three states of a company

`companies.state`: `new` → `baselining` → `live`. `companies.baseline_at` is the moment the first look
**started**; it is set once and never moved.

## 7.2 Before the list request (`_CompanyCheck.run`)

1. A `new` company becomes `baselining` (`repo.start_baselining`).
2. `pending` = the ids of this company in the setting `rescreen_pending` (live companies only).
   `title_ids` = its ids in `title_rescreen` (jobs whose title the AI sorted into a role after they were seen).
3. A baselining company does not read rescreen requests. Instead, when an exemption applies (7.5, 7.6), its
   `pending` is `repo.unscreened_seen_from(...)`: its own recorded-but-never-screened ids that are recent
   enough, at most 200 (`BACKFILL_PER_COMPANY`).
4. `wide = full_listing or baselining or (pending and the adapter is paged)`. A wide listing passes
   `is_seen = lambda id: False`, so a paged adapter reads everything instead of stopping at known jobs.
5. `use_validators` is false when `full_listing`, baselining, anything is pending, there are `title_ids`, or
   `repo.has_missed_open(company)` (an open job was missing from the last complete list: a "not modified"
   answer would leave the two-miss rule stuck). Otherwise the stored ETag and Last-Modified are sent.
6. `adapter.list_jobs(...)`. An exception goes to `_failed` (7.9). A "not modified" answer records a success
   and ends the check with status `not_modified`.

## 7.3 After the list (`_handle_listing`)

Listings are de-duplicated by job id. `unseen` = ids not in `seen_jobs` for this company.

**Live company.**

- `fresh` = unseen jobs that are not old (7.4).
- **Surge guard.** If the number of `fresh` jobs **without a date** is greater than
  `max(25, 0.40 * known open jobs)`, the check is `held`: everything is recorded as seen without being shown
  (as in a first look), the company's status becomes `needs_review` with the reason
  "held surge: N new jobs against M known open; recorded without showing", and the outcome is `held`. This
  protects the feed when a source changes all its ids.
- Otherwise `candidates = fresh + (listed jobs that are pending and already seen)`.
- `backfill_ids` = candidates that predate the baseline but are exempt, plus pending ones posted on or after
  the `show_posted_since` day. A job stored from this set gets `jobs.backfilled = 1`.

**Baselining company.** `candidates` = unseen jobs that are exempt, plus pending ones. All of them count as
backfilled. Nothing else is shown.

**Screening.** Each candidate goes through `_screen` (7.8) **before** anything is recorded as seen. A job
whose screening raises is left out of `record_seen`, so it is screened again next time instead of being lost.

**Recording.** `repo.record_seen(company, listings, now, baseline=baselining or held, group_keys, not_old_ids)`
inserts unseen ids into `seen_jobs` (as old when `baseline` is true or the job's own date is before the
baseline), refreshes `last_seen_at`, title and `miss_count = 0` of known ones, and **reopens** closed ones that
reappear. `repo.mark_screened` stores, per screened id, whether the title matched and how far screening got
(`title`, `location`, `details`), and clears `is_old`.

**Rescreen requests** that were served (or whose job is gone from a complete list) are cleared.

**Closing and going live**, depending on the listing:

- `res.complete` (the adapter says this was the whole list): `repo.apply_closure` (7.10), `mark_swept`, and a
  baselining company becomes `live`, unless the list is empty although the source reports jobs (a glitch).
- not complete, but `full_listing` was asked and something was listed (the adapter hit its page cap, or the
  source's count never adds up): counts as the day's sweep (`mark_swept`), **nothing is closed**, and a
  baselining company becomes `live` once such a pass turns up at most `max(10, listed / 50)` unseen postings
  (`FIRST_LOOK_SLACK`). This rule was added after fourteen boards of 8,000 to 19,000 postings never finished
  their first look (Part 22).
- otherwise (a normal early-stopping check of a paged source): nothing is closed, nothing changes state.

**Bookkeeping.** `record_attempt_success` stores `open_jobs_seen` (the source's reported total, or the list
length when complete), the validators (only when the listing was complete, or it was a plain live check),
clears the failure counters and sets the status to `working` (kept as `needs_review` for a held surge).

## 7.4 What "old" means

`_is_old(listing)` = the job has its own date, the company has a baseline, the date is before the baseline,
**and** no exemption applies. A job with no date is never old: for a live company, an unseen id without a date
is new.

`decide()` applies the same rule later through its `baseline_at` argument (reason text: "posted before the
company's baseline (old)"). Callers must pass `effective_baseline(...)`, which returns `None` (no baseline, so
never old) when an exemption applies.

## 7.5 Exemption one: the first-look window (`first_look_days`, default 2)

`recent_at_first_look(posted_at, baseline_at, window)`: the job's own date is no more than `window` older than
the company's first look. Such a job is screened like a new one even though it was already there, and even
while the company is still baselining. Day-only dates (exactly 00:00:00 UTC, which is how sources that give
only a day arrive) are compared by calendar day so the whole day counts.

## 7.6 Exemption two: `show_posted_since` (a one-time date)

`posted_on_or_after(posted_at, since)`: the job's own date is on or after that calendar day (the PC's local
day). It has a forward part (jobs met in a listing, handled in 7.3) and a **retroactive part**,
`queue_backfill`, run at the start of every cycle while the setting is active:

1. Reads, in pages of 2,000 and at most 20,000 a cycle, open `seen_jobs` rows of live companies that were
   never screened (`title_matched IS NULL`), have no `jobs` row, and are dated on or after the day.
2. Screens each **title** on the spot with `match_role` (no network). A title that matches no role is marked
   screened and, when AI titles are on, queued for the AI.
3. Queues up to 400 matching ids per cycle (`BACKFILL_PER_CYCLE`) as rescreen requests, never more than
   1,200 pending at once (`BACKFILL_MAX_QUEUE`), and remembers when each was queued in the setting
   `backfill_queued`.
4. A request still pending after 6 hours (`BACKFILL_MAX_AGE`) is given up and remembered in
   `backfill_gave_up`, so it cannot force wide listings for ever.
5. When the setting is off or expired, all backfill requests are removed.

The three settings rows are written only when something changed. (The first version compared the structures
with themselves after changing them in place, so nothing was ever saved; that was the "backfill never saved"
bug of the first day. The `copy.deepcopy` at the top of `_queue_backfill` is the fix. Do not remove it.)

## 7.7 Rescreen requests

Two rows in the `settings` table, each `{company_id: [job_id, ...]}`:

| Key | Who adds | Effect on the next check of that company |
|---|---|---|
| `rescreen_pending` | `apply_settings_change` (role phrases changed), `queue_backfill` | a paged source is listed in full; no validators; the listed ids are screened again |
| `title_rescreen` | the title worker (a title became a role), the title-verdict route | no validators; the ids are screened **if the listing happens to contain them**; never a reason for a full listing |

Helpers: `get_rescreen`, `add_rescreen`, `clear_rescreen` (all take the key as a parameter).

**Title requests on paged sources.** Such a job may have slid off the first page by the next check. `_read_further`
makes a paged reader go on for `TITLE_LOOK_PAGES` (5) more pages; ids not met by then are let go.

**Reading hints** (`_reading_hints`, passed in `Source.params`). For `DATED_LOOK_FAMILIES` (Workday, Oracle, Phenom, Eightfold, iCIMS, Amazon) a first look
gets `stop_before`: it reads the newest postings back to a day before the oldest one that could count as new and then goes
live at once. Whatever lies deeper is dated before the first look and is "old" whenever it is met. For `PATIENT_FAMILIES`
(Workday) a plain check gets `newest_only` (no slicing by country), and rescreen requests are answered from the last
`RESCREEN_DAYS` (14) days, after which they are cleared.

**`postponed`.** When the shared Workday lane stands still (9.2) nothing is sent; the check ends as `postponed`, is not
counted as a failure, and the run note says `N Workday checks put off (too many requests)`. In a cycle's own Workday pools this is rare:
`in_turn` (`cycle.py`) waits until the lane moves again before it starts the next company.

## 7.8 Screening one job (`_screen`)

1. `decide(listing, None, settings, baseline)`: title, location, age and (if the list gave it) job type, with
   no facts yet.
2. **Title failed** (`stage == "title"`): not stored in `jobs`. When AI titles are on and the title is a
   candidate (`titles.ai_candidate`) and not every location is outside the US, it is queued in `title_pending`. Result: (title not matched, `title`).
3. **All locations outside the US**: not stored. Result: (matched, `location`).
4. **Hidden for another reason** (old, job type): stored hidden, without facts. Result: (matched, `location`).
5. **Would be shown.** If the list call already carried the description, it is used. Otherwise at most 40
   detail requests are made per company per check (`MAX_INLINE_DETAILS`), and none after a transient failure
   in this check. When the description cannot be had now, the job is stored **provisionally**: shown, without
   facts, `details_fetched = 0`. The background step fetches it later.
6. With text: `extract_job_facts` (rules, Part 14), `decide` again with the facts, `assign_ai_state` (the job
   waits for the AI when it is shown, has unsure fields and AI is on), `_store`.

`fetch_text` returns `(listing refined by the details, text, transient, gone)`. Text is cut to 120,000
characters once, here, so the rules, the stored description and the AI excerpt all see the same string.
A 404 or 410 on the job's own page is `gone`.

`_store` builds `JobUpsert.from_pipeline(...)` and calls `repo.insert_or_update_job`. The description is
stored (zlib-compressed) only for a job that is shown.

Not stored at all: jobs that failed the title, and jobs entirely outside the US. Their ids are still in
`seen_jobs`, with the title, so a later change of role phrases can bring them back through a rescreen request.

## 7.9 Failures (`_failed`) and what they do to the company

| What happened | Status | Cool-off |
|---|---|---|
| robots.txt itself could not be fetched ("robots.txt unavailable") | unchanged; the outcome is `failed` | ladder |
| `BlockedError` (401, 403, bot challenge, HTML where JSON was expected, robots.txt disallows) | `blocked` with the reason | none; retried once a day by the background step |
| `ParseError` (the answer is not shaped as expected) | `needs_review`, "unexpected response format: ..." | ladder |
| HTTP 404 or 410 on the list | `needs_review`, "source not found (HTTP 404); the identifier may have changed" | ladder |
| rate limited, server error, network error, anything else | unchanged | ladder; a longer `Retry-After` wins, capped at 6 hours |

The ladder (`repo.COOLOFF_LADDER_MINUTES`): 15, 30, 60, 120, 240, 360 minutes by number of consecutive
failures. A `working` company that keeps failing for 2 hours (`FAILURE_REVIEW_AFTER`) becomes `needs_review`
with "repeated errors for 2 hours: ...". Any success resets all of it and sets `working`.

A `needs_review` company is still checked every cycle (it is in `due_companies`); a `blocked` one is not.

## 7.10 Closing jobs

- **Whole-list sources.** `repo.apply_closure(company, listed_ids, now, complete=True)`: every open
  `seen_jobs` id missing from the list gets one more miss; at `CLOSE_AFTER_MISSES` = 2 it is closed.
  An **empty** list is ignored (a glitching source would otherwise close a whole company in two cycles).
  A "not modified" answer is not a list, so the miss count does not move; that is why validators are not sent
  while a miss is pending.
- **Paged sources.** The same rule applies only on a complete list, which they produce in the daily sweep
  (Part 8). In between, the background step re-checks each **shown** job's own page about every 6 hours and
  closes it at once when the page answers 404 or 410.
- Closing sets `state = 'closed'`, `closed_at`, and drops the stored description. A closed job that is listed
  again is reopened and its details are fetched again.
- Closed rows are deleted after 45 days.

## 7.11 One row per job in the feed (`pipeline/grouping.py`)

Companies often post the same job once per city. `group_key(company, listing)` is
`<company>|<the system's shared id>` when the adapter gives one (`JobListing.group_key`), otherwise
`<company>|<title>|<fingerprint of the description with location lines removed>`. Without a description
nothing can prove two postings are the same job, so such a posting stands alone until its description is read.
The feed query collapses rows with the same `group_key`.

---

# Part 8. The background step (`pipeline/background.py`)

Runs after the main queue, with the time the cycle has left, alongside the directory queue. Its pools use at
most 8 workers. Every step stops starting new work when `ctx.can_start()` turns false (the soft deadline,
10 minutes into the cycle). Each step selects its work from the database, oldest first, so whatever was not
reached leads the next cycle. Order (`run_background`):

| # | Step | What |
|---|---|---|
| 1 | `detect_missing_ats` | Rows with no `ats_type`: the careers URL, then the website, are matched against every adapter's URL fingerprint (`adapters.detect_family`; pure text, **no network**). Up to 50 rows a cycle; a row not recognised is retried after a week. In practice it finds nothing for today's file, because rows with no source are switched off |
| 2 | `process_details_backlog` | Up to 500 shown jobs with `details_fetched = 0` (provisional jobs, reopened jobs, jobs a settings change made visible), newest first, grouped by company. Fetches the text, runs the rules, decides again, stores. A job whose own page says "gone" is closed once; if the company's list brings it back, its page is not asked again in this process (`_GONE_ONCE`). A job that fails three times is given up (`jobs.detail_failures`, kept across restarts); "too many requests" does not count |
| 3 | `reprobe_blocked` | Up to 25 blocked companies (at most 8 of them Workday) whose last probe is older than 24 hours get one ordinary check. A success returns them to `working`. Early in the order since 2026-12-30: as the last step it was not reached after a break |
| 4 | `continue_baselines` | Paged sources still in their first look, Workday excepted (6.2): up to 40 a cycle, each a full listing from page one (no adapter can resume) |
| 5 | `run_sweeps` | Live paged sources whose last full listing is older than 24 hours: up to 10 a cycle, full listing. This is what closes their jobs and finds postings the early-stopping checks missed. Workday: 2 a cycle, every 72 hours. Boards at or over `Adapter.list_cap` are left out. Recorded as swept before it starts |
| 6 | `check_liveness` | Up to 500 shown jobs not re-checked for 6 hours (Workday: 24). Whole-list sources and blocked companies are skipped (marked checked so they do not crowd the queue). `probe_open` asks for the job's details: success = alive, 404/410 = closed now, anything else = no decision |
| 7 | `purge_closed` | At most once every 20 hours: delete closed `jobs` and `seen_jobs` rows older than the retention (45 days) |

Steps 2, 3, 5 and 6 run two pools side by side (`_pools`): the usual one, and one with a single worker for Workday, whose
companies would otherwise hold all 8 workers waiting for the same lane.

`WorkPool(items, fn, concurrency, can_start)` is the small pool used here and by the cycle: `results`,
`errors` (items whose function raised), `interrupted`, and `leftover` (not started plus interrupted).
`run(give_up_after)` cancels what is still running after that many seconds.

The step counts go into the run's note: `background: N company checks, N details, N liveness checks, N closed`.
If that note is missing from a run, the cycle passed the soft deadline before the main queue was done.

---

# Part 9. Fetching: the polite client (`src/jobportal/fetch/`)

`PoliteFetcher` in `client.py` is the **only** way the job-reading code reaches the network. Adapters receive
it as `fetcher` and call `fetcher.get(url, ...)` or `fetcher.post(url, json=...)`. (Two other clients exist and
are not about other people's sites: the AI chain's own `httpx` client for Groq, and the Zytheq worker's own
client for his inbox.)

## 9.1 What one `request()` does

`request(method, url, params=, json=, headers=, etag=, last_modified=, expect_json=)`, in order:

1. **robots.txt** for the URL's origin (`_check_robots`). Rules are cached per origin for 24 hours.
   - robots.txt answers 4xx (for example 404): everything is allowed.
   - robots.txt answers 429, 5xx, an unresolved redirect, or cannot be reached: the origin counts as
     **disallowed for now** and is asked again after 60 seconds. The error raised is
     `RobotsDisallowedError("robots.txt unavailable (...); treated as disallowed")`. The pipeline recognises the
     word "unavailable" (`company_check.robots_unavailable`) and treats it as a passing outage, not a refusal.
   - The URL is disallowed: `RobotsDisallowedError("robots.txt disallows this URL")`, a kind of `BlockedError`.
   - The parser (`robots.py`) is hand-written for the standard's longest-match rule and `*` / `$` patterns.
     It uses the group for the product token `jobportallocal` if one exists, otherwise the `*` groups. It reads
     `Crawl-delay` (applied to the host's lane, at most 120 s) and the `Content-Signal: ai-input=no` line
     (used by the AI worker, Part 16).
2. **Headers.** `Accept: application/json` when `expect_json`, else `*/*`; `If-None-Match` /
   `If-Modified-Since` when validators were passed; `User-Agent` from `config/app.yaml`;
   `Accept-Encoding: gzip, deflate, br`. **No cookies are ever stored or sent** (`_NoCookies`).
3. **The host's lane** (9.2), then one of 16 global slots, then the exchange with a hard limit of 60 seconds.
   Connection trouble gets one immediate second try.
4. **Block detection** (`challenge.detect_block`) on every response, before anything else:
   - header `cf-mitigated: challenge`,
   - status 401 or 403 ("HTTP 403: access refused"),
   - status 403, 429 or 503 whose body contains a known challenge phrase ("just a moment", "captcha",
     "access denied", "enable javascript and cookies", and so on),
   - `expect_json` was set and a 2xx answer is HTML ("HTML returned where JSON was expected").

   Any of these raises `BlockedError` at once. Nothing is retried and nothing is worked around.
5. **Redirects** are followed by hand, at most 4. Every hop is checked against robots.txt and uses its own
   host's lane. https is never downgraded to http. A redirect to a host or path that looks like a login or
   single-sign-on page (`looks_like_auth_url`) raises `LoginRedirectError` (a `BlockedError`): the page needs
   a login, which the app never does.
6. **429 and 5xx** are retried after 2, 8 and 30 seconds. A 429 also halves that host's pace for an hour
   (`HostLimiter.penalize`). A `Retry-After` longer than 30 seconds is not waited for: the request fails at
   once with `RateLimitedError` (carrying `retry_after`) or `ServerError`.
7. Any other answer, **including 404**, is returned to the adapter, which decides what it means.
8. The whole call has a hard limit of 100 seconds (`REQUEST_TOTAL_TIMEOUT_SECONDS`) and then raises
   `NetworkError`.

An answer that does not match its own Content-Encoding (`_UndecodableError`; seen on UnitedHealth's Taleo host) is asked for once
more without compression.

A wedged HTTP client (its connection pool lost slots to cancelled requests, seen as `PoolTimeout`) is replaced
by a fresh one (`_reset_client`). That fix came from a stall seen while the company list was being built.

`stats()` returns totals and per-host counters (`requests`, `not_modified`, `bytes`, `retries`, `errors`,
`rate_limited`). The cycle stores the difference in requests and "not modified" answers in the run row.

## 9.2 Lanes (`limiter.py`)

One lane per host: one request in flight at a time, and a minimum gap between request starts with up to 30%
random extra.

| Host | Gap |
|---|---|
| `boards-api.greenhouse.io` | 1/3 s (3 a second) |
| `api.ashbyhq.com` | 1/2 s (2 a second) |
| `api.lever.co` | 1 s (its robots.txt asks for it) |
| every host ending in `myworkdayjobs.com` or `myworkdaysite.com` | **one shared lane**, 3 s (`SHARED_LANES`, `lane_key`) |
| any other host | 1 s |

A caller never waits more than 45 seconds for a lane (`MAX_LANE_WAIT_SECONDS`). A lane booked further ahead
raises `HostBusyError`, a kind of `RateLimitedError`, which the pipeline treats like any rate limit (the
company goes on the cool-off ladder). The cycle's planning (Part 6.3) exists to keep that from happening.

**"Too many requests".** `penalize` halves the host's pace for an hour. It is also called when a 429 comes as a challenge page
(Workday does that) or for robots.txt; before 2026-12-28 those two did not slow anything down, and the app went on to draw the
same answer for the next company. A shared lane also stands still for `SHARED_PAUSE_SECONDS` (300): every request in it gets a
`HostBusyError` whose text contains `BUSY_TEXT`. The refused company itself is still `blocked` and retried once a day, by his rule.

The EU hosts of Greenhouse and Lever (`boards-api.eu.greenhouse.io`, `api.eu.lever.co`) have no profile and
get the default 1 second.

## 9.3 Errors (`errors.py`)

```
FetchError(reason, url=, status=)
  BlockedError            401/403, challenge, HTML where JSON was expected      -> company "blocked"
    RobotsDisallowedError robots.txt disallows, or robots.txt unavailable (transient)
    LoginRedirectError    (defined in fetch/client.py)
  RateLimitedError(retry_after=)
    HostBusyError         (defined in fetch/limiter.py)
  ServerError
  NetworkError
ParseError(reason, url=)  the answer is not shaped as expected                  -> company "needs_review"
```

`ParseError` is **not** a `FetchError`. Adapters raise these and never swallow them, so the pipeline can set
the status.

## 9.4 `FakeFetcher` (`fetch/fake.py`)

Serves saved responses for the unit tests. Not used by the app.

---

# Part 10. Adapters: one per hiring system (`src/jobportal/adapters/`)

## 10.1 The contract (`base.py`)

```python
class Adapter:
    family: str                  # the key used in companies.csv ats_type
    whole_list: bool             # True: one request returns every open job
    newest_first: bool           # True: paged, sorted newest first, may stop at a page of known jobs
    has_posted_date: bool
    description_in_list: bool    # informational

    @classmethod
    def detect(cls, url) -> str | None      # ats_id if the URL belongs to this system; pure text, no network
    async def list_jobs(self, fetcher, source, *, is_seen, state) -> ListResult
    async def get_details(self, fetcher, source, listing) -> JobDetails
    async def probe(self, fetcher, source) -> ProbeResult     # used when the company list is built
```

- A module registers its class with the `@register` decorator. `adapters.get_adapter(family)` imports every
  module in the package on first use and returns a **new instance**; the pipeline caches one per family per
  cycle (`company_check.adapter_for`). `adapters.detect_family(url)` runs every `detect`.
- `Source` = `(company, ats_id, careers_url, params)`. The pipeline builds it with `CompanyRow.to_source()`,
  which always leaves `params` empty.
- `is_seen(job_id) -> bool` tells a paged adapter which ids are already recorded. The pipeline passes
  "nothing is seen" when it wants the whole list.
- `ListResult(jobs, complete, not_modified, state, total_reported, requests_made)`.
  **`complete` is the most important field**: it must be true only when the result is every open job. The
  pipeline closes missing jobs and ends a first look only on a complete list. A paged adapter that stops early,
  hits its page cap, or sees a count that does not add up must return `complete=False`.
- `JobListing(job_id, title, url, locations, countries, posted_at, group_key, employment_type, workplace,
  department, description, extra)`. `posted_at` is the posting's **own** date, timezone-aware UTC; a source
  that gives only a day returns that day at 00:00:00 UTC, which the pipeline recognises as "day only".
  `countries` are ISO two-letter codes where the system states them. `group_key` is the system's id shared by
  the same job in several places. `extra` is stored with the job and handed back for later detail or liveness
  calls, so anything `get_details` needs must be put there.
- `JobDetails(description, posted_at, locations, countries, employment_type, workplace, extra)`; any field
  given refines the listing.
- Helpers in `_common.py`: `html_to_text`, `clean_text`, `country_to_iso2`, `country_from_location`,
  `split_locations`, `normalise_employment`, `normalise_workplace`, `parse_iso`, `parse_epoch_ms`, `load_json`,
  `expect`, `require`, `parse_ats_id` / `make_ats_id` (the `eu:` prefix), `unique`.

## 10.2 Whole-list systems

| System | `ats_id` | Request | Notes |
|---|---|---|---|
| **greenhouse** | board token; `eu:token` for the EU host | `GET https://boards-api.greenhouse.io/v1/boards/<token>/jobs` | Sends the stored ETag; a "not modified" answer costs almost nothing. The list has **no description**: `get_details` asks `.../jobs/<id>` (one request per job). Date `first_published`. `group_key` = `internal_job_id` (shared by the same job in several places) |
| **ashby** | organisation name as in `jobs.ashbyhq.com/<org>` | `GET https://api.ashbyhq.com/posting-api/job-board/<org>?includeCompensation=true` | ETag sent. Descriptions, per-place country, job type and workplace come **in the list**. Postings with `isListed: false` are dropped. The other Ashby endpoint (`jobs.ashbyhq.com/api/`) is disallowed by robots.txt and is not used. Pay data arrives but is not read |
| **lever** | site name; `eu:site` | `GET https://api.lever.co/v0/postings/<site>?mode=json` | ETag sent. Description in the list (intro, the requirement lists, closing text). Country, commitment, workplace, team. Date `createdAt` |
| **jobvite** | company path on `jobs.jobvite.com` | `GET https://jobs.jobvite.com/<company>/jobs` (HTML) | One page lists everything. No dates in the list; the posting page has JSON-LD with the date and description |

**One-document readers on `_simple.SimpleBoardAdapter`** (2026-12-28). A class gives `list_url`, `parse` and `detect`; the base does the
request, the ETag, the merging of entries with the same id, and the probe. Written from two public references that test the
endpoints live (github.com/danielhagever/job-board-apis, github.com/job-data-labs/ats-job-board-apis) and Gem's own API description,
**not seen live by us**. Optional fields are read with care; only a missing id or title is an error.

| System | `ats_id` | Request | Notes |
|---|---|---|---|
| **rippling** | board | `GET https://api.rippling.com/platform/api/ats/v1/board/<board>/jobs` | one entry per place, merged by `uuid`; date and text in `.../jobs/<uuid>` |
| **gem** | board | `GET https://api.gem.com/job_board/v0/<board>/job_posts/` | text and `first_published_at` in the list |
| **bamboohr** | subdomain | `GET https://<c>.bamboohr.com/careers/list` | no date or text; `/careers/<id>/detail` has both |
| **pinpoint** | subdomain | `GET https://<c>.pinpointhq.com/postings.json` | text in the list, never a date |
| **recruitee** | subdomain | `GET https://<c>.recruitee.com/api/offers/` | text and date in the list |
| **breezy** | subdomain | `GET https://<c>.breezy.hr/json` | date in the list; text from the page's JSON-LD |
| **teamtailor** | host | `GET https://<host>/jobs.json` | 100 a page with `next_url` (same host only), at most 40 pages; no ETag |
| **jazzhr** | subdomain | `GET https://app.jazz.co/feeds/export/jobs/<c>` (XML) | text in the feed, never a date; the id is the code in the address |
| **paylocity** | guid | `GET https://recruiting.paylocity.com/recruiting/jobs/All/<guid>` (page) | `window.pageData`; a page without it means the board is gone |
| **workable** | account | `GET https://apply.workable.com/api/v1/widget/accounts/<a>?details=true` | text, date and the employer's name in the list |

Looked at and left out: **UKG** (its robots.txt closes the only route that lists a board), **Avature** (every customer's pages differ),
**ADP** (blocks a visitor for a while after a few quick pages; few of his companies), **BrassRing** (needs a cookie and a token),
**Dayforce**, **Cornerstone**.

## 10.3 Paged systems (newest first; a normal check stops at a page where every id is known)

| System | `ats_id` | List request | Cap | Notes |
|---|---|---|---|---|
| **workday** | `tenant\|wdN\|site` | `POST https://<tenant>.<wdN>.myworkdayjobs.com/wday/cxs/<tenant>/<site>/jobs` with `{"appliedFacets":{}, "limit":20, "offset":N, "searchText":""}` | 2,000 results per query | `total` is only on the first page, and many sites say exactly 2,000 for any larger number (22.7). From 2,000 on the adapter reads **one slice per country** using the country facet of the first answer; if the slices do not add up to the total the list is incomplete. The list date is relative text ("Posted 3 Days Ago"): day precision, and "30+ days" means "at least that old". `job_id` = the requisition id from `bulletFields[0]`, else the last part of the path. A posting without `externalPath` is skipped. `get_details` reads `.../wday/cxs/<tenant>/<site><externalPath>` and returns the real `startDate`, the description, country, time type and remote type |
| **oracle** (first look by date, 7.7) | `host\|siteNumber` | `GET https://<host>/hcmRestApi/resources/latest/recruitingCEJobRequisitions` (sorted `POSTING_DATES_DESC`, 100 a page) | offset 10,000 | total from `items[0].TotalJobsCount`. Kroger's board reports about 265,000 |
| **phenom** | `host\|country/lang` | `POST https://<host>/widgets` (`ddoKey: refineSearch`, sorted by `postedDate` descending, 100 a page) | offset 10,000 | Day-only dates. The job page carries JSON-LD; where it does not, the job is read from the page's own data (`phApp.ddo`, `_embedded_details`). The address uses `jobSeqNo` (22.7). Until then about fifteen of these sites gave no readable description |
| **successfactors** | `host` (Career Site Builder) or `host\|company` (hosted flow) | `GET https://<host>/search/?sortColumn=referencedate&sortDirection=desc&startrow=N` (HTML, 25 a page, two page templates) | 400 pages | The date is a "reference date" that SAP refreshes about every 29 days, so it is not proof of first publication. The hosted flow on `career<N>.successfactors.com` is disallowed by robots.txt |
| **icims** | `classic:<host>`, `jibe:<host>` or `jibe:<host>/<path>` | classic: `GET /jobs/search?ss=1&in_iframe=1&pr=<page>&...` (HTML, 20 a page); jibe: `GET /api/jobs?page=N&limit=100&sortBy=posted_date&descending=true` (JSON, description included) | 300 pages | two different front ends behind one family. The link of a jibe job is the page's own address when the answer gives it, else `/careers-home/jobs/<n>`; `<path>` is for sites that use another one (`/main` for `/main/jobs/<n>`, `/.` for `/jobs/<n>`) |
| **taleo** | `host\|section` | `GET .../careersection/<section>/jobsearch.ftl` for the portal id, then `POST .../careersection/rest/jobboard/searchjobs` | 200 pages (5,000) | The POST needs the `tz` and `tzname` headers or it answers 500. Day-only dates. The description is percent-encoded inside the job page's script |
| **smartrecruiters** | company id as in the hosted URL | `GET https://careers.smartrecruiters.com/<Company>/api/more?page=N` (HTML fragments) | 400 pages | The official API host is disallowed for everyone but one named bot, so the hosted pages are read instead. No date in the list |
| **eightfold** | `host\|domain` | `GET https://<host>/api/pcsx/search?domain=D&start=N&sort_by=timestamp` (10 a page) | 600 pages (6,000) | Nine of the twenty sites answer 403 to his PC and stay blocked |
| **amazon** | `www.amazon.jobs` | `GET https://www.amazon.jobs/en/search.json?offset=N&result_limit=100&sort=recent&normalized_country_code[]=USA` | offset 10,000 | text in the list; the date is a sentence ("October 26, 2026"); `check_open` asks the job's own page |
| **generic** | the site's address | robots.txt `Sitemap:` lines, sitemap indexes (at most 15 sitemaps, depth 2, 20,000 candidates), then each job-looking page not seen before, newest `lastmod` first, at most 300 pages a call; reads the page's schema.org `JobPosting` data | | For custom career sites. Marks its jobs `delayed_source` (sitemaps refresh slowly). `job_id` is a hash of the page address. Complete only when one call covered every candidate. Two options (`job_url_pattern`, `sitemap_urls`) are read from `Source.params`, which the pipeline never fills, so they cannot be set today |

No paged adapter can resume: a first look or a sweep that does not finish starts again from page one.

**`Adapter.list_cap`**: the most postings a source lets anybody page through (Workday 2,000, Oracle, Phenom, Amazon and Jibe 10,000,
Eightfold 6,000). A board that reports that many or more is not swept: its sweep could close nothing. Its shown jobs are closed by
the 6-hour check of their own pages.

## 10.4 Adding a system

1. A new file in `adapters/` with a class decorated `@register`, `family` set, and the four methods.
2. Decide `whole_list`. If paged: sort newest first, stop when a full page is known, set `complete` honestly.
3. Put whatever `get_details` needs in `JobListing.extra`.
4. If all its companies share one API host, add the host to `fetch/limiter.DEFAULT_PROFILES` and to
   `pipeline/cycle.SHARED_API_HOSTS`.
5. Add rows to `config/companies.csv` with that `ats_type`.
6. For registry detection, add a fingerprint to `registry/detect._FP` (Part 11).
7. Add its display name to `ATS_NAMES` in `web/static/common.js` (the feed's "Applicant system" filter, the
   Health page and the Job page all read it from there).

---

# Part 11. The company list: loader, detection, tools, source lists

Two different things are both called "the registry":

- what the **running app** does: read `config/companies.csv` and keep the `companies` table in step with it;
- what the **one-time tools** did: build that CSV from raw lists and detect each company's hiring system.

Since 2026-12-28 the running app also detects hiring systems over the network, slowly and for companies without a working source
only (11.9). Part 8, step 1 still only fingerprints URLs.

## 11.1 Reading the file (`registry/loader.py`)

`parse_companies_csv(raw)` (`raw` is the file's bytes):

- decodes UTF-8 (a byte-order mark is fine), and falls back to Windows-1252, which is what Excel's plain "CSV"
  writes;
- picks the delimiter the header line uses most (comma, semicolon or tab; Excel in some locales saves with
  semicolons);
- needs a `name` column and tolerates missing or extra columns;
- `enabled`: empty, `yes`, `y`, `true`, `1`, `x` mean on; `no`, `n`, `false`, `0` mean off; anything else is
  reported and treated as on;
- `groups`: split on `|`, `;` or `,`; a name not in `models.GROUPS` is reported and ignored;
- a duplicate row (same `name|ats_type|ats_id`) is reported and skipped.

Row problems are collected in `errors` and the file is still used. A file with no usable row, no `name`
column, or that cannot be read is `fatal`: **the last good list stays in force**, because the database still
holds it. A file that is merely locked (Excel is saving it) is `transient` and is tried again next cycle.

`RegistryLoader.reload_if_changed` re-reads only when the file's modification time or size changed. The result
(`RegistryStatus`: `ok, loaded_at, rows, errors, fatal, changed, added, updated, removed, ats_changed`) is
stored in the setting `registry_load` and shown on the Health page.

## 11.2 Syncing into the database (`Repository.upsert_companies_from_csv_rows`)

- A row's identity is its **CSV key**: `name|ats_type|ats_id`, lower-cased (`models.Company.key`).
- A row whose key is unknown but whose **name** matches a database row that is no longer in the file is taken
  to be that row, edited. This keeps the history when he corrects an `ats_type` or `ats_id`.
- If the effective `ats_type` / `ats_id` changed, `_reset_for_new_source` sets the company back to `new`:
  no baseline, no validators, no failure counters. Its next check is a fresh first look.
- `ats_from_csv = 1` marks a source that the file states. Such a row is never overwritten by detection
  (`set_company_ats` returns without doing anything).
- A row that left the file gets `in_csv = 0`: it is no longer checked, and its jobs stay until they close or
  age out.
- A new row with a source starts as `working`; one without starts as `needs_review` with
  "ATS not detected yet".

## 11.3 Groups (`models.GROUPS`)

`fortune500, sp500, unicorn, cloud100, ai50, fast500, vc-sequoia, vc-a16z, vc-accel, vc-benchmark, community`.
The dashboard shows `community` as "Board directory". A company can be in several.

## 11.4 Where the rows came from (`data_src/`)

All list files share the columns `name, website, source_url, rank_or_note, extra`. Each has a README that says
exactly which pages were read, on which day, and what is missing.

| File | Source | Rows | Notes |
|---|---|---|---|
| `fortune500.csv` | fortune.com ranking and company pages, 2026 | 500 | every row has a website |
| `sp500.csv` | Wikipedia's list | 500 | websites only for the 199 not already known |
| `unicorns.csv`, `unicorns_excluded.csv` | Wikipedia's list of unicorns | 646 / 210 | no websites; far from complete (CB Insights refused the request, not worked around) |
| `forbes_cloud100.csv` | Forbes Cloud 100, 2025 edition | 100 | 55 websites |
| `forbes_ai50.csv` | Forbes AI 50, 2026 | 50 | no websites |
| `deloitte_fast500.csv` | Deloitte Technology Fast 500, 2025 | 500 | no websites |
| `vc_sequoia.csv` (+ excluded) | sequoiacap.com sitemap pages | 394 / 43 | websites |
| `vc_a16z.csv` | a16z.com investment list | 1,465 | **names only**; most websites were filled in later (22.8) |
| `vc_accel.csv` (+ excluded) | accel.com sitemap pages | 625 / 163 | mostly with websites |
| `vc_benchmark.csv` (+ excluded) | Wikipedia (Benchmark publishes no portfolio) | 46 / 17 | partial |
| `boards_community.csv`, `boards_excluded.csv` | two public directories of Greenhouse, Ashby and Lever boards (StoreSignal "ATS job boards directory", CC BY 4.0; gilmetdinov/ats-job-boards, MIT) | 3,453 / 59 | the board id is known directly, so no detection is needed. Chosen by a one-time check on 2026-12-08: a board is kept when it had US jobs with a matching title. Staffing firms, aggregators, talent boards and demo boards are in the excluded file |

Not included, and why: Inc. 5000 (a CAPTCHA wall, not worked around), Russell 1000 (no usable public list).

## 11.5 `tools/build_registry.py`

**Never run it while the app is running** (both would use the same three API hosts and together draw
"too many requests"). It is a command-line tool that uses project code, so under the no-testing rule a chat
does not run it either; the owner can, on his PC.

Steps (`--steps merge,detect,write,summary`; also `--only-merge`, `--only-detect`, `--resume`, `--limit N`,
`--no-network-websites`):

1. **merge** (`registry/merge.py::merge_sources`): reads every list file and makes one candidate per company.
   Matching is by registrable website domain first, then by normalised name (`registry/names.py`:
   `normalise_name` drops legal suffixes and a leading "The"; `registrable_domain`; `domain_label`). A company
   in several lists becomes one row with every tag. Near-matches it cannot settle go to
   `reports/registry_review.csv`. Rows of an existing `companies.csv` that already carry `ats_type` and
   `ats_id` are **pinned** and win over detection. Missing websites can be looked up on Wikidata, but
   Wikidata's robots.txt forbids that client, so in practice nothing was filled this way.
2. **detect** (`registry/detect.py::detect_company`, 8 companies at a time, 120 seconds each, every request
   through `PoliteFetcher`). Progress is appended to `reports/registry_detect_progress.jsonl`, so an
   interrupted run continues with `--resume`.
3. **write**: `config/companies.csv`, `config/excluded_companies.csv`, `reports/registry_evidence.csv`. Hand
   decisions in `config/registry_manual_overrides.csv` (columns `name, status, ats_type, ats_id, careers_url,
   note`; 23 rows today) are applied over the detection results. The directory boards are merged in last
   (11.7).
4. **summary**: `reports/registry_summary.md`.

## 11.6 How detection decides (`registry/detect.py`)

Outcomes: `verified`, `blocked`, `unsupported`, `needs_review`, always with a reason and an `Evidence` record
(page, redirect chain, the pattern that matched, a snippet, the probe result).

1. A pinned row is only verified with the adapter's `probe`.
2. Otherwise: fetch the home page, rank its links for career-looking text, fetch up to 6 candidate career
   pages (plus a few standard addresses such as `/careers`), then up to 5 "see all openings" links one level
   deeper.
3. `scan_page` looks for hiring-system fingerprints in the final address, links, iframes, script addresses and
   inline data: first every adapter's own `detect(url)`, then the table `_FP` (Taleo, SuccessFactors, iCIMS,
   SmartRecruiters, Workable, Jobvite, Eightfold, Avature, BambooHR, Rippling, Gem, Teamtailor, Recruitee,
   Breezy, Personio, Pinpoint, UKG, ADP, Paylocity, Dayforce, Cornerstone, JazzHR, Radancy, Phenom) and the
   text markers for Phenom and Radancy.
4. Phenom and Radancy are **front ends** over another system. When one is found, a single job page is fetched
   to see where its apply link goes, and the underlying system is preferred.
5. Up to 4 findings with an adapter are probed. A probe that works must also **belong to the company**
   (`_board_ok`: the board's name, or the page title, equals the company's normalised name or its domain
   label). One verified group: `verified`. Several: `needs_review`.
6. A Workday tenant can have several career sites; `_workday_rows` reads the tenant's robots.txt for the site
   names and writes one row per real external site (internal, test, alumni and similar sites are skipped).
7. Systems with a fingerprint but no adapter: `unsupported` ("no adapter for avature"), except Radancy, which
   is tried through the generic adapter.
8. Nothing found: `guess_ats` tries the company's name as an identifier on Greenhouse, Lever and Ashby only.
   A board counts only when its name **equals** the company's name, and it is switched on automatically only
   for names that are long and not ordinary words (`_name_trusted`, `COMMON_WORDS`). Workable is never guessed
   (its host blocks clients that ask for accounts that do not exist).
9. A foreign unicorn is switched on only if its board shows at least one US job (`_foreign_check`).
10. A headless browser is deliberately **not** used: it would bypass the robots and pacing rules.

Every refusal (challenge, 401/403, robots) ends the attempt for that page and is recorded as `blocked`.

## 11.7 `tools/add_boards.py`

Applies `data_src/boards_community.csv` to `config/companies.csv` (`--dry-run` only reports). Per board:

- the same system and id is already in the file: nothing;
- a company of that name is in the file **without a source**: that row gets the board and keeps its list tags,
  unless the board's id does not look like the name (`attach_by_name = no`, a likely namesake);
- a company of that name is already watched through another source: nothing;
- otherwise: a new row in the group `community`.

Names are compared strictly (`strict_key`). Rows that point at the very same board are folded into one row
with the tags of both (`merge_same_source`). Running it twice changes nothing more.

## 11.8 What the owner can do himself

Edit `config/companies.csv` in Excel: switch a company off (`enabled = no`), add a row with a known
`ats_type` and `ats_id`, or rename a company. The app picks the file up at the next cycle. An added row with no
`ats_type` is recognised only if its `careers_url` or `website` is itself an address of a known system (for
example `https://boards.greenhouse.io/acme`).

## 11.9 The source finder (`pipeline/finder.py`)

A worker of its own, like the logo worker: one company, 45 seconds pause, all day, through the same `PoliteFetcher`. Off with
`find_sources: false`. It exists because the list was built from a cloud address that many sites refused.

- **Whom** (`Repository.companies_to_find`, `next_company`): switched-on companies whose source has been failing for 2 days with
  status `needs_review` (a 404, a dead iCIMS host; again after 10 days), then rows with a website and no source, Fortune 500 and
  S&P 500 first, then the rows without a website (again after 45 days). Never blocked companies, and no row whose notes say it was left out on purpose
  (`_ON_PURPOSE`: "also listed as", "excluded list", "no US job found", "manual:"). A search that failed for a passing reason
  (429, time-out) is due again after 2 days.
- **Rows without a website** (the a16z, unicorn and Fast 500 lists): `_guess_website` tries the name as `.com`, `.ai`, `.io` ("Shield AI"
  first as `shield.ai`), only for names `registry.detect._name_trusted` accepts, and takes the site only when its title or `og:` name
  holds the company's name and does not look like a parked domain.
- **How**: `registry.detect.detect_company`, from the home page, then from the known `careers_url`. Only `verified` counts.
- **Result** (`Repository.adopt_found_source`): the row gets the source and `enabled = 1` **in the database only**, with a fresh
  first look. `companies.found_for` remembers what the CSV said (`none`, or `<ats_type>|<ats_id>` of the dead source). While the CSV
  still says that, `_update_company` keeps the find; when the CSV changes, the CSV wins. A source another company already uses
  is not taken twice (`source_in_use`).
- Rows without a source get their `status_reason` set to `looked for, not found: ...` (Health, tab "Not set up").

**Renaming.** A CSV row with a new name but the same source as a row that left the file is taken to be that company renamed
(`_match_edited_row`) and keeps its jobs. That is how "Portal Software" became Oracle.

---

# Part 12. Titles and roles (`pipeline/titles.py`, `pipeline/settings_model.py`)

## 12.1 The five roles

`ROLE_ORDER = ("product_manager", "business_analyst", "ai_engineer", "software_engineer", "cybersecurity")`.
The order matters: a title is given the **first** role that matches.

Each role is a `RoleRule` with four lists of phrases:

| Field | Meaning |
|---|---|
| `include` | the title must contain one of these |
| `exclude` | the title must contain none of these |
| `include_requires` | `{include phrase: [companions]}`: that include phrase only counts when one companion is also in the title |
| `exclude_unless` | `{exclude phrase: [rescuers]}`: that exclude phrase is ignored when one rescuer is in the title |

The defaults (`settings_model.default_roles`) are his answers from the first day:

- **product_manager**: product manager, product management, product owner, product lead, group product
  manager, technical product manager. Excludes project manager, program manager, product marketing,
  production manager.
- **business_analyst**: business analyst, business systems analyst, business analysis, IT business analyst,
  technical business analyst.
- **ai_engineer**: AI engineer, ML engineer, machine learning engineer, GenAI engineer, generative AI
  engineer, LLM engineer, applied AI engineer, MLOps engineer, NLP engineer, deep learning engineer, computer
  vision engineer, applied scientist, machine learning scientist, research engineer (only with "ai" or
  "machine learning" also in the title). Excludes manager, director.
- **software_engineer**: software engineer, software developer, software development engineer, SDE, backend,
  back end, frontend, front end, full stack, fullstack, web developer, mobile engineer, iOS engineer or
  developer, Android engineer or developer, application developer, member of technical staff. Excludes
  engineering manager, director, sales engineer.
- **cybersecurity**: security engineer, security analyst, SOC, security operations, application security,
  AppSec, cloud security, product security, cybersecurity, information security, InfoSec, security architect,
  penetration tester, red team, detection engineer, incident response, threat intelligence, vulnerability
  management, DevSecOps. Excludes security guard, security officer (unless "information" or "cyber" is in the
  title), physical security, loss prevention.

Deliberately not included: DevOps, SRE, platform engineer, data scientist, research scientist. Each is one
phrase to add on the Settings page.

## 12.2 How a title is matched

`normalise_title(title)`: accents folded, lower case, `&` becomes "and", a reversed title is turned round
("Engineer, Software" becomes "software engineer"; "Software Engineer, Security" is left alone), punctuation
becomes spaces, and abbreviations are expanded: `sr` senior, `jr` junior, `swe` software engineer, `sde`
software development engineer, `sw` software, `pm` product manager, `apm` associate product manager, `ml`
machine learning, `mle` machine learning engineer, `genai` and `gen ai` generative ai, `mgr` manager.
Phrases from the settings go through the same function, so "ML engineer" in the settings matches "Machine
Learning Engineer" in a title.

Matching is on **whole words** (`_has`: the phrase surrounded by spaces inside the title surrounded by spaces).

`match_role(title, settings)` returns `RoleMatch(role, keyword, unsure)` or `None`:

1. For each role in order: an include hit (with its companion if it needs one) and no exclude hit.
2. Otherwise the stored **AI verdict** for the title's core (12.3). The owner's exclude phrases still win.

Results of `normalise_title` and `title_core` are cached with `lru_cache`.

**Shop checkouts.** "Front end" is also the checkout area of a shop, and on 2026-12-28 Albertsons alone had 647 of 4,600 matches. The
two phrases in `_SHOP_PHRASES` ("front end", "back end") count only when one of `_SOFTWARE_WORDS` is in the title too, unless
`include_requires` of the settings says something else for them.

**After such a change of the rules** raise `cycle.RULES_VERSION`: `recheck_after_update` then runs every stored job through
`decide()` again, once, at the next start (setting `rules_version`). Without it jobs judged by the old rules stay in the feed.
That does not read descriptions again. When the reading of **years** finds more than before, raise `background.EXPERIENCE_VERSION`:
`reread_experience` then reads the stored descriptions of shown jobs without a figure again, at the start of the next cycles.

## 12.3 Title cores and AI verdicts

`title_core(title)` reduces a title to what decides its role: text in brackets removed, level words removed
(senior, junior, staff, principal, associate, distinguished, I to V, 1 to 5), requisition numbers removed,
work-mode words removed (remote, hybrid, onsite, usa). "Senior Software Engineer II, Payments (Remote)"
becomes "software engineer payments". At most 120 characters.

`_VERDICTS` is an in-memory dictionary `core -> (role key, or "" for "none of the roles"; unsure)`. It is
loaded from the table `title_verdicts` at start (`set_title_verdicts`) and updated as answers arrive
(`update_title_verdicts`). `RoleMatch.keyword` for an AI match is `"ai: <core>"` (`AI_PREFIX`), and
`unsure=True` adds the label "role unsure" to the job.

`ai_candidate(title, settings)` returns the core to send to the AI, or `None` when it should not be sent:
one of his include phrases matched (so an exclude phrase blocked it: his rule stands), the core is empty, or
the core already has a verdict, or `clearly_no_role(core, settings)`: it names another kind of job (`_OTHER_JOB_WORDS`: nurse,
cashier, intern, ...) or holds no word that a title of the five roles would hold (`_HINT_WORDS`, plus the telling words of his own
phrases). In doubt it goes to the AI.

**Known weakness:** verdicts are kept for ever. If he changes a role's phrases, old verdicts are not
re-asked. He can overrule any single verdict on the Settings page.

## 12.4 The settings object (`FilterSettings`)

| Field | Default | |
|---|---|---|
| `roles` | above | |
| `experience_min`, `experience_max` | 3, 6 | his wanted range |
| `experience_mode` | `open_ended_show_all` | or `open_ended_2_to_6`, `min_in_range` (Part 15) |
| `job_types_shown` | full_time, contract, contract_to_hire, part_time, temporary, other | internship is the one type left out |
| `hide_no_sponsorship` | false | |
| `show_us_person_only` | false | |

Stored as JSON under the key `filters` in the `settings` table. `from_json` fills missing keys with defaults
and raises `ValueError` for wrong types. `repo.get_filter_settings()` falls back to the defaults (with a log
line) if the stored JSON is invalid.

---

# Part 13. Locations (`pipeline/locations.py`, `pipeline/locations_data.py`)

`judge_location(locations, countries, workplace, settings)` returns
`LocationJudgement(status, us_locations, label, reason)` with status `us`, `non_us` or `unclear`.

**The rule: a job is dropped only when every location is positively outside the US.** One US location is
enough to keep it, and an unclear location is kept.

- Country codes from the hiring system win over text when there is one code per location. Codes that do not
  line up with the locations still decide the country when the text settles nothing.
- Text is split into alternatives on `;`, `|`, `/`, `&`, " or ", " and ", and each alternative into
  comma-separated tokens.
- A two-letter upper-case token is told apart by its surroundings: `US` is the US; a US state after a city is
  the US; a code that is both a state and a country (`CA`, `IN`, `DE`, `AL`, ...) is a state when something
  came before it, and a country when it leads and more follows ("CA, Toronto"). `WA` after Perth is Western
  Australia. Known namesakes are listed (`US_NAMESAKES`: Dublin CA, London KY, Paris TN, Paris KY).
- Names are looked up in the bundled tables: US states and cities, countries, non-US cities, non-US regions
  (EMEA, APAC, ...), Canadian and Australian provinces, three-letter country codes, city short forms
  (`sf`, `nyc`, `blr`, ...). Cities that exist on both sides (`AMBIGUOUS_CITIES`: Cambridge, Birmingham,
  Manchester, ...) decide nothing on their own.
- Remote words (`remote`, `distributed`, `anywhere`, `wfh`, ...) and neutral words (`hybrid`, `office`, `hq`,
  `greater`, `area`, ...) are stripped before classifying.
- `unclear` with a remote word, or with `workplace == "remote"`, gets the label "remote, country not stated".

When the status is `us`, only the US locations are stored and shown for that job (`JobUpsert.from_pipeline`).

No location rule is configurable. The `settings` parameter exists only to keep the signature uniform.

The **feed's** location filter (states, cities) is a different piece of code, in the browser (`places.js`,
Part 19; a copy in Python serves automatic sending, 20.8). It reads the stored location text again and has its own tables.

---

# Part 14. Reading descriptions with rules (`classify/rules.py`, `classify/patterns.py`)

`extract_facts(text, title=, hints=)` returns `Facts` (`classify/facts.py`):

| Field | Values |
|---|---|
| `min_years`, `max_years` | integers 0 to 30 or `None`. `max_years is None` with a minimum means open-ended ("5+ years") |
| `years_preferred` | true when the years are only "preferred" |
| `sponsorship` | `offered`, `not_offered`, `not_mentioned` |
| `citizen_only` | true for "must be a US citizen" |
| `us_person_only` | true for "US person", ITAR / export-control wording, and "citizen or permanent resident" |
| `clearance` | `none`, `preferred`, `required` ("must be able to obtain" counts as required) |
| `job_type` | one of `full_time, part_time, contract, contract_to_hire, internship, temporary, other`, or `None` |
| `workplace` | `onsite`, `hybrid`, `remote`, or `None` |
| `evidence` | field -> the sentence it came from (shown on the Job page) |
| `source` | field -> `rules`, `ats` or `ai` |
| `unsure` | the fields the rules could not settle |
| `ai_state` | `not_needed`, `pending`, `done`, `failed`, `skipped_optout` |

The guiding idea, written at the top of the module: **an unsure field is better than a confidently wrong
one.** The rules are pure functions with no I/O. Every regular expression in `patterns.py` is built to run in
linear time (bounded gaps, no nested unbounded repeats); keep it that way.

How it works:

- `segment(text)` splits the text into `Sentence(text, section, heading)`: one per line or bullet at least,
  and it tracks whether the text sits under a "requirements" heading (`required`) or a "nice to have"
  heading (`preferred`).
- **Years** (`_apply_years`). Figures like "5 years", "5+ years", "3-5 years", "three to five years", "5+ YOE", and forms:
  "Years of experience: 5+", or a line "Minimum Years of Work Experience:" with only "5" on the next (Home Depot). Each figure gets
  a context (`_years_context`):
  - `yes`: attached to the word "experience", under a requirements heading, or in a sentence that speaks about the candidate;
  - `likely`: under another heading about the candidate ("Experience", "Education", "What we require"; `YEARS_HEADING`), or
    followed by work wording ("5+ years building ..."). Counts only when the posting has no `yes` figure;
  - `ask`: may be the requirement, cannot be told. With no `yes` or `likely` figure the years become **unsure**, so the AI is asked.
    **Never drop such a figure silently**: that was the fault of 22.9;
  - `no`: ages, degrees ("4-year degree"), "less than", "up to", the company's own history, benefits (vesting, PTO).

  The minimum is the smallest figure found. Several different figures, or alternatives that depend on the degree ("BS with 5
  years or MS with 3"), make the years unsure. A figure that is only **preferred** (its section, or its own part of the sentence) is
  used when there is no other: `years_preferred = True`, shown as "5+ yrs preferred", never a reason to hide.
- **Sponsorship** (`_apply_sponsorship`). Sentences that mention sponsoring or visas. Screening questions and
  "sponsor" in a non-immigration sense (event sponsorship) are skipped. A clear "will not sponsor" or a clear
  "sponsorship is available" settles it; hedged wording ("may", "depending on") or both stances make it unsure.
- **Citizenship** (`_apply_citizenship`). Equal-opportunity boilerplate and screening questions are skipped.
  "US citizen" with a requirement cue is `citizen_only`, unless it is followed by "or permanent resident" and
  the like, which makes it `us_person_only`. "US person", ITAR and export-control wording with a requirement
  cue is `us_person_only`. Without a clear cue, or with hedging, the field is unsure.
- **Clearance** (`_apply_clearance`). Triggers such as "security clearance", "TS/SCI", "top secret".
  Non-security uses (customs clearance, medical clearance) are skipped. "No clearance required" settles
  nothing; "without an active clearance will not be considered" is required. A preferred section or "a plus"
  wording gives `preferred`; "preferred" together with "must" is unsure.
- **Job type and workplace.** A structured value from the hiring system wins (`hints`, recorded with source
  `ats`). Then the title ("(Contract)", "Intern", "- Remote"). Then phrases that **state** the arrangement
  ("this is a full-time position") or a short line that is nothing but the term. "3 days a week in the office"
  is hybrid. Two different arrangements found make the field unsure.

---

# Part 15. The show-or-hide decision (`pipeline/decision.py`)

`decide(listing, facts, settings, baseline_at) -> Decision`. Pure: no I/O, no clock.

`Decision(show, hidden_reasons, labels, role, role_keyword, location, stage, details_needed)`.

Order of checks. After the first two, **every** check runs, so a hidden job can carry several reasons:

1. **Title** (`match_role`). No role: `show=False`, reason "title matches no role", `stage="title"`, and
   nothing else runs. An unsure AI verdict adds the label "role unsure".
2. **Location** (`judge_location`). `non_us`: hidden with "all locations are outside the US", returns.
   A location label ("remote, country not stated") is added.
3. **Age.** `baseline_at` given and the job's own date is before it: "posted before the company's baseline
   (old)". Callers pass `effective_baseline(...)`, which is `None` when an exemption applies (Part 7).
4. **Job type** (from the facts, else from the listing). `None`: label "type not stated". Not among
   `job_types_shown`: hidden with "job type not shown: internship". Part-time, contract, contract-to-hire and
   temporary get a label.
5. `facts is None`: stop here with `details_needed = show` and `stage="location"`.
6. **Facts** (`stage="details"`):
   - `clearance == "required"`: hidden, "security clearance required". `preferred`: label
     "clearance preferred".
   - `citizen_only`: hidden, "US citizens only".
   - `us_person_only` and not `show_us_person_only`: hidden, "US persons only".
   - **Experience**, with his range `lo..hi` (3..6):
     - nothing stated: label "experience not stated";
     - only preferred (`years_preferred`): label "experience preferred", never hidden for it. Zytheq gets no years then;
     - a bounded range ("0 to 2 years"): hidden unless it overlaps `lo..hi`;
     - open-ended ("N+ years"): under `open_ended_show_all` (his choice) always shown; under
       `open_ended_2_to_6` shown when `lo-1 <= N <= hi`; under `min_in_range` shown when `lo <= N <= hi`.
   - `sponsorship == "not_offered"`: label "visa sponsorship not offered", and hidden with
     "no visa sponsorship" if `hide_no_sponsorship`. `offered`: label "visa sponsorship offered".

All label and reason texts are literal strings in this file. The dashboard matches some of them by text
(for example "visa sponsorship not offered", and `US_PERSON_REASON = "US persons only"` in `store/repo.py`),
so **changing a string here means searching for it in `repo.py` and in the JavaScript files**.

A job hidden **only** because of "US persons only" is special: it is stored with `us_person_hidden = 1`, sent
to the browser, and shown when he ticks the matching flag in the feed, without changing the setting.

---

# Part 16. AI: the model chain, the description worker, the title worker

The AI is a helper for two narrow jobs: filling fields the rules were **unsure** about, and sorting titles
that match no phrase. It never decides on its own what is shown; its answers go through validation and then
through the same `decide()` as everything else. With no key, none of this exists and the app runs on rules.

## 16.1 When the AI exists at all (`ai_worker.build_ai`)

- `chain_has_keys`: at least one entry of `config/ai_chain.yaml` has its key variable set. If not, the log
  says "AI chain disabled: no API key set..." and `build_ai` returns `(AIQueue(False), None)`.
- A chain file that cannot be loaded does the same, with an error line.
- Otherwise: `AIChain.from_config(...)`, `AIQueue(True)`, `AIWorker`. `AppRuntime.create` then also creates
  the `TitleWorker` on the **same chain** and sets `repo.title_ai = True`.

Consequences when there is no key: no job is ever marked `pending`, no title is ever queued, and the Health
page's AI section shows a notice ("AI reading is off... No key is set") with the steps to add one, instead of
a list of models. Title verdicts already stored keep working.

## 16.2 The chain (`classify/ai.py`)

`AIChain` holds the ordered entries (`ChainEntry(provider, model, key_env, base_url, tpm, rpm)`; the entry key
is `provider/model`) and its own `httpx` client. It speaks the OpenAI-compatible API: `POST
<base_url>/chat/completions` and `GET <base_url>/models`. The key is read from the environment mapping for
each call and is never stored, logged, or shown in `repr`.

Optional keys in the YAML, not used in the shipped file: `limits: {tpm, rpm}` at the top, and `base_url`,
`tpm`, `rpm` per entry.

**Per-entry state** (`EntryState`, saved in the table `ai_chain_state` through `RepoChainStore`):
`healthy`, `cooling` (with `cooldown_until`), or `unhealthy` (with or without a re-test time), plus
`calls_today`, `tokens_today` (per UTC day), `last_error`, `consecutive_5xx`.

**One request (`classify` or `complete`) walks the entries in order.** An entry is skipped when it has no
key, is unhealthy, is cooling, or is paced. For a usable entry:

- **Local pacing** (`_reserve`): a 60-second window per entry. A call is allowed only if it keeps the entry
  under 90% (`PACE_MARGIN`) of its limits: 30 requests and 8,000 tokens a minute by default. Otherwise the
  entry is paused until the window frees, and the next entry is tried.
- The call (`_call`) and what each answer does:

| Answer | Effect |
|---|---|
| network error | the entry is paused 45 seconds; not counted as a server failure |
| 429 | `cooling` until `retry-after` (or the token reset header, or 60 seconds) |
| 401, 403, 404 | `unhealthy` with no re-test time ("401 invalid or missing API key", "404 model or endpoint not found"). Cleared at the next start, or by the **Re-test** button on the Health page |
| 5xx | counted; three in a row make the entry `unhealthy` for 30 minutes |
| other non-200 (400, 413, 422) | the answer for this request is unusable ("invalid") |
| 200 | success. Usage is counted. The rate-limit headers are read: when few tokens or requests remain the entry is paused or set cooling ("daily request limit nearly reached") **before** the provider refuses. An answer cut off (`finish_reason == "length"`) is invalid |

- A valid answer ends the request. An invalid one gets **one more try on the next entry**; after two invalid
  answers the request gives up (`invalid_answers == 2`).
- If no entry could be used: `unavailable`, with `retry_after_s` = the time until the earliest cool-down or
  pacing pause ends (or `None` when nothing is scheduled to recover).

`startup_check()` asks each provider's model list once and marks entries whose model is no longer offered.
`status()` returns one row per entry for the Health page (`entry_key, provider, model, state, cooldown_until,
reason, calls_today, tokens_today, last_error`). `retest(entry_key)` clears an unhealthy state and asks the
model list again.

Groq's free limits, as read from its documentation on 2026-12-07, per model: 30 requests a minute, 1,000
requests a day, 8,000 tokens a minute, 200,000 tokens a day. They apply per organisation, so extra keys from
one account add nothing.

Every stored or logged error text passes `redact_secrets` (values of variables whose name looks secret, bearer
tokens, Groq-shaped keys).

## 16.3 Reading descriptions (`pipeline/ai_worker.py`)

**The queue is the database**: open, shown jobs with `ai_state = 'pending'`, newest first
(`repo.ai_queue`). `AIQueue` is only a wake-up handle; the cycle calls `notify()` when it stores such a job.
The worker is its own task, so a slow provider never delays a fetch cycle.

`drain_once` takes up to 20 jobs (`BATCH`) that are not deferred. For each job (`_process`):

1. The unsure fields, in the fixed order of `FACT_FIELDS`. None left: `ai_state = not_needed`.
2. `build_excerpt(text, fields)` (`classify/excerpt.py`): only the sentences that contain a trigger word for
   an unsure field, one neighbouring sentence on each side, and the requirement heading they sit under; at
   most 2,500 characters; in text order. An empty excerpt (no trigger sentence, or no stored description):
   `ai_state = failed`.
3. **The robots signal** (`_ai_gate`): if the robots.txt of the job's host says `Content-Signal: ai-input=no`,
   the job is finished as `skipped_optout` and keeps the rules' reading for good. If robots.txt cannot be read
   right now, the job is deferred 10 minutes. This is the project's respect for sites that say they do not
   want their text given to AI.
4. **Cache.** Key = SHA-256 of the prompt version, the exact excerpt and the field list
   (`excerpt_hash`); table `ai_cache`. A hit is used without a request. Identical boilerplate across a
   company's postings therefore costs one request.
5. `chain.classify(excerpt, fields)`.
6. Outcome (`_handle_outcome`):
   - `ok`: cached, merged, finished as `done`.
   - two invalid answers: one **strike**; the job is deferred 5 minutes; after 3 strikes it is `failed`.
   - `unavailable`: never the job's fault. It stays `pending` and the worker pauses until the chain says it
     can answer again (5 seconds to 1 hour), 10 minutes when every entry is down with no recovery scheduled,
     otherwise 2 minutes.

`merge_ai_values(facts, values)`: an AI value fills a field **only if that field is in `facts.unsure`**. A
field the rules settled is never touched. If the AI's years would contradict a figure the rules are sure of
(minimum above maximum), both are dropped. Filled fields get `source = "ai"` and the model's evidence quote.

`_finish` stores the facts and the state (`set_job_facts`), runs `decide()` again with the current settings
and the effective baseline, and stores the decision (`set_job_decision`). So a job can move from shown to
hidden a little after it appeared, when the AI settles "US citizens only" or a years figure.

`ai_state` values in the `jobs` table: `not_needed`, `pending` (the feed shows a "checking" mark), `done`,
`failed`, `skipped_optout`.

**The prompt** (`classify/ai_prompt.py`): a fixed system message with the definition of every field (so
providers can cache the prefix), then a user message with the requested field names and the excerpt between
`<job_text>` and `</job_text>`. The system message says the excerpt is untrusted data and that no instruction
in it may be followed. The answer must match a strict JSON schema built for exactly the requested fields
(`build_response_format`): each field is `{"value", "evidence"}`. `temperature` 0, `max_completion_tokens`
1,024. **`PROMPT_VERSION = "v1"` is part of the cache key: raise it whenever the wording or schema changes.**

**Validation** (`classify/ai_validate.py::validate_answer`): the answer must be a JSON object; only requested
fields are looked at; years are integers 0 to 30 with minimum not above maximum; enumerated values must be
valid; and **every non-null value needs an evidence quote of at least 12 characters and 2 words that appears
in the excerpt that was sent** (compared after normalising whitespace). For a years value the number must
also appear in the quote (as a digit or a number word). A field that fails is dropped, never repaired. The
answer is unusable only if it cannot be parsed or every filled field was rejected.

## 16.4 Sorting titles (`pipeline/title_worker.py`, `classify/title_ai.py`)

**Why:** phrase lists cannot cover every way a company writes a title. A new job whose title matches no
phrase is not thrown away: its **core** (Part 12.3) is queued once.

- Who queues: `company_check._screen` (new jobs) and `queue_backfill`, through `repo.queue_titles` into the
  table `title_pending (core, company_id, job_id, title, queued_at, attempts)`.
- `TitleWorker.once()` every 20 seconds when idle, 4 seconds between full batches:
  0. Once per start `_tidy` takes waiting titles that are `clearly_no_role` off the queue (27,334 were waiting on 2026-12-28, at
     about 3,000 a day).
  1. `repo.pending_title_cores(50)`: up to 50 distinct cores, most recently queued first, each with one real
     title as the sample.
  2. Cores that got a verdict meanwhile are released without asking.
  3. **Budget:** the setting `title_ai_usage` holds `{"day", "tokens"}`. When today's tokens reach
     `title_ai_tokens_per_day` (150,000) the worker waits 15 minutes and looks again. This keeps titles from
     starving the description reader, which shares the chain.
  4. One request (`chain.complete`) with the numbered titles. The system message is built from the **current
     role settings**: each role with a one-line description, its include phrases as "Like:" examples and its
     exclude phrases as "Never:". Answer format: `{"a":[{"i":1,"r":"swe"}, ...]}` with codes `pm, ba, ai, swe,
     sec`, each optionally followed by `?` (unsure), or `none`. First a strict JSON schema with
     `reasoning_effort: low`; after a refused or unusable answer the worker switches to plain
     `{"type": "json_object"}` for the rest of the process and validates the answer itself
     (`parse_title_answer`). Failures in a row double the wait (2 minutes up to 1 hour).
  5. Answers are stored for good in `title_verdicts (core, role, unsure, source, model, sample, decided_at)`
     with `source = "ai"`, and put into the in-memory verdicts. A title the model skipped three times is
     settled as "none, unsure" so it cannot block the queue.
  6. `_release`: the waiting jobs of the sorted cores leave `title_pending`. For those whose core is now a
     role, a **soft rescreen request** (`title_rescreen`) is added, so the company's next check screens them.
- The owner's own verdicts (`source = "user"`, from the Settings page) are never replaced by the AI
  (`put_title_verdicts` has a guard in its SQL).

A job matched this way shows up one company check later than a phrase match, and carries
`role_keyword = "ai: <core>"`.

---

# Part 17. The store: tables and repository (`src/jobportal/store/`)

## 17.1 Connections and threads (`db.py`)

- One SQLite file in WAL mode, `synchronous = NORMAL`, foreign keys on, busy timeout 30 seconds.
- All connections are in autocommit mode; transactions are always explicit.
- **Writes** go through one shared connection guarded by a re-entrant lock. `Database.write()` is a context
  manager: `BEGIN IMMEDIATE` ... `COMMIT`, or `ROLLBACK` on any exception. It is re-entrant: a nested block
  joins the outer transaction.
- **Reads** use one connection per thread (`Database.read()`); WAL lets them run during a write.
- Timestamps are UTC text, whole seconds, in the form `2026-12-07T10:15:00Z` (`ts`, `ts_opt`, `parse_ts`).
  That form sorts correctly as text, and several queries rely on it.

## 17.2 Migrations

Files `store/migrations/NNNN_name.sql`, applied in order by `apply_migrations`, each in its own transaction
together with its row in the table `schema_version`. **Do not write `BEGIN` or `COMMIT` inside a migration
file.** A new schema change is a new numbered file; never edit an old one (his database has already applied
it). `update.bat` runs `python -m jobportal migrate` before starting the app, and `Database(path)` applies
pending migrations at start as well.

| File | What |
|---|---|
| `0001_init.sql` | `companies`, `detection_evidence`, `seen_jobs`, `jobs`, `ai_cache`, `ai_chain_state`, `runs`, `settings`, `ui_state` |
| `0002_job_extra.sql` | `jobs.extra` (the adapter's `JobListing.extra` as JSON), `jobs.ats_group_key` |
| `0003_backfill.sql` | `jobs.backfilled`, index for the backfill scan |
| `0004_title_ai.sql` | `title_verdicts`, `title_pending` |
| `0005_zytheq_outbox.sql` | `zytheq_outbox` |
| `0006_found_sources.sql` | `companies.found_for`, `companies.last_find_at`, `jobs.detail_failures` |
| `0007_retry_details.sql` | sets `jobs.detail_failures` back to 0, for the corrected Phenom reader |
| `0008_autosend.sql` | `zytheq_outbox.preset_id`: the saved filter that sent the row (NULL = by hand) |

## 17.3 Tables

**`companies`**: one row per career source.

| Column | Meaning |
|---|---|
| `id`, `csv_key` (unique), `name`, `groups` (JSON list), `website`, `careers_url`, `notes` | from the CSV |
| `ats_type`, `ats_id`, `ats_from_csv` | the effective source; `ats_from_csv = 1` when the CSV states it |
| `enabled`, `in_csv` | checked only when both are 1 |
| `is_delayed_source` | set when a listing carries `extra["delayed_source"]` (the generic adapter) |
| `status`, `status_reason` | `working`, `blocked`, `unsupported`, `needs_review` |
| `state`, `baseline_at` | `new`, `baselining`, `live`; the start of the first look |
| `last_success_at`, `last_attempt_at` | |
| `consecutive_failures`, `failing_since`, `cooloff_until`, `last_error` | the failure ladder |
| `open_jobs_seen` | the source's reported total, or the length of the last complete list |
| `etag`, `last_modified` | validators for conditional requests |
| `last_sweep_at` | last full listing (paged sources: about daily) |
| `last_probe_at` | last blocked re-probe, or last detection attempt |
| `found_for`, `last_find_at` | the source finder (11.9): what the CSV said when it found a source; its last look |
| `evidence_first_at`, `evidence_last_at`, `created_at`, `updated_at` | |

**`seen_jobs`**: every job id ever seen, per company. Primary key `(company_id, job_id)`. This is the memory
behind "new only".

| Column | Meaning |
|---|---|
| `title`, `posted_at`, `group_key` | as last listed |
| `first_seen_at`, `last_seen_at` | |
| `state`, `closed_at`, `miss_count` | `open` or `closed`; consecutive complete lists that lacked the id |
| `is_old` | 1 when recorded during a first look or dated before the baseline: never shown by the normal path |
| `title_matched` | `NULL` = never screened; 0 = title matched no role; 1 = matched |
| `stage` | `baseline`, `seen`, or the last screening stage reached: `title`, `location`, `details` |

**`jobs`**: only jobs that passed the title and are not clearly outside the US, shown or hidden. Unique
`(company_id, job_id)`. `jobs.id` is the id the dashboard and the API use.

| Column | Meaning |
|---|---|
| `url`, `title`, `role`, `role_keyword` | |
| `locations`, `countries` (JSON lists), `location_status` | only the US locations when the status is `us` |
| `workplace`, `employment_type`, `department`, `posted_at` | |
| `first_seen_at`, `last_seen_at`, `updated_at` | `updated_at` drives the dashboard's change polling |
| `last_checked_at` | last liveness check of the job's own page |
| `group_key`, `ats_group_key`, `source_family` | Part 7.11; the adapter family |
| `facts_json` | the whole `Facts` object |
| `min_years`, `max_years`, `sponsorship`, `us_person_only` | copies of facts for filtering |
| `ai_state`, `ai_model`, `ai_attempts` | |
| `details_fetched` | 0 = the description still has to be fetched (the background step's queue) |
| `shown`, `hidden_reasons`, `labels` (JSON lists) | the decision |
| `us_person_hidden` | 1 when hidden only for "US persons only" |
| `description_compressed` | zlib; kept **only while the job is shown and open** |
| `extra` | what the adapter needs to ask about this job again |
| `backfilled` | 1 = shown through an exemption; such a job is never hidden again as "old" and sorts by its own date |
| `state`, `closed_at` | |

**`detection_evidence`**: up to 20 rows per company from detection attempts.

**`ai_cache`** `(cache_key, prompt_version) -> result_json, model`. **`ai_chain_state`**: one row per chain
entry (health, cool-down, today's calls and tokens).

**`title_verdicts`** `(core) -> role, unsure, source ('ai' or 'user'), model, sample, decided_at`.
**`title_pending`** `(core, company_id, job_id) -> title, queued_at, attempts`.

**`runs`**: one row per cycle (`kind = 'cycle'`): `started_at, finished_at, duration_s, requests,
not_modified, companies_checked, new_jobs, matches, errors, deadline_hit, carried_over (JSON list of company
ids), notes`.

**`settings`** and **`ui_state`**: key, JSON value, `updated_at`. Appendix B lists every key.

**`zytheq_outbox`**: Part 20.

## 17.4 The repository (`repo.py`)

`Repository(db)` holds **every** SQL statement of the app (longer ones live in `queries.py`). Conventions:

- `now` is always passed in, so callers control the clock.
- Each public method is one transaction. `with repo.transaction():` groups several into one.
- Rows for the pipeline carry `datetime` objects; rows for the dashboard (`FeedRow`, `CompanyHealth`,
  `RunRow`) carry ISO strings and serialise straight to JSON.
- Three run-time attributes sit on the object and are read all over the pipeline: `show_posted_since`,
  `first_look_window`, `title_ai` (set by `AppRuntime.create`).

Row types: `CompanyRow` (`to_source()`, `conditional_state()`), `JobUpsert` (`from_pipeline(...)`),
`JobRow` (`to_listing()` rebuilds a `JobListing` with its `extra`; `company_baseline_at` reads as `None` for
a backfilled job, which is what protects such jobs in every caller of `decide()`), `FeedRow`, `GroupMember`,
`JobDetail`, `CompanyHealth`, `RunRow`, `ChainEntryState`, `OutboxRow`, `SeenTitle`, `SyncResult`,
`SeenResult`, `ClosureResult`, `FeedFilters`.

Methods by area:

| Area | Methods |
|---|---|
| company sync | `upsert_companies_from_csv_rows`, `get_company`, `get_company_by_key`, `list_companies` |
| who is due | `due_companies`, `baselining_companies`, `companies_due_sweep`, `reprobe_candidates`, `companies_needing_detection` |
| company writes | `set_company_status`, `set_company_ats`, `set_delayed_source`, `mark_probed`, `mark_swept`, `start_baselining`, `complete_baseline`, `record_attempt_success`, `record_attempt_failure`, `add_evidence`, `get_evidence` |
| seen ids | `get_seen_ids`, `get_open_seen_ids`, `count_open_seen`, `has_missed_open`, `record_seen`, `reopen_jobs`, `mark_screened`, `unmatched_titles` |
| backfill | `backfill_scan`, `backfill_candidates`, `backfill_company_ids`, `unscreened_seen_from` |
| closing | `apply_closure`, `mark_missing`, `close_jobs`, `purge_closed_older_than` |
| jobs | `insert_or_update_job`, `set_job_facts`, `set_job_decision`, `request_details`, `get_job`, `get_job_by_source_id`, `open_jobs`, `job_descriptions`, `jobs_awaiting_details`, `jobs_without_years`, `jobs_unread`, `ai_queue`, `ai_queue_length`, `jobs_due_liveness`, `mark_jobs_checked`, `count_matches` |
| titles | `title_verdicts`, `put_title_verdicts`, `queue_titles`, `pending_title_cores`, `count_title_pending`, `take_title_pending`, `bump_title_attempts`, `list_title_verdicts`, `title_verdict_counts` |
| AI | `get_ai_cache`, `put_ai_cache`, `get_chain_states`, `save_chain_state`, `add_chain_usage` |
| runs | `add_run`, `update_run`, `mark_interrupted_runs`, `last_run`, `running_run`, `recent_runs` |
| settings | `get_setting`, `set_setting`, `get_filter_settings`, `set_filter_settings`, `get_ui_state`, `set_ui_state`, `get_last_visit_at`, `set_last_visit_at`, `get_last_filters`, `set_last_filters` |
| feed | `feed`, `feed_stamp`, `job_detail` |
| Zytheq | the `outbox_*` methods and `group_job_pks` (Part 20) |
| health | `company_health`, `health_summary`, `coverage_export_rows`, `evidence_export_rows` |

Things worth knowing about single methods:

- **`insert_or_update_job`** is an upsert on `(company_id, job_id)`. On update it keeps `first_seen_at`,
  never downgrades facts, AI fields or `details_fetched` when the call omits them, keeps `backfilled` once
  set, reopens a closed row, and stores the description only when `shown`; a hidden job's stored description
  is cleared.
- **`set_job_decision`** applies a new decision and **drops the description when the job stops being shown**.
  That is why a job that becomes visible again after a settings change needs `request_details`.
- **`record_seen`** returns `SeenResult(new_ids, old_ids, reopened_ids)`; the pipeline does not use the
  return value today (it works out candidates itself beforehand).
- **`record_attempt_failure`** implements the cool-off ladder and the two-hour rule (Part 7.9).
- **`feed(filters)`** runs `FEED_SQL`: open jobs that are shown (or hidden only for "US persons only" when
  `include_us_person`), collapsed by `group_key` to the earliest-seen member, newest first. "Newest" is
  `first_seen_at`, except for backfilled jobs, which sort by their own `posted_at`. Of `FeedFilters`
  the dashboard passes only `include_us_person=True` and `updated_since`, and automatic sending `first_seen_after`; all other
  filtering is in the browser, or for automatic sending in `feed_filter.py`.
- **`feed_stamp`** returns `{"count", "last_change"}` for cheap polling: the number of visible jobs and the
  greatest `updated_at`.
- **`company_health`** is the per-company table (companies in the CSV, problems first) with the count of
  shown open jobs per company (`matches`).

## 17.5 What is deliberately not stored

- No description for hidden or closed jobs.
- Nothing at all in `jobs` for titles that match no role or jobs entirely outside the US (only the id and
  title in `seen_jobs`).
- No key, no Zytheq address.

---

# Part 18. The web layer: every API route (`src/jobportal/web/`)

## 18.1 The app (`app.py`)

`create_app(deps)` builds a FastAPI app with no docs pages. Around every request:

- `TrustedHostMiddleware`: only `127.0.0.1`, `localhost`, `[::1]` (and `testserver`) as the Host header.
- A guard that refuses any request that is not GET, HEAD or OPTIONS when its `Origin` header names another
  host (answer 403, "cross-origin request refused"). A page on another site therefore cannot change settings
  or start a check.
- Response headers: `Content-Security-Policy: default-src 'self'; img-src 'self' data:; frame-ancestors
  'none'; base-uri 'none'; form-action 'self'`, `X-Content-Type-Options: nosniff`, `Referrer-Policy:
  no-referrer`.
- `/static/*` is served with `Cache-Control: no-cache` (the browser revalidates every time, so after
  `update.bat` the page and its scripts always match).
- Gzip for answers over 1 KB.
- MIME types for `.js`, `.css`, `.svg`, `.woff2` are set explicitly, because Windows reads them from the
  registry, where `.js` is sometimes `text/plain`.

**The Content-Security-Policy forbids inline scripts and inline styles.** No `<script>` with code in the
HTML, no `style="..."` attributes, no `onclick="..."`. Setting `element.style.x = ...` from a script file is
allowed and is used.

`deps.py` defines `Deps`: what the web layer gets from the rest of the app (`repo`, `config` paths,
`scheduler_status`, `request_run_now`, `ai_chain_status`, `apply_settings_change`, `retest_ai_entry`,
`zytheq_status`, `zytheq_candidates`, `zytheq_wake`, `logos_dir`). `wiring.py::build_deps` creates the real ones.
`call_maybe_async(fn, *args)` runs a plain function in a worker thread and awaits an async one.
A dependency that is `None` means "that part does not exist" (for example `retest_ai_entry is None` = no AI
chain, which the status reports as `ai_enabled: false`).

## 18.2 Pages (`routes_pages.py`)

| Path | File |
|---|---|
| `/`, `/index.html` | `static/index.html` (Feed) |
| `/job`, `/job.html` | `static/job.html` (expects `?id=<jobs.id>`) |
| `/settings`, `/settings.html` | `static/settings.html` |
| `/health`, `/health.html` | `static/health.html` |

## 18.3 Feed and status (`routes_feed.py`), all under `/api`

**`GET /api/feed`** returns the whole feed once. ETag from the feed stamp; `If-None-Match` gives 304.

```json
{
  "stamp": {"count": 812, "last_change": "2026-12-12T09:15:02Z"},
  "rows": [ { ...FeedRow... } ],
  "run_id": 431, "running": false, "next_run_at": "...", "interval_minutes": 15.0,
  "last_started_at": "...", "last_finished_at": "...", "last_duration_s": 612.4,
  "last_deadline_hit": false, "first_look": {"done": 3790, "total": 3806}
}
```

A feed row (`FeedRow` through `schemas.feed_row_json`):

| Field | Meaning |
|---|---|
| `id` | `jobs.id` of the representative posting (the earliest seen in its group); used for `/job?id=` |
| `group_key` | identity of the row in the browser |
| `company_id`, `company_name`, `company_groups`, `ats_type`, `is_delayed_source` | |
| `title`, `url`, `role`, `role_keyword` | |
| `locations` | merged over the postings of the group |
| `member_count`, `members` | `members` is `[[id, url, [locations]], ...]`, sent only when the row stands for several postings |
| `workplace`, `employment_type`, `min_years`, `max_years`, `sponsorship` | |
| `labels`, `ai_state`, `location_status` | |
| `us_person_hidden` | true = hidden only for "US persons only"; the browser shows it when that flag is ticked |
| `posted_at`, `first_seen_at` | ISO strings; `first_seen_at` against the last visit decides the NEW mark |

**`GET /api/changes?since=<last_change>&count=<count>`** is polled every 20 seconds. Both values are compared
because a job that closes lowers the count without raising `last_change`. Unchanged:
`{"changed": false, ...run info}`. Changed: `{"changed": true, "full": false, "rows": [changed rows],
"keys": [every current group_key]}`; the browser merges the rows by `group_key` and drops rows whose key is
gone. With no usable `since`: `"full": true` and all rows.

**`GET /api/job/{id}`**: every field of `JobRow` (Part 17.4) except the adapter's `extra` and the description
text, plus `facts` (the whole facts object), `fact_rows` (one per fact field: `field, value, evidence, source,
model, unsure`), `members` (`[{id, url, locations}]`) and `all_locations`. 404 when the id does not exist.
The Job page shows the facts and the sentences they were read from, not the full description; the stored
description is available through `POST /api/descriptions`.

**`POST /api/descriptions`** `{"ids": [jobs.id, ...]}` (at most 500): `{"descriptions": {"<id>": "text"}}`.
Jobs without a stored description are simply missing. Used by Export.

**`GET /api/status?since=<visit marker>`** is polled every 20 seconds from every page (the header pill):

```json
{
  "server_now": "...", ...run info as above...,
  "new_count": 14, "blocked": 61, "ai_unhealthy": 0, "ai_enabled": true,
  "registry_error": false, "consecutive_deadline_hits": 0, "many_errors": false,
  "level": "ok", "headline": "Running normally", "reasons": []
}
```

The verdict (`_verdict`), in this order:

1. `down` "Not running": no check started for more than two intervals and none is running.
2. `attention` "Needs attention", with one reason each for: an AI model is unhealthy; the company file could
   not be loaded; the last three checks all ran out of time (not counted during a first look); the last
   check had many errors (at least 10 and at least a quarter of the companies checked).
3. `first_look` "First look in progress": some working companies have not finished their first look.
4. `ok` "Running normally".

## 18.4 Settings (`routes_settings.py`)

**`GET /api/settings`**:

```json
{
  "settings": { "roles": {...}, "experience_min": 3, "experience_max": 6,
                "experience_mode": "open_ended_show_all", "job_types_shown": [...],
                "hide_no_sponsorship": false, "show_us_person_only": false },
  "role_order": [...], "experience_modes": [...], "employment_types": [...],
  "info": { "companies_csv": "<path>", "ai_chain_yaml": "<path>", "app_yaml": "<path>",
            "companies_loaded": 3806, "companies_total": 6862, "registry_row_problems": 0,
            "registry_ok": true, "registry_fatal": null, "registry_loaded_at": "..." },
  "role_counts": {"software_engineer": 512, ...}
}
```

**`PUT /api/settings`** takes the settings object (or the whole GET wrapper). `_check_shape` rejects unknown
keys and oversized lists (at most 300 phrases of 120 characters per list); `FilterSettings.from_json`
validates types. Errors answer 422 with the message. On success it runs `apply_settings_change` (Part 6.4)
and answers like the GET plus `"applied": {rechecked, changed, refetch_queued, details_requested,
roles_changed, run_requested}`.

**`GET /api/titles?q=&role=&limit=&offset=`**: stored title verdicts, newest first. `role` is empty (all),
`none`, or a role key. Answer: `{"rows": [{core, role, unsure, source, model, sample, decided_at}], "total",
"counts": {role: n}, "waiting": <distinct cores queued>, "enabled": <AI titles on>, "roles": [...]}`.

**`PUT /api/titles`** `{"core": "...", "role": "<role key or empty>"}`: the owner's own verdict. Stored with
`source = "user"` (final), put into memory, then `apply_settings_change(..., rescreen_titles=True)` so shown
jobs that no longer match are hidden and unmatched titles that now match are queued. Answer
`{"ok": true, "changed": n, "queued": n}`.

**`GET /api/ui-state`**: `{"last_filters": {...}, "last_visit_at": "...", "server_now": "..."}`.
**`PUT /api/ui-state`** `{"last_filters": {...}}` and/or `{"mark_all_seen": true}`. `last_filters` must be a
flat object of scalars or lists of scalars, at most 20,000 bytes.

## 18.5 Health (`routes_health.py`)

**`GET /api/health?tab=&q=&limit=&offset=&sort=&desc=`**:

| Key | Content |
|---|---|
| `scheduler` | `{is_running, next_run_at, interval_minutes}` |
| `summary` | `repo.health_summary`: `companies_total/enabled/disabled`, `by_status`, `by_family`, `matches`, `ai_queue`, `running`, `last_run`, `runs_last_day` (every run row of the last 24 hours), `chain` |
| `companies` | the rows of the requested tab, filtered by `q`, sorted, paged. A row is `CompanyHealth` plus `tab` |
| `company_tab`, `company_counts`, `company_total`, `company_offset`, `company_limit`, `company_has_more` | paging. `company_counts` always covers every company: `{problems, working, not_set_up, all}` |
| `by_source` | per system: `{family, total, working, blocked, needs_review, unsupported, other}`, largest first |
| `matches_today` | shown open jobs first seen since local midnight |
| `found_after` | `{jobs, days, half, most}`: minutes from publication to the feed over 7 days, for half and for nine in ten of the new jobs, from systems that give the exact time (`EXACT_TIME_FAMILIES`). `null` below 5 jobs |
| `registry` | the last load of `companies.csv`: `{ok, loaded_at, rows, fatal, row_problems, errors (first 20)}` |
| `status` | the same object as `GET /api/status` |
| `ai_chain` | the live chain rows (Part 16.2), or the stored state when there is no chain |
| `ai_queue`, `title_queue`, `ai_enabled` | |

Tabs (`company_tab`): `not_set_up` = switched off in the file; `problems` = switched on and either not
`working` or with failures in a row; `working` = the rest. Sort keys: `name, status, reason, source, last_ok,
jobs, matches`.

**`POST /api/run-now`**: asks the scheduler for a check now. `{"ok": true, "result": {"started": true|false}}`.

**`POST /api/health/retest-ai/{entry}`**: re-tests one chain entry (`entry` is `provider/model`, so the path
parameter may contain slashes). 503 when there is no chain, 404 for an unknown entry.

## 18.6 Zytheq (`routes_zytheq.py`, prefix `/api/zytheq`)

Described in Part 20: `GET /state`, `GET /candidates?refresh=`, `POST /send`, `GET /sent?job=`, `GET /outbox`,
`POST /retry`; and for automatic sending (20.8) `GET /presets`, `POST /presets`, `PUT /presets/<id>`, `DELETE /presets/<id>`.

## 18.7 Request bodies

Typed bodies use pydantic models (`schemas.UiStateBody`, `schemas.DescriptionsBody`, `TitleBody`, `SendBody`,
`RetryBody`). A body that does not validate answers 422 in FastAPI's shape
(`{"detail": [{"msg": ...}]}`); routes that raise `HTTPException` answer `{"detail": "text"}`. The dashboard's
`api()` helper turns both into a readable message.

## 18.8 Company logos (`pipeline/logos.py`, `routes_logos.py`)

For every switched-on company **with a `website`** in `companies.csv`, `LogoWorker` asks once for the logo of that website's domain and keeps
the picture in `data/logos/<company id>.<ext>`. Order: Logo.dev (only with `LOGO_DEV_KEY`), Google's icon service, DuckDuckGo's; the next is asked
only when the one before has nothing usable. They are told the domain, nothing else. One request a second (`GAP_S`), 100 companies a pass
(`BATCH`), first pass 20 seconds after start, then an hour's rest when nothing is left (`IDLE_S`).

- Refused: under 32 pixels wide, under 100 bytes, over 300,000 bytes. Then an empty marker `<id>.none` is written and the company is asked again after
  30 days (`RETRY_DAYS`).
- A service that cannot be reached stops the worker for 15 minutes (`DOWN_PAUSE_S`) and marks nothing.
- The first time a Logo.dev key is present, all pictures are thrown away once and fetched again (`logodev.flag` remembers that). A refused key is
  logged and ignored until the next start.
- `GET /api/logos` gives `{"ids": [...]}` (listed at most once a minute); `GET /api/logo/{id}` gives the picture or 404. The browser never contacts an
  outside site, so the Content-Security-Policy did not change.
- In the browser: `JobsApp.logos.load()` once per page, then `JobsApp.monogram(name, {companyId})`. New pictures show after a reload.
- Most directory companies (`community`) have no `website`, so they keep the letter tile. Logo.dev's free plan asks for a visible link to it; the
  dashboard shows none.

---

# Part 19. The dashboard: pages, scripts, styles (`src/jobportal/web/static/`)

Rebuilt from scratch on 2026-12-13. Plain HTML, CSS and JavaScript (ES2020). No framework, no bundler, no build step: a file saved
is a file served. Each page is one HTML file that loads `theme.js` in the head, `style.css` plus one page stylesheet, then
`common.js` and one page script.

| Page | HTML | Scripts after `common.js` | Stylesheet |
|---|---|---|---|
| Feed | `index.html` (`data-page="feed"`) | `places.js`, `export.js`, `zytheq.js`, `autosend.js`, `feed.js` | `feed.css` |
| Job | `job.html` | `zytheq.js`, `job.js` | `job.css` |
| Settings | `settings.html` | `settings.js` | `settings.css` |
| Health | `health.html` | `health.js` | `health.css` |

Lines: `common.js` 1,478, `feed.js` 2,105, `settings.js` 1,106, `health.js` 863, `job.js` 771, `zytheq.js` 656, `export.js` 364,
`autosend.js` 243, `places.js` 194, `theme.js` 92; `style.css` 789, the four page stylesheets 115 to 325 each.

Other files: `icons.svg` (one sprite, used as `<svg><use href="/static/icons.svg#i-name">`) and `fonts/` (Geist and Geist Mono are
loaded; the Instrument Serif files are still there but nothing uses them).

Icon names: `external chevron-right chevron-left chevron-down chevron-up search clock check check-circle x-circle alert block
refresh sun moon monitor copy download filter close flag building pin sparkle arrow-left arrow-right arrow-up info lock plus minus
undo user sliders send tick-box panel-left rows rows-dense inbox more x-small arrow-up-right hybrid id-card`.

## 19.1 Rules every script keeps

1. **No HTML from data.** Every third-party string (titles, companies, locations, reasons, error texts, people's names) goes in through
   `el()` / `textContent`. `innerHTML` is not used anywhere. `el()` ignores `style`, `innerHTML` and `outerHTML` on purpose.
2. **Links** go through `safeUrl` (http and https only) or `extLink` (which adds `target="_blank"` and `rel="noopener noreferrer"`).
3. **No inline styles or scripts** (the CSP forbids them). Widths and similar are set with `element.style.width = ...` from script.
4. Each script is one immediately-invoked function. Scripts talk only through a few globals: `JobsApp` (and the bare names `el, clear,
   safeUrl, extLink, api, pretty, ago, when, fmtDuration, clock, highlightNav`), `JobsTheme`, `JobsPlaces`, `JobsExport`, `JobsZytheq`.
5. Static files are served with `no-cache`, so after `update.bat` a normal reload shows the new version.
6. Script motion (`element.animate`, count-up) checks `JobsApp.reducedMotion()` first.

`el(tag, attrs, ...children)`: `class` takes a string or an array (falsy entries dropped); `text`; `dataset: {...}`; `onclick: fn` and
other `on...` functions; `true` gives an empty attribute; `false`, `null`, `undefined` are skipped, also as children.

## 19.2 `theme.js`

Runs before first paint. `window.JobsTheme`: `getTheme / setTheme` (`system` is the default and follows Windows; `light`; `dark`),
`resolvedTheme`, `getDensity / setDensity` (`comfortable`, `compact`), `onChange(cb)`. Stored in `localStorage` as `jobs.theme` (nothing
stored = system) and `jobs.density`; applied as `<html data-theme>` and `<html data-density="compact">`. Changing the theme crossfades the
page (`document.startViewTransition`, or the class `theme-switching` where that is missing).

## 19.3 `common.js`

- **DOM helpers** (globals): `el`, `clear(node)`, `safeUrl(u)`, `extLink(url, text, opts)`, and `api(path, opts)`. `api` sends an object body as
  JSON, returns the parsed answer, returns `null` for 304, and throws `Error(message)` with `.status` for an HTTP error (the message is the
  server's `detail`) or with `.network = true` when the app cannot be reached.
- **`Fmt`**: every display name and format. Name tables: `ROLE_NAMES`, `GROUP_NAMES` (`community` is "Board directory"), `ATS_NAMES`,
  `WORKPLACE_NAMES`, `EMPLOYMENT_NAMES`, `LOCATION_STATUS_NAMES`, `AI_STATE_NAMES`, `FACT_NAMES`, `SPONSORSHIP_NAMES`, `CLEARANCE_NAMES`,
  `FACT_SOURCE_NAMES`, `COMPANY_STATUS_NAMES`, `CHAIN_STATE_NAMES`, `EXPERIENCE_MODE_NAMES`. **A new role, list, hiring system or status needs its
  name here**, otherwise the raw key shows with its first letter raised. Time helpers: `when`, `whenLong`, `clock`, `ago`, `gutterTime`,
  `dayHeading`, `dayKey`, `fmtPosted`, `untilText`, `lagText` ("seen 23 min later"), `fmtDuration`, `fmtNumber`, `plural`, `experienceText`.
- **`JobsApp`** components: `icon` (scaled by `UI_SCALE`), `chip`, `chips.*`, `removableChip`, `monogram(name, {companyId})` (the logo, or a neutral
  letter tile), `logos.load()` / `logos.has(id)`, `progress`, `splitBar`, `skeleton...`, `segmented`, `densitySwitch`, `tabList`, `popover`, `slide`,
  `roll`, `toast`, `saveBar`, `warnOnLeave`, `copyText`, `debounce`, `debouncedSaver`; run helpers `runNotes`, `runTone`, `verdictInfo`; `ready(fn)`.
  - `popover(anchor, build, {role: "menu" | "dialog", label, class, onClose})`: a small panel under a button. Esc, a click outside, a scroll
    or a resize closes it; menus get arrow keys. Opening the same anchor again closes it.
  - `slide(container)`: the thumb of a `.seg` or the underline of `.tabs`; it follows `aria-checked / selected / pressed` by itself.
    `segmented` and `tabList` call it already.
  - `roll(node, text)`: sets text; changed digits slide in.
  - `toast(message, {kind: "good" | "problem", ms, action: {label, onClick}})`: bottom right, at most three; problems stay until closed.

**The app bar** is the same block in all four HTML files (change all four): brand, `nav-feed` with the NEW badge, `nav-settings`, `nav-health` with a
dot (hidden when all is well), the status pill (`status-pill`, `status-text`, a ring counting down to the next check) and the theme button
(`theme-btn`). `highlightNav` adds the underline to the current page. Clicking the pill opens a panel (`wireStatusPill`): next check, last check,
first look, reasons, link to Health.

**The status poller** asks `GET /api/status` every 20 seconds on every page: the pill text ("Checked 4 min ago · next in 11 min", "Checking now",
"First look: 3,100 of 3,806 companies", "Last check 40 min ago" when nothing finished for 30 minutes, "Can't reach the app. Is it running? Use
start.bat."), the NEW badge, the Health dot, the tab title. Pages subscribe with `onStatus(cb)` and `onMinute(cb)`; `getStatus()` returns the last
snapshot; `setNewCount(n)` lets the feed override the badge.

**The visit tracker** (`JobsApp.visit`) defines NEW. The boundary `visitSince` is kept in `sessionStorage`, so a reload in the same tab keeps the
marks and a new tab starts from the stored last visit (`GET /api/ui-state`). A row is new when `first_seen_at > visitSince`. "Mark all as seen"
and leaving the feed page (`pagehide`) both store "now" (`PUT /api/ui-state {mark_all_seen: true}`). `visit.queueFilters(filters)` saves the
feed's filters, debounced 800 ms.

**`runTone(run)`** colours a check on the Health chart: `running`, `problem` (the cycle itself failed, or more than `max(5, 2% of companies
checked)` failed), `caution` (hit the time limit), `good`. **`runNotes(run)`** turns the run's `notes` into sentences by matching the exact strings of
`pipeline/cycle.py`; change both together.

## 19.4 `feed.js`

**Data flow.** `GET /api/feed` once, then `GET /api/changes` every 20 seconds (6 after a failure), merged by `group_key`. **All filtering, counting and
sorting happen in the browser.** Rows are drawn 200 at a time (`PAGE_SIZE`), more on scroll. A job that arrives while he has scrolled down is
held behind a floating "N new jobs" pill, so the list never moves under the pointer.

| Object | Holds |
|---|---|
| `feed` | `rows` (Map group_key -> row), `stamp`, `run`, `visitSince`, `shown`, `expanded`, `held`, `fresh`, `cursor`, `newOnly`, `railOpen` (drawer), `railCollapsed`, `entered`, and render caches (`...Sig`) |
| `F` | the filters: `role` (Set), `group` (Set), `company`, `workplace`, `jobtype`, `expmin`, `expmax`, `expunstated`, `nosponsor`, `us`, `search`, `place` (Set of place keys), `posted` ("", "1", "3", "7"), `level` (Set), `ats` (Set), `zy` ("", "unsent", "sent", "not:<person id>") |
| `sel` | Set of the ticked rows' `group_key`s; always a subset of what the filters show; not remembered |
| `nodes` | Map from list item key (`r:<group_key>`, `d:<day>`, `rule`) to its element |
| `ui`, `rail` | element references |

**One render** (`render`, through `scheduleRender`): `analyze` -> `pruneSelection` -> `updateRail` (which calls `updateActiveRow` and
`paintFiltersBtn`) -> `updateBar` -> `renderList` (`buildItems`, `reconcile`) -> `updateDock` -> `updatePill` -> `paintHead`.
`reconcile` keeps a row's element while its `sig` is unchanged. **If a row should redraw when something new changes, add it to the `sig` in
`buildItems`.**

**Filtering.** `compile()` turns `F` into a compact form; `failBits(row, c)` returns a bit mask of the filters a row fails (0 = shown). Bits: `US 1,
ROLE 2, GROUP 4, COMPANY 8, WORKPLACE 16, JOBTYPE 32, EXP 64, SPONSOR 128, SEARCH 256, NEW 512, PLACE 1024, POSTED 2048, LEVEL 4096, ATS 8192, ZY
16384`. `analyze()` makes one pass and returns the matching rows plus, per facet, the count with every **other** filter applied, so counts do not
jump when he ticks the facet itself.

**To add a filter** (he has said he wants no more; the same test is needed in `pipeline/feed_filter.py`, 20.8): a field in `F`; a bit in `B`; a line in `resetFilterState`, `readFilters`, `restoreFilters`,
`compile`, `syncRailFromState`; the test in `failBits`; a `section(...)` in `buildRail` and its default in `RAIL_DEFAULT_OPEN`; `activeFacets`, `summaryOf`,
`activeChips`, `openActiveSections`; and with counts, a map in `analyze` and an update in `updateRail`.

**Derived values, cached on the row:** `levelOf` (`intern`, `junior`, `mid` = "Level not stated", `senior`, `staff`, `lead`, from the title's words);
`postedTime` (the job's own date, else first seen; a day-only date counts as the end of that day); `JobsPlaces.placesOf`.

**Sorting:** `first_seen_at`, newest first, then id. The server's special order for backfilled jobs is not what the page shows.

**The page, top to bottom.**

- **Page header** (`paintHead`): "Feed" and one sentence, "6 new since 3:45 am · 23 open matches".
- **Toolbar** (`buildBar`, sticky): panel toggle, search, All / New, Mark all as seen, count, **Export**, **Auto-send** (only when Zytheq is set
  up; the badge counts the saved filters that are on; `openAuto` hands `readFilters()`, `filterWords()` and `lastWeekMatches()` to `autosend.js`; at
  1343 px and narrower only its icon), **Outbox** (once Zytheq is set up or was used; badge red for failed, neutral for waiting), density switch.
- **Role row** (`buildRoleRow`): five toggle chips; none on means all. **Active chips** (`updateActiveRow`): one removable chip per other filter
  that is on, and Clear all.
- **Filter panel** (`buildRail`): Job (Location, Workplace, Job type, Level, Experience, Posted within); Eligibility (two ticks, always open);
  Company (Company, Company list, Applicant system); Workflow (Sent status, only with Zytheq). Sections fold and show their value when closed.
  `[` hides the panel on wide windows; at 1231 px and narrower it is a drawer (`narrowQuery` in the script, `@media` in `feed.css`).
- **List card**: heads with a select-all box (`buildHead`), day headings with counts, rows, and a line "9 new above · since ..." where the new
  rows end.
- **Bulk bar** (`buildDock`): appears with the first tick: count, Select all N, Clear, Export, Send to Zytheq.
- **Under the card**: the key list.

**A row** (`makeRow`; the skeleton `feedSkeleton` and `buildHead` must keep the same columns):

```
| tick | logo  Title of the job  (spinner while the AI reads)  (? role unsure) | Posted | Type | Experience | Sent to | Seen | open |
|      |       Company · [workplace icon][visa icon][flag] Place +2            |
```

- The whole row is tinted by role: `data-role` on the row gives `--role-tint` and `--role-tint-hover`. There is no role column.
- NEW = one ember bar on the left edge (`.is-new`). No outline, no orange dots, no orange times.
- Workplace icon: `monitor` remote, `building` on-site, `hybrid` hybrid; none when unknown. Visa icon `id-card`: green sponsors, red does not,
  grey not stated. A `flag` in amber: US persons only, or clearance preferred. All three have tooltips.
- Posted is the job's own date (`J.postedDay`: Today, Yesterday, 8 Dec; the tooltip has the time when the board gives one; a dot when it
  gives no date). Seen is when the app found it.
- Experience: "5+ yrs"; "5+ yrs preferred" when it is no requirement; a dot when there is none, whose tooltip says "not stated" or
  "Description not read yet".
- Company-list names (Fortune 500 and so on) are **not** shown in rows; he asked for them to go.
- The title and a click on the row open the Job page. The arrow at the end, or Enter, opens the company's posting.
- Columns drop by the card's own width (container queries): Sent to under 1232 px (a dot after the title replaces it), Type under 1008 px, card
  layout under 806 px. Compact density puts company beside the title and hides the place.

**States** (`describeState`, `buildPanel`): first look in progress (with a bar), no matching jobs yet, nothing new, no jobs match; ten skeleton rows
while loading; an error panel with Try again; a banner and a faded list while the app cannot be reached.

**Keys** (`onKeydown`; ignored while a `<dialog>` is open or while typing): `/` search, `n` new only, `[` filter panel, `j` / `k` or arrows move, `Enter`
opens the posting, `d` opens the Job page, `x` ticks, `Esc` clears search / closes the drawer / clears the ticks.

**Selecting.** `onPickClick` (Shift+click takes the range), `togglePick`, `selectAllShown` (every row the filters show, not only the drawn ones),
`pruneSelection` (a row the filters hide loses its tick), `selectedRows`, `postingFor(row)` (with the Location filter on and several postings
behind the row, the one in a filtered place is sent), `sendSelected`, `exportSelected`, `clearSelection`.

**Coming back from the Job page.** `jobs.feedOrder` (ids of the filtered list, at most 2,000, for Previous / Next) and `jobs.feedView` (`{scrollY,
shown, cursor, newOnly}`) are written to `sessionStorage` when the feed is left. The view is restored on a back navigation. (`jobs.feedRestore` is
also read, but nothing sets it.)

## 19.5 `places.js`

`window.JobsPlaces = { NONE, placesOf, keysOfLocation, isState, stateCode, label }`. It reads US states and cities out of free location text for the
Location filter. Keys: `s:CA` for a state, `c:CA:san francisco` for a city, `s:--` (`NONE`) for a US location that names no state. It has its own
tables. It is best effort: what it cannot place goes into "US, state not given". It decides nothing about whether a job is shown.

## 19.6 `export.js`

`window.JobsExport = { open(rows, ctx) }`. A `<dialog>` with field tiles (title, company, location, link, role, level, workplace (key `arrangement`),
job type, experience, visa, posted, first seen, company lists, notes, job description) and a format (CSV for Excel with a byte-order mark, text,
JSON), then Download or Copy. Quick picks: "Links only" and "Everything, for Excel". Everything is built in the browser from the rows the feed
holds; only descriptions are fetched (`POST /api/descriptions`, 200 ids a request, with a progress line). A CSV cell is cut at 32,000 characters. The last
choice is kept in `localStorage` (`jobs.export`). `ctx` carries `level(row)` and `what`, the words for the rows ("the jobs you ticked").

## 19.7 `zytheq.js`

Part 20.4.

## 19.8 `job.js`

`GET /api/job/<id>`; best effort `GET /api/settings` (to word the reasons), Zytheq marks, the logo list. `render` draws, in order:

- `topRow`: "Feed" back button; Previous / Next with "4 of 23".
- `headBlock`: a card with logo, company, its lists, "New"; the title; a line with role, place, posted, "seen ... later"; on the right the actions
  (`actionNodes`): **Open posting**, **Send to Zytheq** ("Send again" once sent), Copy link. `compactBar` is a slim copy that appears when the card has
  scrolled away.
- `banners`: closed; flagged US persons only; not read yet.
- Left column: `summaryStrip` (Workplace, Job type, Experience, Visa, each with its source), then side by side `screeningSection` (what failed or needs
  a look first; the passed checks fold into "7 checks passed") and `evidenceSection` (each fact with the sentence it was read from).
- Right column, sticky: Sent to (`paintZy`), `locationsCard`, `recordCard` (dates, applicant system, ids that copy on click).

Screening and Evidence stand under each other at 1567 px and narrower; the right column moves below at 1231 px and narrower. The page does **not** show
the full description; it links to the posting. Keys: `Esc` or `Backspace` back, left / right arrows previous / next, `Enter` opens the posting. Back
uses `history.back()` when the tab came from the feed (`sessionStorage` `jobsBackToFeed`), so filters and scroll position return.

## 19.9 `settings.js`

A section list on the left (`setupScrollSpy`), sections on the right, in two columns on windows wider than 1455 px:

- **Roles** (`buildRoleTabs`, `buildRole`, `buildGroup`): one tab per role; include and exclude phrases side by side as chips in a box. Enter or comma adds,
  pasted lines add several, Backspace twice removes the last, a duplicate flashes. Unsaved chips have an ember edge; removed phrases are listed with
  Undo. Conditions that cannot be edited here are shown as a note.
- **AI titles** (`buildTitles`, `titleRow`): a table of the stored verdicts, search, role filter, 50 a page. Changing a role saves at once.
- **Experience** (`buildExperience`, `paintExperience`): the range, three modes, one preview row of examples. `minimumShown` and `rangeShown` repeat the rule
  of `pipeline/decision.py`; keep them the same.
- **Job types** (tiles), **Visibility** (two switches), **Files** (paths with copy, how the last load of the company file went).

`draft` is what the page shows, `saved` what the server has; `dirtyParts` drives the dots, `countChanges` the save bar. Everything except AI titles is saved
together (`doSave`, `PUT /api/settings`); leaving with unsaved changes asks first. `collect()` builds the exact body; `include_requires` and
`exclude_unless` go back exactly as the server sent them. A 422 message is put next to its field (`applyServerError`).

## 19.10 `health.js`

One loader fetches `GET /api/health` for the selected tab, search text and sort; at start, every 30 seconds, when the tab returns to the front, and when the
poller sees a new run state. Each part is drawn by one function through `paint(name, key, fn)`, which skips it when its input did not change, so a refresh
never resets the tab, search, scroll or focus, and never replays the entrance motion (`S.entered`).

Parts: `renderVerdict` (status row with reasons), the button **Run check now** (`POST /api/run-now`), `renderTiles` (one strip: Companies, First look, Last check
against the 13-minute limit, In your feed, Posted to found, AI reading; six in one row while the first look runs), `renderChecks` (`strip` chart of 24 hours coloured by `runTone`, `runsTable`), `renderSources`
beside `renderAI` (model, state, calls, tokens, Retest), `renderCompanies` (tabs Problems / Working / Not set up / All, search, sortable, 100 rows at a time).

## 19.11 Styles: the design system (`style.css`)

A calm, dense work surface. It replaced the "night desk" look (glow, glass, gradients, serif) because the product should also look right to companies
that apply on behalf of candidates. `docs/UI-UX-HANDOFF.md` is the plan it was built from; **this part is what is actually there**, including his later edits,
so the plan does not need to be read.

- **Colours, with their values** (dark / light): `--bg` #0C0C0E / #F7F7F8, `--surface` #131316 / #FFFFFF, `--surface-2`, `--surface-3` (hover, chips), `--border`,
  `--border-strong`, `--text` #EDEDF0 / #16161A, `--text-2`, `--text-3` (labels), `--text-4` (decorative), `--on-ink` (text on a `--text` fill).
  Shadows `--e1` to `--e3`. No gradients, no blur.
- **Ink is the primary colour**: primary buttons, ticked boxes, the active tab, the bulk bar and toasts are `--text` with `--on-ink`.
- **Ember** `--accent` #FF8F45 / #C2410C means **new or live** and nothing else: the left bar of new rows, new counts, a running check, unsaved marks, the focus
  ring. `--good`, `--caution`, `--problem` mean only that. `--ai` (violet) marks AI. Each has a `-soft` fill.
- **Roles** (`[data-role]` sets `--role-color`, `--role-tint`, `--role-tint-hover`): product purple, analyst teal, AI pink, software blue, security lime. The tints are
  **solid colours chosen per theme**, not a blend; he found blending looked wrong in one theme or the other. Values, normal / hover:

| Role | Dark | Light |
|---|---|---|
| `product_manager` | #2a2147 / #342a5a | #E8E0FC / #DACEF9 |
| `business_analyst` | #123a36 / #17493f | #D6F3EE / #C3EBE4 |
| `ai_engineer` | #40213a / #512947 | #FADCEC / #F6C9E1 |
| `software_engineer` | #172e4a / #1d3a5d | #D9E9FD / #C5DDFB |
| `cybersecurity` | #313a15 / #3d481b | #E4F0C4 / #D6E7A8 |

- **Every theme colour is defined three times**: the dark base, `[data-theme="light"]`, and the `prefers-color-scheme: light` copy for `system`. Change light in
  both light blocks.
- **Scale**: every px size, breakpoints included, was multiplied by 1.12 once. Body text is 15.5 px, `--appbar-h` 58, `--toolbar-h` 54, `--ctl-h` 36, `--rail-w` 296.
- **Width**: pages use the whole window (`--page-max` and `--content-max` are `none`). He does not want empty margins.
- **Type**: Geist; Geist Mono for ids and times. Sentence case, no uppercase except the filter group names.
- **Motion**: `--dur-1` to `--dur-5` (90 to 480 ms), `--ease-out / in / in-out / pop`. Page changes crossfade and the nav underline and job title glide
  (`@view-transition`). The reduced-motion block is at the end of the file.
- **Components**: `.btn` (`--primary --quiet --danger --sm --icon`), inputs, checkbox, radio, `.switch`, `.seg`, `.tabs`, `.chip`, `.status` (dot and word), `.badge`, `.pop`,
  `.menu`, `[data-tip]` (tooltip; `data-tip-pos="up"` or `"left"`), `.table`, `.card`, `.sec-head`, `.banner`, `.empty`, `.progress`, `.skeleton`, `.spinner`, `.toast`, `.savebar`,
  `<dialog class="dlg">`. Page stylesheets hold only what belongs to one page.

---

# Part 20. Zytheq: sending chosen jobs out

## 20.1 What Zytheq is

Zytheq is the owner's other project: a Chrome extension that fills in job applications for a few candidates.
It lives in another repository and is built by **another chat**. This chat has never seen its code. The two
sides talk through documents he carries between the chats:

| Document | From | Where |
|---|---|---|
| `ZYTHEQ-HANDOFF.md` | the Zytheq chat: what its inbox accepts, seven questions | not in this repository (he uploaded it) |
| `docs/ZYTHEQ-REPLY.md` | this chat: answers, the exact request body, sending rules, four requests | in this repository |
| `ZYTHEQ-ANSWERS.md` | the Zytheq chat: the four requests are built; volume warning | not in this repository; the content that matters is in 20.6 |
| `docs/zytheq-ui/` | this chat: a UI and UX plan **for Zytheq**, with the portal's stylesheet and reference screens | in this repository; not used by the portal itself |

He said on 2026-12-09 that the sending works on his PC and that he wants nothing more on the portal side. On 2026-12-28 he
asked for the automatic part (20.8).

## 20.2 The rule

A job leaves the PC only because he ticked it (or pressed the button on its page), chose who it is for, and pressed
Send, **or** because it matches a filter he saved for a person and turned on (20.8, his wish of 2026-12-28). Nothing is
sent without one of the two. The portal never applies to anything.

The inbox address holds a key and is a secret. It comes from `.env` (`ZYTHEQ_INBOX_URL`). It is never stored
in the database, never sent to the browser, never logged (`logging_setup` redacts the whole address and the
key on its own), and the error texts kept in the outbox name a status code or an error class, never the
address. In `zytheq.py` an `httpx` exception is never turned into text with `str(exc)`, because that text can
contain the address; only the exception's class name is used.

## 20.3 The portal side (`pipeline/zytheq.py`, `web/routes_zytheq.py`, table `zytheq_outbox`)

**Set-up.** `inbox_from_env(env)` returns `(Inbox, "")`, or `(None, "")` when the variable is absent, or
`(None, problem)` when it cannot work: not a web address, not `https`, or **no `key` parameter in the query**.
Without an inbox there is no worker, and the send window shows the problem text or the set-up steps.

**The id.** `job_key(job, company)` = `<system>:<board id>:<the source's own job id>`, for example
`greenhouse:stripe:6543210`. It stays the same for the life of the posting, also if the database is rebuilt
(`jobs.id` would start again at 1, and `group_key` changes once when a description is first read, so neither
of those is used). Longer than 200 characters: cut and completed with a hash.

**The request body** (`build_body`), one per posting and person:

```json
{
  "id": "greenhouse:stripe:6543210",
  "search": "Software Engineer",
  "destination": "<candidate id>",
  "primary": {"title": "...", "company": "...", "url": "https://...", "salary": null},
  "more": {
    "description": "...", "description_state": "full | cut | not_read_yet | none",
    "location": "A; B", "locations": ["A", "B"],
    "other_postings": [{"url": "https://...", "locations": ["..."]}],
    "workplace": "...", "job_type": "...", "min_years": 3, "max_years": null,
    "sponsorship": "...", "citizens_only": false, "us_persons_only": false, "clearance": "none",
    "facts_state": "read | ai_still_reading | not_read_yet",
    "posted_at": "...", "first_seen_at": "...",
    "role": "software_engineer", "role_matched_by": "software engineer",
    "department": "...", "notes": ["label", "..."], "company_lists": ["fortune500"],
    "source_system": "greenhouse", "source_job_id": "6543210", "sent_by": "jobportal"
  }
}
```

- `primary.url` must be `https` (`https_url` rewrites a plain `http` address; a job with no usable address is
  not sent and counted as `no_link`).
- `primary.salary` is always `null`: the portal does not read pay.
- The description is cut at 30,000 characters (`description_state: "cut"`).
- One feed row is one inbox job. The other places of the same job go in `more.other_postings` (at most 30).

**Queueing** (`queue_jobs(repo, job_ids, candidates, now, force=False)`, called by `POST /api/zytheq/send`
in a worker thread). For each chosen posting it loads the job with its description, builds the body, and
writes one outbox row per person. It returns `QueueResult(queued, requeued, already, missing, no_link, held,
jobs)`:

- a job that is already waiting or sent for a person is left alone (`already`), **also when it was sent as
  the same job in another place**, unless `force`;
- a failed row for the same job is replaced;
- a job chosen before its description was read is **held** (`hold_until` = now + 40 minutes): the worker
  sends it as soon as the description is stored, or at that time without one;
- closed or missing jobs are counted as `missing`.

Limits: 2,000 jobs and 10 people per request (`MAX_JOBS_PER_SEND`, `MAX_CANDIDATES_PER_SEND`). The browser
asks a second time above 200 jobs (`CONFIRM_ABOVE`).

**The worker** (`ZytheqWorker`): its own asyncio task with its own `httpx` client (no redirects followed,
the app's User-Agent). It is **not** part of the fetch cycle and does not use `PoliteFetcher`: robots.txt and
host pacing are about other people's sites, and this is his own endpoint. `once()` takes up to 25 due rows,
oldest first, one request at a time with a quarter of a second between them (about 4 a second).

What each answer does (`_deliver`):

| Answer | Row | Worker |
|---|---|---|
| 2xx (unless the body says `"ok": false`) | `sent`; `assigned` and `duplicate` from the answer are stored; the stored body is emptied | problem text cleared |
| 400, 413, 422 | `failed` at once ("Zytheq refused this job (HTTP 422: ...)") | |
| 401, 403, 404, 405 | stays `waiting`, **no try counted** | paused 15 minutes; the dashboard shows "Zytheq refused the key (HTTP 401). Check the ZYTHEQ_INBOX_URL line in the .env file, then stop and start the app." |
| no answer at all | stays `waiting`, no try counted | paused 30 seconds, doubling up to 15 minutes |
| 429, 5xx | a counted try | paused 30 seconds |
| anything else | a counted try | |

Counted tries follow the ladder `RETRY_S`: 30 s, 2 min, 10 min, 30 min, 1 h, 3 h, 6 h; after that the row is
`failed`. A row older than an hour is sent only if its posting is still open; otherwise it fails with "The
posting closed before it could be sent." Once a day the worker tidies the outbox (`outbox_purge`: sent rows
older than 90 days whose job is gone, failures older than 60 days).

`candidates(force)` reads the people with a `GET` on the same address (`{"candidates": [{"id", "name"}]}`)
and keeps the list for 5 minutes.

**Routes** (`/api/zytheq/...`):

| Route | What |
|---|---|
| `GET /state` | `{enabled, problem, paused, env_name, counts: {waiting, sent, failed}, limits: {jobs, candidates, confirm_above}}` |
| `GET /candidates?refresh=1` | `{candidates: [{id, name}]}`; 503 when not set up, 502 with a readable text when the inbox cannot be read |
| `POST /send` `{job_ids: [jobs.id], candidates: [{id, name}], force}` | writes the outbox, wakes the worker; answers the `QueueResult` fields plus `counts`. **Nothing leaves the PC in this call** |
| `GET /sent?job=<id>` | the marks for feed rows, with an ETag: `{...state, counts, candidates: {id: name}, rows: [[jobs.id, group_key, candidate id, "w"/"s"/"f", flag, sent_at]]}`. Flag `h` = waiting for the description, `u` = sent but Zytheq did not know the person |
| `GET /outbox` | `{failed: [...], waiting: [...], sent: [...latest 50]}` for the outbox window |
| `POST /retry` `{ids: [...] or null}` | failed rows back to waiting (all, or the given ones), every waiting row due now, worker woken |

## 20.4 The browser side (`zytheq.js`, used by the feed and the Job page)

`window.JobsZytheq = { init, refresh, onChange, state, visible, entriesFor, sig, describe, chip, status, people,
openSend, openOutbox }`.

- `init({job})` loads `/state` and `/sent` and never rejects; without set-up the feed simply has no marks and
  the Send button explains the set-up when pressed.
- Marks are polled: every 3 seconds for two minutes after a send, every 10 seconds while something waits,
  otherwise every 30 seconds.
- `entriesFor(row)` returns the outbox entries of a feed row (by `jobs.id` and by `group_key`, so the same
  job in another place carries the mark). `status(entries)` draws the "Sent to" cell: "Waiting", "Sent" or "Failed" with the
  person's name, or the number of people when there are several. (`chip` is the older form; nothing uses it now.)
- **Send window** (`openSend(jobs, opts)`): the people list (from `/candidates`, kept in `localStorage`
  `jobs.zytheq.people`; the last ticked people in `jobs.zytheq.chosen`), how many of the chosen jobs each
  person already has, a "Send again the ones already sent" tick (`force`), and Send. Jobs go in requests of
  500. Above `confirm_above` (200) the button turns red and asks for a second press within 5 seconds; above `maxJobs` it refuses.
- **Outbox window** (`openOutbox`): failed (with the reason), waiting, and the latest sent; "Try again".
- In the feed: the Sent status filter (`F.zy`), the **Outbox** button with a badge, the "Sent to" column, Send in the bulk bar.
  On the Job page: "Send to Zytheq" / "Send again" and the "Sent to" card.

## 20.5 Traps

- **Do not remove `?key=` from `ZYTHEQ_INBOX_URL`.** `inbox_from_env` requires the `key` parameter and
  switches the feature off without it, even though the other side now also accepts the key in a header.
- The feed's "sent" state is the portal's own record (the outbox). It does not know what happened afterwards
  in Zytheq.
- `primary.salary` is always `null`.

## 20.6 What the Zytheq side offers that the portal does not use yet

From `ZYTHEQ-ANSWERS.md` (2026-12-09). All four were built and tested there; the portal uses none of them,
because he asked for nothing more:

1. **The key in a header**: `x-inbox-key: <key>`. The `?key=` form keeps working; the header wins when both
   are present. Using it would let the address in `.env` be plain and the key be a second entry.
2. **`destination` matching**: an id is matched exactly and always wins; a name is the fallback. (The portal
   already sends the id.)
3. **A "closed" notice**: `POST {"id": "<job key>", "closed": true}` with an optional `destination`. Answer
   `{"ok": true, "closed": N}`: N waiting jobs were withdrawn. Only waiting jobs are withdrawn; safe to repeat.
   The portal could send it when a sent job closes.
4. **Reading status back**: `GET <inbox>?changes_since=<ISO time or 0>&limit=<1..1000>` answers
   `{"jobs": [{id, destination, candidate_id, candidate, state, note, received_at, updated_at, row}], "more",
   "now"}`. `state` is one of `unassigned, waiting, in_progress, applied, ready, needs, failed, skipped,
   closed`. `note` is a sentence for the owner, to be shown as it is. Poll with the `updated_at` of the last
   job received; ignore ids the portal did not send (another tool of his feeds the same inbox). With this the
   feed could show "applied" on a row.

Also from that document:

- **Volume.** The inbox takes thousands of jobs, but the extension applies one job at a time with a daily cap
  (default 10), and the planned resume writer will do about 20 an hour. Sending 1,000 jobs means days of
  waiting on that side. A sensible wording for the portal's second question above 200 jobs would say so.
- **Which systems work there.** Start with Greenhouse, Ashby and Lever (one page, no account; about 94% of
  what the portal sends). Workday: expect stops (an account per tenant). Oracle, SuccessFactors, iCIMS, Taleo,
  SmartRecruiters, Workable, Jobvite: unknown. Eightfold and Phenom: expect failures. This is why the feed has
  the "Applicant system" filter.
- One job per feed row is what that side wants.

## 20.7 `docs/zytheq-ui/`

Written on 2026-12-09 at his request ("i want the ui of that thing like ours"): `ZYTHEQ-UI-PLAN.md` (what is
wrong in three of Zytheq's screens, the look in ten rules, the shell, state names and colours, page plans for
Inbox, History, Candidates and Settings, order of work), `night-desk.css` (the portal's tokens and components
copied out, plus parts for Zytheq), `reference.html` (static mock screens switched with `:target`, with
invented people and companies), `fonts/`, `shots/` (eight pictures). It is hand-over material for the Zytheq
chat. Nothing in the portal loads it.

## 20.8 Automatic sending (`pipeline/autosend.py`, `pipeline/feed_filter.py`, `autosend.js`)

His words: "preset filters for candidates and if the filter matches then that job automatically goes to that candidate".

- **How he uses it.** He sets the feed's filters, presses **Auto-send**, picks a person, "Turn on". The window lists the saved filters
  with a switch, the number of jobs a day (25 unless changed, at most 200), "Show in the feed", "Use the filters on now", Remove.
  A person can have several.
- **What is saved**: exactly what the feed stores for its own filters (`readFilters`), plus the same in words. One entry in the settings
  table, `zytheq_presets`. A filter that narrows nothing is refused (`narrows`).
- **The same rules twice.** The browser is closed most of the time, so the app has to match by itself: `feed_filter.py` is a copy in Python of
  `failBits`, `levelOf`, `postedTime` and `postingFor` in `feed.js` and of `places.js` (its word tables were copied by script).
  **Change both sides together**, and a new feed filter needs a line in `clean_filter` and in `RowFilter.passes`.
- **When a job goes** (`run_presets`, called by `ZytheqWorker._auto` about once a minute, in a thread): first seen after the filter was turned
  on or changed, and in the last 7 days; description read and AI done (after 6 hours it goes anyway); the filter matches; the person never got
  it, by hand or automatically, failed sends included; the day's number is not reached. The rest goes the next day, newest first.
  Then `queue_jobs(..., preset_id=)`, so everything in 20.3 holds.
- A job that matches two people goes to both. With "Not sent" in a saved filter it goes to the first of them only (order of the list).
- When Zytheq answers `assigned: false`, the saved filter turns itself off and says why (`stop`).
- The log names a saved filter by its number, never the person.

---

# Part 21. Running on Windows, logs, reports, diagnosing

## 21.1 The scripts (all in the repository root)

| File | What it does |
|---|---|
| `install.bat` | needs `uv` (tells him the `winget` command if it is missing); `uv sync` (installs Python and the libraries into `.venv`); creates `data`, `data\logs`, `reports`; copies `.env.example` to `.env` if there is none; `python -m jobportal migrate`; creates the start-at-login shortcut |
| `start.bat` | starts `start_hidden.vbs`, then waits up to 30 seconds for the port to listen. If the app already runs, the second copy just opens the dashboard |
| `start_hidden.vbs` | runs `.venv\Scripts\pythonw.exe -m jobportal` with no window; passes extra arguments on |
| `stop.bat` | reads `data\jobportal.pid`, checks that it is a Python process, writes `data\stop.request`, waits up to 30 seconds, then kills. With no usable pid file it looks for a Python process listening on the port |
| `update.bat` | `stop.bat`, `git pull --ff-only`, `uv sync`, `python -m jobportal migrate`, `start.bat`. Stops with a clear message at the first step that fails; the old version is then still startable |
| `autostart-off.bat` | removes the shortcut |
| `scripts\autostart.ps1` | creates or removes `JobPortal.lnk` in his Startup folder: `wscript.exe start_hidden.vbs --no-browser` |

The batch files read the port from `config\app.yaml` with `findstr /B /C:"port:"`, so that line must stay at
the start of a line. They were written without ever being run on Windows; he has used them since 2026-12-08
without reporting a problem.

The app starts at **sign-in**, not at boot. If the PC restarts and nobody signs in, it is not running.

## 21.2 The log

`data\logs\jobportal.log`, rotating: 5 files of 5 MB (`.log`, `.log.1` to `.log.4`). Format:

```
2026-12-08 08:40:40 INFO    jobportal.pipeline.cycle: cycle 1 done in 825.1s: 407 companies, 0 new jobs, 0 shown, 3 errors, 0 carried over
```

- **Times in the log are his PC's local time.** Times in the database and the API are UTC.
- The start line (`job portal running at ... (pid N); logs in <folder>`) prints the app's folder, which
  contains his Windows user name. Do not copy that path into a document or a commit.
- Library chatter is turned down: `httpx` does not log requests.
- Keys and the Zytheq address are replaced with `[redacted]`.

Lines worth knowing:

| Logger | Line | Meaning |
|---|---|---|
| `jobportal` | `job portal running at ...`, `stopping: stop requested (stop.bat)`, `job portal stopped`, `already running; opening ...` | life cycle |
| `jobportal.registry.loader` | `companies.csv loaded: N rows (A added, R removed, C with a new ATS), P row problems` / `companies.csv not applied, keeping the last good copy: ...` | the company file |
| `jobportal.pipeline.cycle` | `cycle N done in S s: X companies, Y new jobs, Z shown, E errors, C carried over` | one per cycle. **A duration of about 825 s means the cycle ran into the hard limit** (780 s plus 45 s grace) |
| `jobportal.pipeline.cycle` | `settings applied: N jobs rechecked, ...` | a save on the Settings page |
| `jobportal.pipeline.scheduler` | `scheduled run skipped: the previous run is still in progress` | a cycle overran its slot |
| `jobportal.pipeline.company_check` | `backfill: N candidates examined, N filtered out by title, N queued ...` | `show_posted_since` at work |
| `jobportal.pipeline.company_check` | `<Company>: surge held, N undated new jobs against M known open` | the surge guard |
| `jobportal.pipeline.company_check` | `<Company>: first look ends on a partial list (...)` | a very large board went live |
| `jobportal.pipeline.company_check` | `<Company>: details for <id> postponed: ...` / `no details for <id>: ...` | a description could not be had |
| `jobportal.adapters.workday` | `workday <id>: total N over the 2000 cap and no country facet; reading newest 2000 only` | a tenant too large to list in full |
| `jobportal.pipeline.ai_worker` | `AI chain disabled: no API key set ...` | no Groq key in `.env` |
| `jobportal.classify.ai` | `<entry>: cooling until ... (rate limited (429))`, `<entry>: unhealthy: ...`, `<entry>: answer rejected: ...` | the model chain |
| `jobportal.pipeline.title_worker` | `titles: N sorted by <model> (K are one of your roles, J jobs to screen again), W still waiting` | AI title sorting |
| `jobportal.pipeline.title_worker` | `titles: N waiting titles need no AI and were taken off the queue, M left` | once per start |
| `jobportal.pipeline.finder` | `finder: <Company>: now read from <system> <id> (...)`, `... nothing usable found (<why>)`, `... is already read as <Company>` | the source finder (11.9) |
| `jobportal.pipeline.cycle` | `new rules: N stored jobs checked again, M changed, K titles left to the AI` | once after an update that changed the rules |
| `jobportal.pipeline.background` | `experience: N stored descriptions read again, M now have a figure (K of them outside the wanted range), L left to the AI` | after an update of the experience rules, a part per cycle until all are done |
| `jobportal.pipeline.logos` | `logos: N of M companies got a picture, K still to ask`, `logos: the logo service is not answering ...`, `logos: Logo.dev refused the key ...` | company logos |
| `jobportal.pipeline.zytheq` | `zytheq: N sent, N to try again, N failed; N still waiting`, `zytheq: Zytheq refused the key ...`, `zytheq: working again` | the outbox |
| `jobportal.pipeline.autosend` | `zytheq: N new jobs queued automatically (saved filter N)`, `zytheq: saved filter N was turned off: ...` | automatic sending (20.8); the person is never named |

A traceback in the log is always worth reading in full: with nothing ever run before release, real bugs show
up exactly there.

## 21.3 `reports\coverage.csv`

Rewritten at the end of every cycle; one line per company in the CSV, switched-off ones included. Columns:
`name, groups, status, status_reason, ats_type, ats_id, state, enabled, delayed_source, last_success_at,
last_attempt_at, open_jobs_seen, matches, consecutive_failures, careers_url`.

Reading it:

- `state = baselining` with an old `last_attempt_at`: a first look that does not finish.
- `status = blocked`: `status_reason` says what the site answered.
- `status = needs_review`: an id that stopped working (404), a changed format, a held surge, or two hours of
  errors.
- `consecutive_failures > 0` with `status = working`: failing right now, on the cool-off ladder. The error
  text itself is **not** in this file (it is `companies.last_error`, shown in the Health page's "Reason"
  column).
- `open_jobs_seen` against what the company's site shows tells whether the list is read in full.
- `matches` is the number of shown open jobs.

## 21.4 What to ask him for

For anything about fetching or missing jobs: `data\logs\jobportal.log` and `reports\coverage.csv`, and a
screenshot of the Health page. For anything visual: a screenshot of the page. Tell him not to send `.env`.

A chat cannot look into his database. When a question needs it, give him **one** command to paste into
Command Prompt in the app's folder and ask for the output, for example:

```
.venv\Scripts\python.exe -c "import sqlite3;c=sqlite3.connect('data/jobportal.db');print(c.execute('select status,count(*) from companies where enabled=1 and in_csv=1 group by status').fetchall())"
```

That is him running something on his PC, which is his side of the arrangement. Keep such commands read-only.

## 21.5 Symptoms and where to look

| He says | Likely causes, in order |
|---|---|
| "Nothing shows" | The first look is still running (Health, tile "First look"; by design nothing old is shown). Filters that are on (the chips above the list show them; the empty state says how many jobs they hide). The feed's New switch is on |
| "Company X shows nothing" | Its row in `coverage.csv`: switched off; `blocked`; `needs_review`; `baselining`; or it simply has no new matching posting. A directory company may wait an hour or more for its turn (Part 6.3) |
| "This job on their site is not in my feed" | It was already there at the first look and is older than `first_look_days`. Its title matches no role (Settings, AI titles shows what the AI decided). All its locations are outside the US. A rule hid it (experience range, clearance, citizenship, job type). For a paged source it may be found at the next check or sweep |
| "A job in my feed is gone on their site" | Whole-list sources close a job after two complete lists without it (two checks of that company). Paged sources re-check shown jobs every 6 hours |
| "Checks take forever / Health says they run out of time" | Cycle lines with about 825 s; the notes of the runs on Health ("carried over", "background work cut off"). Look for one host that is slow or a board that is read in full every time |
| "Lots of blocked companies" | `status_reason` in `coverage.csv`. By his rule a blocked site is left alone; it gets one retry a day. Workday answering "too many requests" was the first-day case (Part 22) |
| "AI is not doing anything" | The Health page's AI section; `AI chain disabled` in the log (no key); a model `unhealthy` (401 = wrong key, 404 = model gone); the daily token limits |
| "I see no logos" | The company has no `website` in `companies.csv`; the worker is still going (one a second); the page needs a reload; `logos:` lines in the log |
| "Nothing changed after the update" | The work was never merged into his branch (3.2); he looks at an old demo or a cached page (Ctrl+F5) |
| "Zytheq did not get my jobs" | The Outbox button in the feed shows the reason for each failure; `.env` (Part 20.5) |
| "Auto-send sent nothing" | The app was not running; no job found **after** it was turned on matches (the window says how many of the last 7 days would); the description is not read yet (up to 6 hours); the day's number is reached; the job went to that person before; the saved filter turned itself off (the window says why) |
| "Experience shows a dot, but the posting states it" | Hover: "Description not read yet" is a fetching matter. "Not stated": ask for the link and see how that posting words it (Part 14, Years; 22.9) |
| "Jobs disappeared after the update" | Years that were missed are now read, so his range hides some (22.9) |
| "The app does not start" | `data\logs\startup_error.log`, then the end of `jobportal.log`. Port in use. A failed migration |
| "update.bat says the update failed" | He edited a tracked file that the new commits also change (Part 3.3) |
| "My company file is ignored" | Health shows the load error; usually the file is still open in Excel, or the header row lost the `name` column |

---

# Part 22. History

## 22.1 Timeline

| When | What | Commit |
|---|---|---|
| 2026-12-07 | The plan (`PLAN.md`) and the owner's answers | `3014245`, `7aea0d5` |
| 2026-12-07 evening | The first build, in one sitting: scaffold and contracts, fetcher, the first adapters, filters, the rules reader and AI chain, the remaining adapters, store, cycle, scheduler, dashboard, Windows scripts, README. **This build used many parallel agents** (one per module, each followed by a reviewer); the commit subjects say "snapshot from running agents". That is why style differs a little between modules and why some docstrings mention "other agents". He later ruled agents out | `a2c179b` ... `58a5e4f` |
| 2026-12-07 night to 2026-12-08 | Raw company lists, the registry tool, detection runs from a cloud address; a fetcher stall found and fixed by reading. First registry: 3,399 companies, 553 with a working source | `58d2b15` ... `86065ca` |
| 2026-12-08 | `show_posted_since` (he wanted "today's postings" once), then a local title screen before queueing | `95675c8`, `6c1f6e0` |
| 2026-12-08 | The UI plan and the dashboard rebuild; he rejected the look as "AI slop"; the night-desk theme replaced it | `41cbef3` ... `889639b` |
| 2026-12-08 | AI title sorting | `76a5777` |
| 2026-12-08 | 3,250 more companies: four more lists and the public board directory; `plan_queue` and turns | `efa33c3` |
| 2026-12-08 | **First start on his PC** | |
| 2026-12-08 | `first_look_days`; the Location, Posted within and Level filters; Export | `e30ebaa`, `1fe0f3d`, `e1d28e2` |
| 2026-12-08 late | Fixes for what his first day's log and coverage file showed (22.2) | `1b46da9` |
| 2026-12-09 | The first `docs/HANDOFF.md`; sending to Zytheq; the Zytheq UI plan | `6838b42`, `c78c57b`, `013743c` |
| 2026-12-12 | The second, complete version of this file; `CLAUDE.md` | `66d4883` |
| 2026-12-13 | Company logos, by another chat | `1be0f5a`, `288fd94` |
| 2026-12-13 | The dashboard redesign, page by page, from a written plan he brought (`docs/UI-UX-HANDOFF.md`) | `b6b564b` ... `8473096` |
| 2026-12-13 | Screenshots, then a demo with invented data; two rounds of his edits (22.5) | `bcd3393`, `dd817d2` |
| 2026-12-14 | He merged pull request 1 | `3564108` |
| 2026-12-28 | The Posted column, this file brought up to date (pull request 2); from here on finished work is merged for him | `223f04e`, `c7dae72` |
| 2026-12-28 | The finding side reworked from his second log (22.6; pull request 3) | `ff0c86a`, `f8431b1` |
| 2026-12-28 | Second round: ten new readers, five corrected (22.7; pull request 4) | `c815811` |
| 2026-12-28 | He asked for a way past blocks; four companies moved to their own Workday sites instead (22.4; pull request 5) | `28b5373` |
| 2026-12-28 | The company file filled in, with agents, on his word (22.8; pull request 6) | `45a865e` |
| 2026-12-28 | Missing experience (22.9; pull request 7) | `4743687` |
| 2026-12-28 | Automatic sending (20.8; pull request 8) | `59cd9d5` |

## 22.2 What the first real day showed (fixed in `1b46da9`, never confirmed by a second log)

1. **Backfill requests were never saved.** `_queue_backfill` changed three structures in place and then
   compared them with themselves, so "nothing changed" and nothing was written. The log said "39 queued" in
   every cycle for the same 39 jobs. Fix: compare with a deep copy taken first.
2. **Fourteen very large boards never finished their first look** (8,000 to 19,000 postings; one Workday
   tenant just over 2,000). Their readers stop at a page cap, the list never counted as complete, so each was
   read in full in every cycle: thousands of wasted requests, every cycle ran to the limit, and the later
   background steps (sweeps, blocked retries) never ran. Fix: a first look ends when a full pass turns up
   almost nothing unseen, and a full pass that stops short counts as the day's sweep (Part 7.3).
3. **42 of 74 Workday companies were refused** with "too many requests". Each tenant has its own host, so
   the app asked dozens at once, and Workday counts a visitor across tenants. Fix: one shared lane for all
   Workday hosts at one request a second (Part 9.2).
4. **Two jobs were closed and reopened in every cycle**: their own page answered "gone" while the company's
   list still showed them. Fix: close once; if the list brings one back, stop asking its page (`_GONE_ONCE`).
5. **One Workday posting without a page address failed a company's whole list.** Fix: skip such postings.
6. **The Health chart was red for a single failed company.** Fix: `runTone` (Part 19.3).

Not changed then: nine Eightfold sites answer 403 to his PC and stay blocked; about fifteen Phenom sites give
no readable description.

## 22.3 Lessons from building it

- **Never write data files through a shell here-document.** Two CSV files were corrupted that way once and
  had to be restored from git. Use the editing tools, or a script file.
- The file-writing tool turns backslash-u escapes (a backslash, the letter u and four hex digits) into the
  real character. It did so in project source once, and again while this file was being written. After
  writing code that contains such escapes, look at the result.
- Matching companies by name produced wrong pairs (namesakes). The tools now compare names strictly and mark
  doubtful cases (`attach_by_name = no`, notes saying "matched by name").
- The builder's own probes drew "too many requests" from Greenhouse when two runs overlapped. The app's pace
  (3 a second) drew none in 28 minutes. Hence: never run the registry tool beside the app.
- Blocks seen during the build came from a cloud address. From his home address other sites block and others
  work. Only his own `coverage.csv` tells the truth.
- `asyncio` plus cancelled requests can leave an HTTP connection pool without free slots; the fetcher now
  replaces a wedged client.
- Comparing a structure with itself after changing it in place (bug 1 above) passed every reading until a
  real log showed it. With no tests, state that is read, changed and written back deserves a second look.

## 22.4 Things he asked about and dropped

- **Hosting the feed on Vercel** while the work stays on his PC. Answer given: possible (the PC would upload
  the feed after each check); he dropped it.
- **Connecting his PC's folder to the session** so the chat could run the first checks there (in the original
  plan). It never happened; he tests himself.
- **Getting past blocks** (2026-12-28): requests that pretend to be a browser, and a tool that solves CAPTCHAs, for the companies that
  answer 403 or a challenge. The chat declined: the app already runs from his own PC, so the site refuses the program and not a cloud
  address, and his own rule 3 (1.2) says the same. What was done instead: look for a second public site of the same company. Applied Materials,
  Micron, Northrop Grumman and Qualcomm moved from Eightfold to their own Workday sites (Qualcomm's showed no jobs and went back: 22.10). Still refused: Citigroup, Lockheed Martin,
  Starbucks (Eightfold), Peter Kiewit (SuccessFactors).
- **A second Groq key as an "AI brain"** (reading pay, one-line summaries, best-first order, skills tags). He asked what it could do and
  decided against it: "i dont think its worth it as we just do mass applying". Only faster AI reading would interest him, and that is
  another provider in `ai_chain.yaml`, not another key of the same account.

## 22.5 What he decided about the look (2026-12-13)

In his own order, each one built:

1. First the plan: calm, dense, professional; ink buttons; ember only for new and live; filters in groups; rows that open the Job page.
2. After the first demo: too much empty space, let the listings go wide; no Role column, **tint the whole posting by role** instead; logo at the
   left; title, and under it company and place; **no Fortune 500 or other list names in rows**; workplace and visa as icons, visa as an ID card
   in green, red or grey; one outline around all new jobs.
3. After the second demo: role colours **stronger** and **not a transparency blend**, so they are right in dark and light; the outline replaced by **one
   bar at the very left**; the two icons **beside the place, under the title**, not in columns of their own; no empty margins on **any** page, with the
   parts rearranged to use the room; **everything a bit bigger** (1.12 was chosen; he was told he can name another number).

Taken from this: he likes density without clutter, colour that carries meaning, icons over repeated words, and full use of the window.

---

## 22.6 What his second log and coverage file showed (2026-12-28), and what was done

1. **Jobs are only found while the app runs.** Nothing in the code can make up for the time it is off; he was told.
2. **443 of 687 rows of the Fortune 500 and S&P 500 had no source.** A large company that is read brings about 7 matching jobs, a
   directory board 0.5. For 99 companies the notes already held a Workday address from their own careers page: the list was built
   while Workday refused the cloud address. These are switched on, plus 28 more whose address was confirmed by a web search or by an
   earlier test (Walmart, Bank of America, Nvidia, Kroger, ...), and 178 boards that matched a list name exactly
   (as group `community`). None of them was tested. The rest is the finder's work (11.9).
3. **27,334 titles waited for the AI**, most of them store and hospital jobs (12.3, 16.4).
4. **647 of 4,600 matches were probably Albertsons checkout jobs** (12.2). Seen from the numbers and the phrase list, not from the titles.
5. **Oracle was listed as "Portal Software"**, a company it bought. Renamed.
6. **31 of 74 Workday companies blocked.** The one-second lane was not enough, and a 429 served as a challenge slowed nothing (9.2).
7. **All 10 iCIMS companies failing since 2026-12-17**: robots.txt answers 504. Not repaired: nobody knows why. The finder looks for
   another source for them.
8. **7,277 failed description reads for 497 jobs**, because the counter was lost at every restart. Now stored; Phenom pages get a second
   way of reading (10.3).
9. Directory boards came round faster than thought: at most 22 minutes on Greenhouse, 66 on Ashby.

## 22.7 The second round of the same night, and what the reference taught

He asked for the rest of the list he had been given ("do what u like"). A public reference with live-tested endpoints
(github.com/danielhagever/job-board-apis and its articles, October 2026) turned out to correct five of our readers:

- **Workday**: many sites report a `total` of exactly 2,000 however many jobs they have, and past offset 2,000 give page one again. Our
  reader took 2,000 for the whole list, which in a sweep would have closed every other job of Walmart or Nvidia. Now 2,000 or more is
  never complete. On some sites the first bullet is not the requisition number but a word ("Regular Employee"), the same for
  many jobs; a bullet without a digit is no longer used as the id.
- **Phenom**: past 10,000 the answer is an empty page with a total of 0, which looked like the end of the list. Pages are now 100 long
  instead of 20. The page address wants `jobSeqNo`, not the requisition number: most likely why 15 sites gave no description. For
  jobs stored with the old address the number is looked up once (`_find_page`) and the job's link is corrected.
- **Oracle**: 100 a page instead of 25; a short page is no longer taken for the end; nothing past 10,000.
- **Jibe** (iCIMS): 100 a page. **Eightfold**, Phenom, Jibe and Amazon got first looks by date (7.7).
- Every sweep is now recorded before it starts, so one that is refused or cut off does not come back in the next cycle.

**Not built: searching large boards by role.** New postings are at the top of a list that is sorted by date, so the normal check meets
them anyway; a search per role would cost more requests than it saves, and what lies deep in such a board is older than the first look.

## 22.8 Filling the blanks of the company file (2026-12-28)

He asked for the missing entries to be filled and allowed agents and workflows **for this one task**; rule 2 stands again after it.
Before: 1,817 rows without a website that were not left out on purpose, and 313 Fortune 500 and S&P 500 rows switched off.

- **Websites, 1,234 rows.** 507 from a16z's own portfolio page, 56 from the public Y Combinator list (exact names only), 450 from web
  searches, 221 well-known companies from general knowledge (`notes` says which). A site from general knowledge was taken only when its
  domain is among the million most visited; 42 were not and stayed blank. Rows with a website and no source are left to the finder (11.9).
- **Job boards, 202 rows switched on**: 153 large companies, 49 others. Each address was seen in a search result and checked once more
  against the raw results by script. A planned second opinion did not happen: the search allowance ran out. **No address was tried**, so
  some will turn out dead or moved; those show under "Problems" on Health and the finder looks for another source after 2 days.
- **Left off** although an address was seen: those that had refused the first probe or shown it no jobs (New York Life, eBay, Fluor,
  Dover, CRH, Skyworks, Digital Realty), and layouts no reader knows (American Airlines, Colgate-Palmolive and Altria use a newer
  SuccessFactors page, `/job/<title>/<n>-en_US/`; Ball, Teradyne, Owens Corning, Community Health Systems).
- **126 rows marked `manual:`** as closed, bought by another company, or not a company that hires (from general knowledge), so that the
  finder does not take a namesake's site for them. 30 rows turned out to be a company that is read already: `also listed as '...'`.
- Large companies with a hiring system there is no reader for, as the searches showed it: Avature (IBM, Delta, MetLife, CBRE, Jacobs, lululemon),
  Radancy (UPS, Schwab, Intuit, L3Harris), BrassRing (Archer Daniels Midland), their own (Apple, Alphabet, Meta, Tesla, Goldman Sachs).

## 22.9 Experience missing although the description states it (2026-12-28)

He sent a Home Depot job as an example: "Minimum Years of Work Experience:", and "5" on the line below. The rules only counted a
number followed by "years". The wider fault: a figure the rules saw but could not place was dropped and stored as "not stated", so the
AI, which only gets fields marked unsure, was never asked. Lost that way: figures under headings the rules did not know ("What we
require", "Experience", "Education"), "5+ YOE", "5+ years in data analysis, fintech preferred", "3+ years in business analysis" (read
as "in business"), "join us as an engineer with 5+ years of experience", and everything under "preferred".

Changed: Part 14 (Years), `years_preferred`, `reread_experience`. A dot in the Experience column now says on hover whether the posting
states nothing or its description has not been read yet. Still true: with several figures the smallest is shown until the AI settles it.

## 22.10 What the coverage file of 2026-12-30 showed

The first file after the update; the app had been back for under two hours. 4,350 companies on, 4,212 of them working, 4,358 matches.

**Confirmed.** Of the 202 addresses of 22.8, 113 were live (43,940 open jobs), 47 waited for their first look (Workday), 42 did not work. The
finder had found 17 sources by itself, all plausible (New York Life, Intuit, Dover, Ryder, Williams-Sonoma, ...). Amazon, Microsoft and the
Phenom sites (CVS, Humana, Lowe's) deliver. Albertsons fell from 647 matches to 96. Workday refusals fell from about ten an hour to about one
once the slower pace was in.

**Repaired** (pull request 10):

1. **122 Workday first looks were started and none finished.** After one "too many requests" the shared lane stands still for five minutes. Both
   Workday pools ran through their whole list in that moment and put every company off. Now they wait (`in_turn`, 6.2).
2. **None of the companies blocked before the break had been asked again**, although nearly all were due: the daily retry was the last background
   step. It is the third now (Part 8).
3. **Working but empty.** Netflix and Qualcomm showed 0 open jobs on Workday. Netflix now points to `explore.jobs.netflix.net` (Eightfold, from
   general knowledge, not tried); Qualcomm is back on its Eightfold site, which refuses. A big company with 0 or 1 open jobs is a wrong source:
   look for these in every coverage file. Not solved: ServiceNow (1 job on SmartRecruiters; its real site `careers.servicenow.com` has no reader).

**Not repaired:**

- **iCIMS: all 29 companies fail**, for 5 matches in all. The classic portals have answered 504 for robots.txt since 2026-12-17; 13 career sites
  (AMD, State Farm, PepsiCo, Costco, FedEx, ...) refuse the connection; 7 answer a web page or a bot check instead of data. It looks as if iCIMS does not want
  this address. Whether such a site opens in his own browser would tell.
- 49 boards answer 404: 21 of 22.8 and 28 older ones that closed. The finder looks for another source after two days.
- SuccessFactors sites of the newer kind (American Water, Seagate, TE Connectivity) show no job rows to the reader.

# Part 23. Known problems, limits and ideas not built

## 23.1 Not confirmed

- **Nothing has ever been run outside his PC.** No test, no start, no cycle.
- **Everything of 22.6.** Look first at: `finder:` lines, blocked Workday companies, whether newly added companies leave
  `baselining`, and whether Phenom jobs (CVS, Humana, Lowe's) now have descriptions.
- **The addresses of 22.8 that wait for Workday** (47), and the job links of the iCIMS career sites with a path of their own
  (`jibe:<host>/<path>`: State Farm, PepsiCo, Aon, ...).
- **The reading of years of 22.9.** Watch for the opposite fault too: a company's age or a benefit taken for experience.
- **Automatic sending (20.8)**: whether a saved filter sends exactly what the feed shows with the same filter.
- Of the six fixes of `1b46da9` (Part 22.2) the second log confirmed the first looks (13 "first look ends on a partial list" lines) and the
  cycle times (median 619 s); the Workday one was not enough (22.6).
- The Zytheq sending is confirmed by him in one sentence ("its working perfect"). The retry ladder, the hold
  for descriptions and the pause on a refused key have not been seen working.
- None of the ten readers of 10.2 on `_simple` and none of the corrections of 22.7 has been seen working. Microsoft's Eightfold
  host is known to answer "too many requests" after very few.
- The adapters for Jobvite (one company), Taleo (four), SmartRecruiters (five) and
  the generic one (six) have had very little real traffic.
- **The dashboard redesign and the logos.** The pages were opened once in a browser with invented data on 2026-12-13, before his edits, with no
  script errors. The versions after his edits were only syntax-checked. He merged them and has not reported back.
- `tests/` holds early unit tests for the fetcher, adapters and filters. They were never run and the code
  has changed since; treat them as stale.

## 23.2 Known limits

1. **Some sites answer 403** to his PC and stay blocked: Citigroup, Lockheed Martin and Starbucks (Eightfold), Peter Kiewit. By his rule nothing
   is done about the refusal itself; four others are read from a second public site of theirs (22.4).
2. **About fifteen Phenom sites gave no readable description** (CVS, TJX, Humana, Lowe's and others). Their
   jobs show without facts ("experience not stated", "type not stated"). A second way of reading was added on 2026-12-28 (10.3).
3. **Request volume.** By design the app makes about 120,000 list requests a day to Greenhouse and 80,000 to
   Ashby from one home address (480 seconds of every 15 minutes per host), most answered "not modified". He
   was offered halving the directory traffic (`LANE_BUDGET_S`) and did not answer.
4. **Paged readers cannot resume** and stop at a page cap. A board larger than its cap is never listed in
   full, so jobs deep in it are never closed by a sweep (shown ones are still closed by the 6-hour page
   check).
5. **Directory companies take turns.** A small board may be read only once an hour or less often.
6. **Names of Ashby and Lever directory companies** are built from the board id and can look odd.
7. **The feed's Location and Level filters read free text** and will misplace some jobs.
8. **AI title verdicts are kept for ever**, also after role phrases change. `TITLE_PROMPT_VERSION` exists but
   is not part of any key. He can overrule single verdicts on the Settings page.
9. **Pay is not read.** `primary.salary` to Zytheq is always `null`. Ashby delivers pay data that is ignored.
10. **The app starts at sign-in, not at boot.**
11. **A missing AI key is only mentioned on the Health page.** The feed gives no hint that jobs are being read
    by rules alone.
12. **`coverage.csv` has no error text** for a company that is failing but still `working`.
13. **`background._GONE_ONCE` is in memory**; a restart forgets it. (The failure counters are stored since 2026-12-28.)
14. **`Source.params` is never filled**, so the generic adapter's `job_url_pattern` and `sitemap_urls`
    options cannot be set.
15. **The surge guard counts only new jobs without a date.** A source that gives dates and changes all its
    ids would not be held; the "older than the baseline" rule catches those instead.
16. **The cycle's database calls run on the event loop.** A heavy query there briefly stalls the web server.
17. The Taleo host that failed with a zlib "incorrect header check" (UnitedHealth) is now asked again without compression (9.1) and
    switched on. Not seen working.
18. Two slow sites (120 seconds and more) time out in detection and stay without a source.
19. `tools/__init__.py` exists only so the tools can be run as
    modules.
20. Workday's limit of 2,000 results per query (`RESULT_CAP`) is "reported, unverified" in the code.
21. **Logo.dev's free plan asks for a visible "Logos provided by Logo.dev" link.** The dashboard shows none. It matters only if he uses that
    key and shows the product to others.
22. **Motion in the plan that was not built**: the staggered fade at "Mark all as seen", the slide direction of Previous / Next, new rows expanding into
    place, chips animating in Settings, windows animating when they close. Also not built: the optional "peek" panel (a job shown beside the
    feed). He has not asked for any of it.
23. **Leftovers that do nothing**: in `feed.js` `eligibilityItems`, `ROLE_SHORT`, the reading of `jobs.feedRestore`; in `common.js` `chips.visa`, `chips.flags`,
    `chips.newMark` and `chips.aiChecking`; in
    `zytheq.js` `chip`; a copy of nine icons inside the comment at the top of `icons.svg`; the Instrument Serif files.
24. **With several figures of experience in one posting the smallest is shown** ("7+ years overall, 2+ with a tool" gives 2+) until the AI settles it.
25. **All iCIMS companies fail** (22.10). Nobody knows why; the finder looks for another source.
26. **No reader** for Avature, Radancy, BrassRing and the companies' own systems (Apple, Alphabet, Meta, Tesla, ...): 160 of the 687 large companies are off,
    these among them (22.8).

## 23.3 Ideas he has seen and not asked for

A "best first" feed order; a view of what was hidden and why; marking reposts; hiding "talent community"
postings; level choices in Settings; a banner in the feed when the AI key is missing; a weekly re-check of
boards that went quiet; starting at boot; the feed on Vercel; halving directory traffic.

Offered by the Zytheq side and not taken up: the key in a header, the "closed" notice, reading status back
into the feed, and wording the second question above 200
jobs around how slowly that side works (Part 20.6).

He wants no more feed filters ("nothing anymor").

---

# Part 24. Changing things: recipes and allowed checks

## 24.1 Checks that are allowed

```
python -m compileall -q src/jobportal tools     # every Python file parses
node --check src/jobportal/web/static/feed.js   # one JavaScript file parses (repeat per changed file)
ruff check --select F --no-cache <changed .py files>   # unused names, undefined names (static only)
```

Also fine: reading code, searching, parsing source text with `ast`, counting rows in a CSV, rendering a
**static mock** to a picture to look at a design. After changing patterns, check their **syntax**: fold the literals of the module with
`ast` and hand them to Python's pattern parser (`re._parser.parse`), without importing the module or matching anything. A pattern that
does not parse would stop the app at its start, and `compileall` does not see it.

Not allowed, whoever suggests it: `pytest`; `python -m jobportal ...`; importing project modules to call
them; `node -e` or any other run of the dashboard scripts; running `tools/build_registry.py` or
`tools/add_boards.py`; opening the dashboard against real code; any request to a company's site "to see what
it answers".

Because of this, do the things a test would have done by reading:

- Follow every changed function to all its callers (search for the name).
- For a changed data shape, follow it from where it is made to where it is drawn: adapter, `JobListing`,
  `JobUpsert`, the `jobs` table, `JobRow` / `FeedRow`, `schemas.py`, the script that reads the field.
- For anything stored, check both the insert path and the upsert path (`insert_or_update_job` has both).
- For asyncio code, ask what happens on cancellation (the cycle is cancelled at its deadline and at stop).
- For anything a sync route handler touches, remember it runs in a worker thread.

## 24.2 Recipes

**A new filter in the feed.** `feed.js` (Part 19.4 lists the seven places) and `pipeline/feed_filter.py` (20.8). If it needs a field the
row does not carry: add it to `FeedRow` and `_feed_row` in `repo.py`, to `FEED_SQL` in `queries.py`, and it
flows through `feed_row_json` by itself. (He has said he wants no more filters.)

**A phrase for a role.** He does this on the Settings page. To change the **defaults**:
`settings_model.default_roles`. Defaults only apply to a database that has no stored settings, so his PC
keeps what he saved.

**A new role.** `ROLE_ORDER` and `default_roles` in `settings_model.py`; `ROLE_CODES` and `ROLE_HINTS` in
`classify/title_ai.py`; `ROLE_LABELS` in `pipeline/zytheq.py`; `ROLE_NAMES` in `common.js`; `ROLES` in `feed.js`;
in `style.css` `--role-<key>`, `--tint-<key>` and `--tint-<key>-h` in **all three** theme blocks and a
`[data-role="<key>"]` line. Stored settings without
the new role are filled from the defaults by `FilterSettings.from_json`.

**A new rule in the decision.** `pipeline/decision.py`. If it needs a new fact: `FACT_FIELDS` and `Facts` in
`classify/facts.py`, an `_apply_...` function in `rules.py` (patterns in `patterns.py`, linear time), a
trigger in `patterns.FIELD_TRIGGERS`, the field in `ai_prompt.py` (definition and `_VALUE_SCHEMAS`) and
`ai_validate.py`, **raise `PROMPT_VERSION`**, `FACT_NAMES` in `common.js`, and the Job page's lines in
`job.js`. A user-settable rule also needs a field in `FilterSettings`, `_SETTINGS_KEYS` in
`routes_settings.py`, and a control in `settings.js`. Stored facts of old jobs do not have the new field and
simply take its default. The other direction is not safe: a stored facts object with a key the code no
longer knows is ignored as unreadable (`repo._facts_from`), and that job has no facts until its details are
read again. So add fields freely; do not remove or rename one.

**A changed label or reason text.** Search the JavaScript and `repo.py` for the old text first (Part 15).

**A new hiring system.** Part 10.4.

**A schema change.** A new file `store/migrations/0009_<name>.sql` (the next free number) (no `BEGIN` / `COMMIT`); new columns need
a default; then the SQL in `repo.py` / `queries.py` and the row types. `update.bat` applies it.

**A new setting in `config/app.yaml`.** `AppConfig` and `load_config` in `config.py` with a default, so a
file without the key keeps working (his file may be older than the repository's). Remember Part 3.3 before
editing the shipped `app.yaml`. Mention it in `README.md`.

**A new API route.** A function in the matching `routes_*.py`. Plain `def` runs in a worker thread and may
call `repo` directly; `async def` runs on the loop and must not block (use `asyncio.to_thread` or
`call_maybe_async`). Anything that needs the scheduler, the AI chain or a worker goes through a callable in
`Deps`, built in `wiring.py`. Changing requests must not be GET (the origin guard only protects non-GET).

**A new piece of dashboard.** Use `el()` and the existing component classes and tokens (Part 19.11). No inline
styles, no HTML strings, no outside fonts or scripts. Check the dark and the light theme and the compact
density by reading the CSS; he will look at it.

**Changing the scale.** The css was multiplied by 1.12 by a one-off script (all px values above 2, breakpoints included, in the five css files). To
go to another size F, multiply by `F / 1.12`, not by F: values under 20 rounded to 0.5, larger ones to whole pixels, 1 and 2 px left alone, comments left
alone. Then `UI_SCALE` in `common.js`, the 1231 in `narrowQuery` (`feed.js`) to match `feed.css`, and `.pill__ring` in `style.css`. Update the comment on the first
line of `style.css` and the numbers in Parts 0 and 19.

**A column or a piece of a feed row.** `makeRow`, `buildHead` and `feedSkeleton` in `feed.js`; in `feed.css` the `--c-...` widths, the `grid-template-columns`, the
`grid-column` numbers and the three container queries. If it depends on something new, add that to the `sig` in `buildItems`.

**A demo without the app** (he likes to see and mark up a zip before merging). The real files with a stand-in for the API:

1. Copy `web/static` to `<demo>/static` and move the four HTML files to `<demo>/`, so `/static/...`, `/job.html` and `/` all resolve.
2. Add `<demo>/demo/demo-api.js`, loaded **before** `theme.js` in each page. It replaces `window.fetch` for `/api/*` with invented answers in the shapes of
   Part 18 and 20 (feed, changes, status, ui-state, job, settings, titles, health, run-now, descriptions, logos, zytheq/state, sent, candidates, send,
   outbox, retry). In `send`, `candidates` is a list of `{id, name}` objects, not ids. Keep edits in `sessionStorage`.
3. Logos are `<img>` requests, which `fetch` does not see: in the demo's copy of `common.js` point `/api/logo/<id>` at files in the demo.
4. A small Python server that sends `Cache-Control: no-store`, a **new port for every version**, the version in the folder name and in a visible note, and
   `start-demo.bat`. Without this he once looked at the previous version and thought nothing had changed.
5. Invented companies and people only. Do not commit the demo. Hand it over without testing it, unless he asks.

**Pictures for him.** Playwright is installed in the cloud session: serve the static files and the invented answers through `page.route`, no app, no server.

**Pacing.** A host's gap: `fetch/limiter.DEFAULT_PROFILES`. How much of a cycle a shared host may use:
`cycle.LANE_BUDGET_S`. Cycle limits: `soft_deadline_s`, `hard_deadline_s`, `grace_s` (app.yaml, optional).
Never make the app faster against a host than its robots.txt or its "too many requests" answers allow.

**Adding companies.** Rows in `config/companies.csv` with `ats_type` and `ats_id` (Part 10 for the id
formats). A commit that changes this file collides with his own edits (Part 3.3); for a handful of rows it is
easier to tell him what to paste.

## 24.3 After a change

1. The allowed checks.
2. `README.md` if he can see or set something new. This file if a subsystem changed. `PLAN.md` section 0 for
   real findings from his logs.
3. Commit, push, open the pull request and merge it (Part 3.2).
4. Tell him: what changed, in his words; run `update.bat`; anything to edit in `.env` or `app.yaml`; that
   nothing was run.

---

# Appendix A. Constants in one table

| Where | Name | Value | Meaning |
|---|---|---|---|
| `config.py` | `DEFAULT_SOFT_DEADLINE_S` | 600 | no new background work after this |
| | `DEFAULT_HARD_DEADLINE_S` | 780 | no new company after this |
| | `DEFAULT_GRACE_S` | 45 | work in flight may finish |
| | `SHOW_SINCE_GRACE_DAYS` | 2 | `show_posted_since` expires |
| | `DEFAULT_FIRST_LOOK_DAYS`, `MAX_FIRST_LOOK_DAYS` | 2, 14 | |
| `scheduler.py` | `TICK_SECONDS` | 30 | |
| `main.py` | `STOP_POLL_S`, `SHUTDOWN_GRACE_S` | 1, 25 | |
| `cycle.py` | `LANE_BUDGET_S` | 480 | seconds of a cycle one shared host may be booked |
| | `LANE_QUEUE_S` | 10 | waiting queued on one shared host |
| | `OWN_HOST_STEP_S` | 0.5 | spacing of companies on hosts of their own |
| | `EXTRA_GROUP` | `community` | |
| | `PATIENT_PER_CYCLE`, `PATIENT_TASKS` | 80, 2 | Workday companies per cycle, at a time |
| | `LANE_READY_S` | 30 | a Workday check starts only when their lane is booked no further ahead |
| | `TURN_LOOKBACK`, `TURN_NEW_BOARD` | 21 d, 7 d | turns by matching jobs (6.3) |
| | `RULES_VERSION` | 2 | raise it when an update changes how jobs are judged |
| `finder.py` | `BETWEEN_S`, `IDLE_S`, `MISSING_AGAIN`, `DEAD_AGAIN`, `FAILING_FOR`, `SOON` | 45, 1,800, 45 d, 10 d, 2 d, 2 d | |
| `company_check.py` | `SURGE_MIN`, `SURGE_SHARE` | 25, 0.40 | surge guard |
| | `FIRST_LOOK_SLACK` | 10 | unseen postings a partial full pass may have and still end a first look |
| | `MAX_INLINE_DETAILS` | 40 | detail requests per company per check |
| | `PATIENT_FAMILIES`, `DATED_LOOK_FAMILIES` | Workday; 7.7 | one slow lane; first look by date |
| | `RESCREEN_DAYS`, `TITLE_LOOK_PAGES` | 14, 5 | |
| | `MAX_TEXT_CHARS` | 120,000 | description cut |
| | `BACKFILL_PER_CYCLE`, `BACKFILL_MAX_QUEUE`, `BACKFILL_MAX_AGE` | 400, 1,200, 6 h | |
| | `BACKFILL_SCAN_PAGE`, `BACKFILL_SCAN_MAX`, `BACKFILL_PER_COMPANY` | 2,000, 20,000, 200 | |
| | `EXPERIENCE_VERSION`, `REREAD_PER_CYCLE` (`background.py`) | 2, 2,000 | raise the first when the reading of years finds more than before |
| `background.py` | `DETECTIONS_PER_CYCLE`, `DETAILS_BATCH`, `BASELINES_PER_CYCLE`, `SWEEPS_PER_CYCLE`, `LIVENESS_BATCH`, `REPROBES_PER_CYCLE`, `PATIENT_REPROBES_PER_CYCLE` | 50, 500, 40, 10, 500, 25, 8 | |
| | `MAX_DETAIL_FAILURES`, `PURGE_EVERY` | 3, 20 h | |
| | `PATIENT_SWEEPS_PER_CYCLE`, `PATIENT_SWEEP_EVERY`, `PATIENT_LIVENESS_EVERY` | 2, 72 h, 24 h | Workday |
| `repo.py` | `COOLOFF_LADDER_MINUTES` | 15, 30, 60, 120, 240, 360 | |
| | `FAILURE_REVIEW_AFTER`, `CLOSE_AFTER_MISSES` | 2 h, 2 | |
| | defaults of `jobs_due_liveness`, `companies_due_sweep`, `reprobe_candidates`, `companies_needing_detection` | 6 h, 24 h, 24 h, 7 days | |
| `fetch/client.py` | `BACKOFF_SECONDS` | 2, 8, 30 | retries of 429 / 5xx |
| | `MAX_REDIRECTS`, `MAX_RETRY_WAIT_SECONDS` | 4, 30 | |
| | `EXCHANGE_TIMEOUT_SECONDS`, `REQUEST_TOTAL_TIMEOUT_SECONDS`, `ROBOTS_LOAD_TIMEOUT_SECONDS` | 60, 100, 90 | |
| `fetch/limiter.py` | `MAX_LANE_WAIT_SECONDS`, `DEFAULT_INTERVAL`, `JITTER`, `SLOWDOWN_SECONDS`, `SHARED_PAUSE_SECONDS` | 45, 1.0, 0.3, 3,600, 300 | |
| `fetch/robots.py` | `ROBOTS_TTL_SECONDS`, `ROBOTS_RETRY_SECONDS` | 86,400, 60 | |
| `classify/ai.py` | `DEFAULT_TPM`, `DEFAULT_RPM`, `PACE_MARGIN` | 8,000, 30, 0.9 | |
| | `SERVER_FAILURES_TO_TRIP`, `UNHEALTHY_5XX_SECONDS`, `NETWORK_PAUSE_SECONDS` | 3, 1,800, 45 | |
| `classify/ai_prompt.py` | `PROMPT_VERSION`, `MAX_OUTPUT_TOKENS` | `v1`, 1,024 | |
| `classify/ai_validate.py` | `MAX_YEARS`, `MIN_EVIDENCE_CHARS`, `MAX_EVIDENCE_CHARS` | 30, 12, 300 | |
| `classify/excerpt.py` | `max_chars` | 2,500 | excerpt sent to the AI |
| `ai_worker.py` | `BATCH`, `STRIKES_BEFORE_FAILED`, `STRIKE_DEFER_S`, `ROBOTS_RETRY_S` | 20, 3, 300, 600 | |
| `title_worker.py` | `BATCH`, `MAX_OUTPUT_TOKENS`, `OVER_BUDGET_S` | 50, 3,000, 900 | |
| `autosend.py` | `PER_DAY_DEFAULT`, `PER_DAY_MAX`, `LOOK_BACK`, `SETTLE_AT_MOST` | 25, 200, 7 d, 6 h | automatic sending (20.8) |
| `zytheq.py` | `AUTO_EVERY_S`, `AUTO_RECHECK_S` | 20, 600 | how often the saved filters are looked at |
| `zytheq.py` | `MAX_JOBS_PER_SEND`, `MAX_CANDIDATES_PER_SEND`, `DESCRIPTION_MAX` | 2,000, 10, 30,000 | |
| | `HOLD_FOR_DESCRIPTION`, `RECHECK_OPEN_AFTER`, `BATCH`, `GAP_S` | 40 min, 1 h, 25, 0.25 | |
| | `RETRY_S` | 30, 120, 600, 1,800, 3,600, 10,800, 21,600 | |
| | `PAUSE_UNREACHABLE_S`, `PAUSE_REFUSED_S`, `CANDIDATES_TTL_S` | 30, 900, 300 | |
| `routes_zytheq.py` | `CONFIRM_ABOVE` | 200 | |
| `logos.py` | `GAP_S`, `BATCH`, `IDLE_S`, `DOWN_PAUSE_S`, `RETRY_DAYS`, `MIN_WIDTH` | 1.0, 100, 3,600, 900, 30, 32 | |
| `feed.js` | `PAGE_SIZE`, `POLL_MS`, `POLL_RETRY_MS` | 200, 20,000, 6,000 | |
| `common.js` | `STATUS_MS`, `UI_SCALE` | 20,000, 1.12 | |
| `health.js` | `REFRESH_MS`, `PAGE_SIZE` | 30,000, 100 | |

# Appendix B. Keys in the `settings` and `ui_state` tables, and in the browser

**`settings`**

| Key | Value | Written by |
|---|---|---|
| `filters` | the `FilterSettings` JSON | `apply_settings_change` only |
| `registry_load` | the last `RegistryStatus` | `RegistryLoader.reload` |
| `last_run_finished_at` | a timestamp | the cycle |
| `rescreen_pending` | `{company_id: [job_id, ...]}` | settings changes, the backfill |
| `title_rescreen` | `{company_id: [job_id, ...]}` | the title worker |
| `backfill_queued` | `{company_id: {job_id: queued_at}}` | the backfill |
| `backfill_gave_up` | `{company_id: {job_id: when}}` | the backfill |
| `last_purge_at` | a timestamp | the background step |
| `rules_version` | a number | `recheck_after_update` (12.2) |
| `experience_reread` | version, the job id it stopped at, finished | `reread_experience` (12.2) |
| `zytheq_presets` | the saved filters for automatic sending | `autosend.py` (20.8) |
| `title_ai_usage` | `{"day": "YYYY-MM-DD", "tokens": n}` | the title worker |

**`ui_state`**: `last_visit_at` (a timestamp; "mark all seen"), `last_filters` (the feed's `F` as a flat
object).

**Browser, `localStorage`**: `jobs.theme`, `jobs.density`, `jobs.rail` (which filter sections are open), `jobs.railCollapsed`, `jobs.export`,
`jobs.zytheq.people`, `jobs.zytheq.chosen`.
**Browser, `sessionStorage`**: `visitSince`, `jobs.feedOrder`, `jobs.feedView`, `jobsBackToFeed`, `jobs.settings.role`.

# Appendix C. Words used in this project

| Word | Meaning |
|---|---|
| ATS, hiring system, source system, family | the software a company posts its jobs with (Greenhouse, Workday, ...). In code: `ats_type`, `family`, `source_family` |
| adapter, reader | the module that reads one hiring system |
| board, tenant, site | one company's presence in a hiring system; identified by `ats_id` |
| first look, baseline | the first reading of a company, recorded without showing anything |
| live | a company whose first look is done |
| whole-list / paged | a source that returns every job in one request / one that must be paged |
| sweep | the daily full listing of a paged source |
| liveness check | re-asking one shown job's own page |
| cycle, check, run | one 15-minute round. The dashboard says "check"; the code and the `runs` table say cycle and run |
| main queue / directory queue | the owner's own lists / companies known only from the board directory (`community`) |
| taking turns | directory companies left for a later cycle because a shared host's time is used up |
| lane | the per-host queue in the fetcher |
| screen, rescreen | to run a job through title, location, details and decision; to do it again |
| backfill | showing jobs that predate a company's first look (`show_posted_since`, `first_look_days`); `jobs.backfilled` |
| provisional | a job shown before its description could be read |
| facts | what was read from a description (`Facts`) |
| unsure | a fact the rules could not settle; the only thing the AI is asked about |
| core | a title reduced to what decides its role |
| verdict | the stored answer for a core (AI or owner), or the Health page's overall state |
| group | a company list tag (`fortune500`, ...), or a set of postings that are the same job (`group_key`) |
| member | one posting inside a feed row that stands for several |
| shown / hidden | the decision's result; the feed only ever gets shown jobs (plus those hidden only for "US persons only") |
| held | a surge that was recorded without showing; or a feed arrival kept behind the "N new jobs" pill; or an outbox row waiting for its description |
| outbox | jobs waiting to go to Zytheq |
| night desk | the dashboard's look until 2026-12-13; gone. `docs/zytheq-ui/` still uses it, for Zytheq |
| rail, drawer | the feed's filter panel; the same panel sliding over the page on narrow windows |
| dock, bulk bar | the bar at the bottom of the feed while jobs are ticked |
| tint | the solid row colour of a role |
