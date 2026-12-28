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

### Companies without a career site
About 2,500 rows are switched off, most of them because no job board was found when the list was built. The app looks for them itself, one company at a time, all day beside the normal checks: first companies whose board stopped working, then the Fortune 500 and S&P 500, then the rest. For a company without a website it first tries the company's name as an address (.com, .ai, .io) and takes it only if that site carries the company's name. What it finds and has tested is used from the next check on. Your file is not changed; if you fill in `ats_type` and `ats_id` for that company, your entry wins.
- See what it did: `finder:` lines in `data\logs\jobportal.log`, and the reason column on the Health page (tab "Not set up").
- **Leave one out:** delete its row, or write `manual:` in its `notes`.
- **Turn it off:** add the line `find_sources: false` to `config\app.yaml`, then **stop.bat** and **start.bat**.

### Whose turn comes when
Your own lists are checked every 15 minutes. The board directory and the Workday companies take turns, and a company's turn comes sooner the more jobs in your roles it has posted in the last three weeks: with one such job about three times as often as a company that never posts any, with twelve about eight times. It costs no extra requests.

### Workday companies are checked about every 30 to 45 minutes
Workday counts all its customers' pages together and soon answers "too many requests". So the app asks it once every 3 seconds, lets its about 190 companies take turns, and pauses all of them for five minutes when it is told to slow down. Health may show "taking turns" or "checks put off" for them; that is normal.

### The "Board directory" companies (group `community`)
Besides your own lists (Fortune 500, S&P 500, unicorns, Cloud 100, AI 50, Fast 500, the VC portfolios), the file holds a few thousand companies taken from public directories of Greenhouse, Ashby and Lever job boards. Their board id is known directly, so they work without any detection. Where they come from, how they were chosen and what was left out (staffing firms, job aggregators, demo boards): `data_src\README_boards.md`. Directory data: StoreSignal, "ATS job boards directory" (github.com/storesignalhq/ats-job-boards, CC BY 4.0) and gilmetdinov/ats-job-boards (MIT).
- **How often they are checked.** Greenhouse, Ashby and Lever each serve all their companies from one address, and the app asks each address at a fixed gentle pace (and only for about half of every 15 minutes, to stay a polite guest). Your own lists always come first and are checked every 15 minutes. The directory companies come after them and **take turns**: boards with 80 or more open jobs come round every cycle or two, boards with fewer than 20 about once an hour on Greenhouse and about every hour and a half on Ashby. Health shows a note such as "taking turns: 900 boards on api.ashbyhq.com wait for a later cycle"; that is normal, not an error.
- **First hours after adding them.** Each new company is read once (the first look), several hundred per cycle, so the whole directory needs an hour or two before every board is live. What it already had is recorded silently, except its postings from the last 2 days, which show up as they are read (see "A new company's recent postings" below).
- **Do not run `tools\build_registry.py` while the app is running.** Both talk to the same three addresses; together they go over Greenhouse's limit (it answers "too many requests"), and the app then halves its pace there for an hour. Stop the app first.
- **Too many jobs from them?** In the feed, tick the lists you want to see (every list except "Board directory", for example). To stop watching one company, set its `enabled` to `no`.
- **A company name looks odd** ("Lyrahealth"). Ashby and Lever do not publish the company name, so it is built from the board id. Rename it in the `name` column if you like.

## The dashboard's look
- **Theme**: it follows Windows by default. The round button at the top right changes it (System, Light, Dark).
- **The status pill** at the top right shows when the app last checked and when it will next. Click it for the details (next check as a countdown, how long the last one took, first-look progress).
- **Click a job** to read its detail page. The **Open posting** button there (and the arrow at the end of a row, or **Enter**) opens the company's own page. **Esc** goes back to the feed.

## Edit filters
Open the **Settings** page in the dashboard (roles to include/exclude, experience range, job types, toggles). Changes apply at once to jobs already stored.

### Narrowing the feed
The filters on the left of the feed only narrow what you are looking at; they do not change what the app collects, and they are remembered between visits. They are in four groups (Job, Eligibility, Company, Workflow). Click a section's name to open or close it; when it is closed it shows what is set in it. The button at the left of the search box (or the **[** key) hides the whole panel. Under the toolbar, the role buttons and a row of small chips show what is on; press a chip's cross to remove just that one, or **Clear all**.
- **Location**: pick one or more states (the number is how many jobs are there). Type in the box to find a city as well ("austin", or "tx" for Texas and its cities). "US, state not given" holds jobs that say only "United States" or "Remote". Places are read from each job's location text, so an unusual spelling can land a job in "state not given".
- **Workplace**: remote, hybrid or on-site. **Posted within**: the last 24 hours, 3 or 7 days (by the job's own posted date; when it has none, by when the app first saw it).
- **Level**: intern, junior, senior, staff, lead and so on, read from the words of the title. A title with no level word ("Software Engineer") is "Level not stated".
- **Applicant system**: the job board a company uses (Greenhouse, Ashby, Lever, Workday and so on). Useful before sending jobs to Zytheq, because the system decides how applying works.
- **Sent status**: "Not sent" hides jobs you already sent; "Sent" shows only those. With two or more people there is also "Not sent to" each name. It appears once Zytheq is set up.
- **Experience**, **Company list** (your lists), **Company**, **Job type** and **Eligibility** (visa sponsorship, US persons only) work as before. **Clear all** removes every filter.

### Exporting what you see
**Export** (in the bar above the list) takes every job your filters show right now. Set the filters first, then:
- **Tick what to include**: title, company, location, link, role, level, arrangement, job type, experience, visa sponsorship, posted, first seen, company lists, notes, job description.
- **Pick the format**: Excel (CSV), Text, or JSON. **Download** saves a file to your Downloads folder; **Copy** puts the same thing on the clipboard.
- **Two quick picks**: "Links only" gives one link per line (paste it into a link opener to open every posting at once). "Everything, for Excel" gives one row per job with all columns.
- Your last choice is remembered. A job posted in several places is one row with all its places. Job descriptions come from this PC; a job whose description has not been read yet is left blank. In Excel, a very long description is cut at 32,000 characters.

### Ticking jobs
Every row has a tick box (it shows when you point at the row). The first tick brings up a bar at the bottom of the window. The **x** key ticks the highlighted row; Shift+click takes everything in between.
- **Select all** ticks every job your filters show, also the ones further down the list. So: set the filters first, then Select all.
- Only jobs you can see through the filters stay ticked. Change a filter and the ticks on jobs it hides are dropped.
- From the bottom bar: **Export** (the ticked jobs only) or **Send to Zytheq**. **Clear** or Esc removes the ticks.

## Sending jobs to Zytheq (optional)
Zytheq is your own job-application helper. The app can put the jobs you tick into Zytheq's Job inbox, for the people you choose. Nothing is sent unless you press Send or turn on Auto-send (below), and nothing is applied to from here: applying starts in Zytheq.

**Set it up once**
1. Open `.env` (in this folder) in Notepad.
2. Add a line `ZYTHEQ_INBOX_URL=` followed by your Zytheq inbox address with its key, all on one line, no spaces or quotes.
3. Save, then stop.bat and start.bat.

That address is a password. Keep it in `.env` only: never in a chat, never in another file. The app hides it in its logs, does not store it in the database and never shows it in the browser.

**Send**
1. In the feed, filter down to what you want, tick jobs (or **Select all**).
2. Press **Send to Zytheq** in the bottom bar. Tick who it is for. The list of people comes from Zytheq; several can be ticked and each gets a copy.
3. Press Send. Above 200 jobs it asks a second time. One send takes at most 2,000 jobs.

The same button is on every job's own page.

**Auto-send: new jobs go to a person by themselves**
1. In the feed, set the filters for that person (role, place, level, experience and so on).
2. Press **Auto-send** above the list, choose the person, and press **Turn on**. The window says how many jobs of the last 7 days match, so you know what to expect.
3. From then on every new job that matches goes to that person, also when the page is closed. The app itself has to be running.

- Only jobs found after you turned it on are sent. For the ones already in the feed, tick them and press Send.
- At most 25 jobs a day go to each saved filter; you can change the number. The rest goes the next day, newest first.
- A job waits until its description has been read, so the filter works on the real facts (experience, visa and so on).
- A job that matches two people goes to both. Add the filter "Not sent" to a person's saved filter if they should only get what nobody else got.
- In the same window: switch a saved filter off, load it into the feed, replace it, or remove it.

**What happens next**
- Each sent job shows a small status with the person's name in the "Sent to" column: Waiting while it is on its way, Sent once Zytheq has it, Failed if it could not be delivered. Hover it for details.
- Sending happens in the background, a few jobs a second. If Zytheq cannot be reached, the jobs wait on this PC and go out when it works again.
- A job sent minutes after it appeared may wait a little (40 minutes at most) until its description has been read, so Zytheq gets the full text.
- A job already sent to a person is not sent to that person again, unless you tick "Send again the ones already sent".
- **Outbox** (in the bar above the list) opens the outbox: what failed and why, what is waiting, and the latest that went through. "Try again" is there.
- A job in several places is sent once. If the Location filter is on, the posting in the place you filtered for is the one sent.

## Company logos
The feed and the job page show a company's logo where one can be found, and a letter tile otherwise.
- The app asks a free logo service once per company (Google's icon service, then DuckDuckGo's) for the icon of the company's website, about one a second in the background, and keeps the picture in `data\logos`. Your browser loads logos from the app only.
- Those two services are told the company's website name, nothing else. No account or key is needed.
- Only companies with a `website` in `config\companies.csv` can get one. Most "Board directory" companies have none, so they keep the letter tile; fill in `website` for the ones you care about.
- A company with no usable picture is asked again after 30 days. Logos appear after a page reload.
- **Better logos with Logo.dev (optional):** open `.env` in Notepad and add a line `LOGO_DEV_KEY=` followed by your Logo.dev **publishable** key (it starts with `pk_`), no spaces or quotes. Save, then **stop.bat** and **start.bat**. The app then asks Logo.dev first, and fetches every company's logo again once so all of them get the better picture. Logo.dev's free plan asks for a "Logos provided by Logo.dev" link; the dashboard does not show one.
- **Turn it off:** add the line `company_logos: false` to `config\app.yaml`, then **stop.bat** and **start.bat**. Pictures already saved stay; delete the `data\logos` folder to remove them.

## Show today's postings once
Normally the app shows only postings that are **new since it first looked** at a company. The setting `show_posted_since` in `config\app.yaml` makes one exception: any posting whose **own posted date** is on or after that day (a date like `2026-12-08`, read as your PC's local calendar day) is shown, even if it already existed when the app first looked. Older postings, and everything else, behave as before. The same filters (roles, US location, experience, job type) still apply, and these postings appear in the feed like any other new job (listed by their posted date).
- **Change the day:** edit the date in `config\app.yaml`, then **stop.bat** and **start.bat**.
- **It is one-time:** it stops working by itself 2 days after that day (companies you add later are never backfilled), and a posting that was not reached within 6 hours of being queued is given up. Still, blank it once today's postings have appeared.
- **Turn it off:** set `show_posted_since: ""` (blank) and restart the same way. Postings already shown stay shown (they are marked as backfilled and are not hidden again as "old"); postings still waiting in the queue are dropped.
- **Undated sources are excluded:** a company whose job list gives no posted date cannot be backfilled; its old postings stay hidden. Sources that give only a day count the whole day.
- It works through the backlog in batches (up to 400 postings per 15-minute cycle), so a large first pass takes a few cycles to appear.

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
phrase always wins over the AI. Titles that are clearly another kind of job (nurse, cashier, driver) and jobs outside the US
are not sent at all. The phrases "front end" and "back end" count only beside a software word (engineer, developer, web and
so on), because shops call their checkout area the front end. With no Groq key this step is off and only your phrases (and answers already stored) are used.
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
- Keys are hidden (replaced by `[redacted]`) in logs. So is the Zytheq inbox address.

## Health page: what the statuses mean
- **Working**: recent checks succeeded. "Baselining" means it is still silently learning which jobs already exist, so it shows nothing yet; that is by design.
- **Blocked**: the site refused us (challenge, 403, or its robots.txt). The app does not work around this. It is expected for some companies.
- **Unsupported**: no job list a program can read.
- **Needs review**: unclear job-board system, an id that stopped working, repeated errors for 2 hours, or a held surge. Often fixed by correcting `ats_type`/`ats_id` in the CSV.

The page also shows the last run, next run and the AI chain (healthy, cooling, or unhealthy with a reason).

**Posted to found** on that page is how long new jobs were online before they were in your feed, over the last week: half of them were found within the large number, nine in ten within the second one. It uses only job boards that give the exact time, and time the app was off counts too. It appears once there are enough new jobs to say.

## How to read coverage
Health shows counts by status and by job-board family. To see them without starting the app, open Command Prompt in this folder and run
`.venv\Scripts\python.exe -m jobportal coverage`. It prints working / blocked / unsupported / needs_review per group and per family (disabled companies are not counted). `reports\coverage.csv` gives the reason for every company. Some blocked or unsupported companies are normal.

## If something goes wrong
- **"Port is in use"** or the page will not open: another program uses 8765. Change `port:` in `config\app.yaml` and start again.
- **Excel says the CSV is locked / the app says it cannot read companies.csv**: close the file in Excel; the app retries.
- **Nothing appears at first**: normal. New jobs show only after the first baseline, and the first cycle can take a while.
- **start.bat says it did not start**: open `data\logs\jobportal.log` and `data\logs\startup_error.log`.
- **Sending the first-run logs**: stop the app, then send `data\logs\jobportal.log` (and `startup_error.log` if it exists) plus a screenshot of the Health page. Keys are redacted, but glance through the file first and do not send `.env`.
