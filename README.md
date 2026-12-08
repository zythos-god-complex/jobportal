# Job portal (local)

A small program on your Windows PC. Every 15 minutes it looks at the career sites of a few thousand companies,
keeps only postings that are **new since you installed it** and that pass your filters, and shows them at
**http://127.0.0.1:8765** (reachable only from your own PC). No accounts, no profiles, no notifications.

> **Please read:** this software was written **without ever being run** (the owner ruled out testing). The first
> launch may show bugs. See "If something goes wrong" for how to send the first-run logs.

## Install (once)
1. Install **uv** if you do not have it: open PowerShell and run `winget install --id=astral-sh.uv -e`, then close that window.
2. Double-click **install.bat**. It installs Python and the libraries, creates `.env`, prepares the database and makes the app start at login (no admin rights).

## Start, stop, update
- **start.bat** starts the app with no window and opens the dashboard. If it is already running, it just opens the dashboard.
- **stop.bat** stops it.
- **update.bat** stops, downloads the newest version, updates libraries and the database, and starts again.
- **autostart-off.bat** stops it starting at login (run install.bat to turn that back on).

## Edit companies: `config/companies.csv`
Open in Excel, save as **CSV UTF-8** (plain "CSV" also works). Picked up on the next cycle. Close the file in Excel afterwards: Excel keeps it locked.

| Column | Meaning |
|---|---|
| name | Company name (the only required column) |
| groups | `fortune500`, `sp500`, `unicorn`, `cloud100`, `ai50`, `fast500`, `vc-sequoia`, `vc-a16z`, `vc-accel`, `vc-benchmark`, `community` (several separated by `\|`) |
| website | Company website |
| careers_url | Page listing its jobs |
| ats_type, ats_id | The job-board system (for example greenhouse) and the company's id in it. Leave empty if unknown |
| enabled | `yes` or `no` |
| notes | Free text |

If the file cannot be read, the last good list stays in force and Health shows why.

### The "Board directory" companies (group `community`)
Besides your own lists (Fortune 500, S&P 500, unicorns, Cloud 100, AI 50, Fast 500, the VC portfolios), the file holds a few thousand companies taken from public directories of Greenhouse, Ashby and Lever job boards. Their board id is known directly, so they work without any detection. Where they come from, how they were chosen and what was left out (staffing firms, job aggregators, demo boards): `data_src\README_boards.md`. Directory data: StoreSignal, "ATS job boards directory" (github.com/storesignalhq/ats-job-boards, CC BY 4.0) and gilmetdinov/ats-job-boards (MIT).
- **How often they are checked.** Greenhouse, Ashby and Lever each serve all their companies from one address, and the app asks each address at a fixed gentle pace (and only for about half of every 15 minutes, to stay a polite guest). Your own lists always come first and are checked every 15 minutes. The directory companies come after them and **take turns**: boards with 80 or more open jobs come round every cycle or two, boards with fewer than 20 about once an hour on Greenhouse and about every hour and a half on Ashby. Health shows a note such as "taking turns: 900 boards on api.ashbyhq.com wait for a later cycle"; that is normal, not an error.
- **First hours after adding them.** Each new company is read once (the first look), several hundred per cycle, so the whole directory needs an hour or two before every board is live. What it already had is recorded silently, except its postings from the last 2 days, which show up as they are read (see "A new company's recent postings" below).
- **Do not run `tools\build_registry.py` while the app is running.** Both talk to the same three addresses; together they go over Greenhouse's limit (it answers "too many requests"), and the app then halves its pace there for an hour. Stop the app first.
- **Too many jobs from them?** In the feed, tick the lists you want to see (every list except "Board directory", for example). To stop watching one company, set its `enabled` to `no`.
- **A company name looks odd** ("Lyrahealth"). Ashby and Lever do not publish the company name, so it is built from the board id. Rename it in the `name` column if you like.

## Edit filters
Open the **Settings** page in the dashboard (roles to include/exclude, experience range, job types, toggles). Changes apply at once to jobs already stored.

### Narrowing the feed
The filters on the left of the feed only narrow what you are looking at; they do not change what the app collects, and they are remembered between visits.
- **Location**: pick one or more states (the number is how many jobs are there). Type in the box to find a city as well ("austin", or "tx" for Texas and its cities). "US, state not given" holds jobs that say only "United States" or "Remote". Places are read from each job's location text, so an unusual spelling can land a job in "state not given".
- **Arrangement**: remote, hybrid or on-site. **Posted within**: the last 24 hours, 3 or 7 days (by the job's own posted date; when it has none, by when the app first saw it).
- **Level**: intern, junior, senior, staff, lead and so on, read from the words of the title. A title with no level word ("Software Engineer") is "No level in the title".
- **Experience**, **Group** (your lists), **Company**, **Job type**, **Visa and flags** work as before. "Reset filters" clears everything.

### Exporting what you see
**Export** (in the bar above the list) takes every job your filters show right now. Set the filters first, then:
- **Tick what to include**: title, company, location, link, role, level, arrangement, job type, experience, visa sponsorship, posted, first seen, company lists, notes, job description.
- **Pick the format**: Excel (CSV), Text, or JSON. **Download** saves a file to your Downloads folder; **Copy** puts the same thing on the clipboard.
- **Two quick picks**: "Links only" gives one link per line (paste it into a link opener to open every posting at once). "Everything, for Excel" gives one row per job with all columns.
- Your last choice is remembered. A job posted in several places is one row with all its places. Job descriptions come from this PC; a job whose description has not been read yet is left blank. In Excel, a very long description is cut at 32,000 characters.

## Show today's postings once
Normally the app shows only postings that are **new since it first looked** at a company. The setting `show_posted_since` in `config\app.yaml` makes one exception: any posting whose **own posted date** is on or after that day (a date like `2026-12-08`, read as your PC's local calendar day) is shown, even if it already existed when the app first looked. Older postings, and everything else, behave as before. The same filters (roles, US location, experience, job type) still apply, and these postings appear in the feed like any other new job (listed by their posted date).
- **Change the day:** edit the date in `config\app.yaml`, then **stop.bat** and **start.bat**.
- **It is one-time:** it stops working by itself 2 days after that day (companies you add later are never backfilled), and a posting that was not reached within 24 hours of being queued is given up. Still, blank it once today's postings have appeared.
- **Turn it off:** set `show_posted_since: ""` (blank) and restart the same way. Postings already shown stay shown (they are marked as backfilled and are not hidden again as "old"); postings still waiting in the queue are dropped.
- **Undated sources are excluded:** a company whose job list gives no posted date cannot be backfilled; its old postings stay hidden. Sources that give only a day count the whole day.
- It works through the backlog in batches (up to 200 postings per 15-minute cycle), so a large first pass takes a few cycles to appear.

## A new company's recent postings
When the app looks at a company for the first time (a row you added, or the board directory), everything already on its job board is recorded silently, so old postings do not flood the feed. One exception: postings whose **own posted date** is no more than **2 days** older than that first look count as new and go through your filters like any other new job. A company you add today shows what it posted yesterday and today, instead of nothing.
- **Change the number of days:** `first_look_days` in `config\app.yaml` (0 = off, at most 14), then **stop.bat** and **start.bat**.
- It is about a company's first look. Companies that are already live keep what was recorded then; nothing old is brought back.
- Sources that give no posted date cannot use it; their first look stays silent.
- It is separate from `show_posted_since` above, which is a one-time date for every company. Either one is enough for a posting to show.

## Titles the AI sorts
Your phrase lists (Settings, Roles) are the fast first step. A new job whose title matches none of them is sent to the AI,
about 50 titles per request, and each distinct title is asked only once: the answer is stored and reused for every later job
with that title. A job the AI puts in one of your roles shows up at its company's next check, a few minutes later than a
phrase match. Open **Settings, AI titles** to see every answer and change any of them; your choice is final. An exclude
phrase always wins over the AI. With no Groq key this step is off and only your phrases (and answers already stored) are used.
`title_ai_tokens_per_day` in `config\app.yaml` caps what titles may use (default 150,000 tokens a day).

## Edit the AI chain: `config/ai_chain.yaml`
A list of AI models tried in order for postings the fixed rules cannot read. Edit in Notepad, then **stop.bat** and **start.bat**. Only the *name* of the key variable is in this file, never the key.

## Groq key (optional)
The AI step needs a free key. Without one the app still works, using fixed rules only.
1. Create an account at **console.groq.com** and make an API key.
2. Open `.env` (in this folder) in Notepad and write `GROQ_API_KEY=` followed by your key, no spaces or quotes.
3. Save, then stop.bat and start.bat. Never share this file.

## Where things are
- Logs: `data\logs\jobportal.log` (at most 25 MB in total). Start-up crashes: `data\logs\startup_error.log`.
- Database: `data\jobportal.db`. Reports: `reports\coverage.csv` (opens in Excel).
- Keys are hidden (replaced by `[redacted]`) in logs.

## Health page: what the statuses mean
- **Working**: recent checks succeeded. "Baselining" means it is still silently learning which jobs already exist, so it shows nothing yet; that is by design.
- **Blocked**: the site refused us (challenge, 403, or its robots.txt). The app does not work around this. It is expected for some companies.
- **Unsupported**: no job list a program can read.
- **Needs review**: unclear job-board system, an id that stopped working, repeated errors for 2 hours, or a held surge. Often fixed by correcting `ats_type`/`ats_id` in the CSV.

The page also shows the last run, next run and the AI chain (healthy, cooling, or unhealthy with a reason).

## How to read coverage
Health shows counts by status and by job-board family. To see them without starting the app, open Command Prompt in this folder and run
`.venv\Scripts\python.exe -m jobportal coverage`. It prints working / blocked / unsupported / needs_review per group and per family (disabled companies are not counted). `reports\coverage.csv` gives the reason for every company. Some blocked or unsupported companies are normal.

## If something goes wrong
- **"Port is in use"** or the page will not open: another program uses 8765. Change `port:` in `config\app.yaml` and start again.
- **Excel says the CSV is locked / the app says it cannot read companies.csv**: close the file in Excel; the app retries.
- **Nothing appears at first**: normal. New jobs show only after the first baseline, and the first cycle can take a while.
- **start.bat says it did not start**: open `data\logs\jobportal.log` and `data\logs\startup_error.log`.
- **Sending the first-run logs**: stop the app, then send `data\logs\jobportal.log` (and `startup_error.log` if it exists) plus a screenshot of the Health page. Keys are redacted, but glance through the file first and do not send `.env`.
