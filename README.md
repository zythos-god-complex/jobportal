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
| name | Company name (the only required column; must be unique) |
| groups | `fortune500`, `unicorn`, `vc-sequoia`, `vc-a16z`, `vc-accel`, `vc-benchmark` (several separated by `\|`) |
| website | Company website |
| careers_url | Page listing its jobs |
| ats_type, ats_id | The job-board system (for example greenhouse) and the company's id in it. Leave empty if unknown |
| enabled | `yes` or `no` |
| notes | Free text |

If the file cannot be read, the last good list stays in force and Health shows why.

## Edit filters
Open the **Settings** page in the dashboard (roles to include/exclude, experience range, job types, toggles). Changes apply at once to jobs already stored.

## Show today's postings once
Normally the app shows only postings that are **new since it first looked** at a company. The setting `show_posted_since` in `config\app.yaml` makes one exception: any posting whose **own posted date** is on or after that day (a date like `2026-12-08`, read as your PC's local calendar day) is shown, even if it already existed when the app first looked. Older postings, and everything else, behave as before. The same filters (roles, US location, experience, job type) still apply, and these postings appear in the feed like any other new job (listed by their posted date).
- **Change the day:** edit the date in `config\app.yaml`, then **stop.bat** and **start.bat**.
- **It is one-time:** it stops working by itself 2 days after that day (companies you add later are never backfilled), and a posting that was not reached within 24 hours of being queued is given up. Still, blank it once today's postings have appeared.
- **Turn it off:** set `show_posted_since: ""` (blank) and restart the same way. Postings already shown stay shown (they are marked as backfilled and are not hidden again as "old"); postings still waiting in the queue are dropped.
- **Undated sources are excluded:** a company whose job list gives no posted date cannot be backfilled; its old postings stay hidden. Sources that give only a day count the whole day.
- It works through the backlog in batches (up to 200 postings per 15-minute cycle), so a large first pass takes a few cycles to appear.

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
