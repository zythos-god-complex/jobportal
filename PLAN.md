# Local job portal: build plan

Status: built, but never run. Written 2026-12-07, built 2026-12-07 to 2026-12-08. The sections below are the original plan; section 0 says what was actually delivered and where it differs.

---

## 0. Build status (read this first)

**You asked for no testing at any point.** So no test was run, the app was never started, and no test files were written beyond the early fetch, adapter and filter tests that exist in `tests/` and have never been run either. Each module was written by one agent, re-read once by that agent, and then read adversarially by a reviewer. A second reviewer tried to refute every claimed bug before it was fixed. Expect bugs on your first launch.

**Delivered**

| Part | State |
|---|---|
| Fetch engine (polite client, robots.txt, per-host lanes, backoff, challenge detection) | Written. A stall found during detection was fixed by reading. |
| Adapters | 14 families: Greenhouse, Lever, Ashby, Workday, Oracle, SuccessFactors, iCIMS, Taleo, SmartRecruiters, Workable, Jobvite, Eightfold, Phenom, generic (sitemap and JobPosting). |
| Filters, title and location matching, show-or-hide decision, grouping | Written to your answers (open-ended years always shown, part-time shown, US-person flag). |
| Description reader | Rules written. AI chain written (Groq: `gpt-oss-120b`, `gpt-oss-20b`, `qwen3.8-27b`). |
| Store, cycle, new-only logic, scheduler, AI worker | Written. |
| Dashboard (Feed, Job detail, Settings, Health) | Written. |
| App entry point, Windows scripts, README | Written. The `.bat` files have never run on Windows. |
| Sending chosen jobs to Zytheq (tick rows in the feed, send window, outbox, background sender) | Written on 2026-12-09. Off until `ZYTHEQ_INBOX_URL` is in `.env`. README "Sending jobs to Zytheq"; `docs/ZYTHEQ-REPLY.md` has the request format. |
| Company registry | Built from ten lists plus a public directory of job boards. Numbers below. |

**Not delivered, because of the no-testing rule**

- The classifier accuracy report on 50+ labelled descriptions (the labelled corpus was not built).
- The timed full fetch cycle and the "well inside 15 minutes" check.
- Coverage numbers from a real run. The numbers below come from detection probes made from a cloud address.
- The Windows CI job (decision 17).
- Verification that the first fetch of each company baselines silently. This is the most important thing to watch on your first run.

**Company registry, as built (probes made from a cloud address on 2026-12-08)**

First build (six lists): 3,399 companies, 553 with a working source. Second pass the same day added four more lists and a public directory of job boards:

- **Lists added:** S&P 500 (500), Forbes Cloud 100 (100, 2025 edition), Forbes AI 50 (50, 2026), Deloitte Technology Fast 500 (500, 2025 rankings). Inc. 5000 is not included (its site answers with a CAPTCHA wall; not worked around). Russell 1000 is not included (S&P 500 used instead). Details: `data_src/README_curated.md`.
- **Board directory added:** public lists of Greenhouse, Ashby and Lever boards give the board id directly. 7,893 boards were read once; 3,453 with matching US jobs were kept, and 59 staffing firms, job aggregators, talent boards and demo boards are listed as left out. Details: `data_src/README_boards.md`.
- **Now:** 4,033 list companies after merging, plus 2,813 companies known only from the directory (group `community`). `config/companies.csv` has 6,862 rows: **3,808 with a working source and switched on** (was 553), 3,054 without.
- **By system (switched on):** Ashby 1,744, Greenhouse 1,700, Lever 133, Workday 74, Phenom 55, Oracle 35, SuccessFactors 21, Eightfold 20, iCIMS 10, generic 6, SmartRecruiters 5, Taleo 4, Jobvite 1.
- **By list (switched on):** Fortune 500 178, S&P 500 184, unicorns 179, Cloud 100 67, AI 50 39, Fast 500 86, Sequoia 201, a16z 245, Accel 207, Benchmark 26, directory only 2,813.
- 364 companies of your lists that had no source before got one through the directory (matched by name: Anduril, Ramp, Mistral AI, Replit, Flexport, Coinbase, Okta, Twilio and others). A namesake is possible in a few cases; the row's note says "matched by name".
- Detection of the 660 newly listed companies: verified 74, blocked 46, unsupported 10, needs review 530 (most Fast 500 companies have no website in the source).
- Fortune 500: Walmart, Amazon, Apple, Microsoft, Alphabet and Nvidia are still not covered (custom sites or bot challenges).

**How the cycle copes with seven times more companies (written, never run)**

- Greenhouse, Ashby and Lever each serve every board from one address, asked one request at a time at a fixed pace. The cycle now mixes those boards into the queue at each address's pace, so a long run of boards on one address cannot hold up the others.
- Your own lists are checked first, every cycle. The directory boards start when those are done, run alongside the background work, and take turns when there are more than fit: list requests use at most 8 of every 15 minutes per address. Larger boards come round more often than small ones.
- Seen on 2026-12-08: Greenhouse answered "too many requests" when two of my own runs overlapped (about 5 to 6 requests a second from one address). The app's own pace (3 a second) drew none in 28 minutes. Do not run `tools/build_registry.py` while the app runs.

**Known gaps and how to close them**

1. **No website for many companies.** The a16z list has names only and the unicorn list has no websites. The only automatic source (Wikidata) forbids it in robots.txt, so I did not use it. Fill `website` in `config/companies.csv` for companies you care about, then run `uv run python tools/build_registry.py --only-detect --resume` to detect them.
2. **Unicorn list is incomplete**: 646 of roughly 1,300 worldwide (CB Insights blocked the request). Benchmark is partial (46 of an unknown total). Sequoia and Accel come from their own sites.
3. **Blocks were measured from a cloud address.** Many Workday sites answered with a bot challenge. From your PC more of them may work. Re-run detection from your PC to refresh: `uv run python tools/build_registry.py --only-detect`.
4. **Known bug candidates**: a Taleo probe failed with a zlib "incorrect header check" decoding error (UnitedHealth), which may point to a response-decompression problem in `fetch/client.py`. The AI chain is not created at all when no Groq key is present (the Health page shows no chain rather than an unhealthy one). A paged source that fails mid-way restarts its baseline from page one.
5. **Slow sites**: Analog Devices and Nasdaq time out after 120 s during detection and stay in needs review.
6. **Directory names**: Ashby and Lever do not publish the company name, so about 1,400 directory companies are named from their board id ("Lyrahealth"). The staffing-firm filter for the directory is name based and will have missed some.

**First day of real use (2026-12-08 to 09): what the log and coverage file showed, and what was changed**

- **Backfill requests were never saved.** `show_posted_since` announced "N earlier jobs queued for screening" in every check, but a comparison bug meant the queue was never written, so those title-matching jobs were never screened. Fixed.
- **Fourteen very large boards could never finish their first look** (CVS, Dollar Tree, O'Reilly and others with 8,000 to 19,000 postings, Capital One just over Workday's 2,000 limit). Their readers stop at a page cap, the list never counted as complete, so each one was read again in full in every check: thousands of wasted requests per check, the background step always cut off at the time limit, and the steps after it (daily sweeps, the daily retry of blocked sites) never ran. Now a first look ends when a repeat pass turns up almost nothing unseen, and a full pass that stops short still counts as that day's sweep.
- **42 of 74 Workday companies were refused** with "too many requests" challenges. Each Workday tenant has its own address, so the app asked dozens of them at once. All Workday tenants now share one lane at one request a second. Blocked ones are retried once a day and should come back.
- **Two jobs were closed and reopened in every check** (their own page answers "gone" while the company's list still shows them). Now closed once; if the list brings one back, its page is no longer asked.
- **One Workday posting without a page address failed Johnson Controls' whole list.** Such postings are skipped now.
- **The Health chart marked a check red for a single failed company.** With thousands of companies that was nearly every check. It is red now only when the check itself failed or more than 2% of companies did.
- Not changed: nine Eightfold sites answer "access refused" from this PC and stay blocked (the rule is to leave a blocking site alone). About fifteen Phenom sites give no readable job description; their jobs show without the facts read from it.

**What to do first on your PC**

1. Follow `README.md` (install, `.env`, start).
2. Watch the Health page for the first hour. Expect a long silent baseline period (nothing shows by design).
3. Send me the first-run log (`data/logs/jobportal.log`) and `reports/coverage.csv`. That gives the real cycle time and coverage, and I fix what it shows.

---


Section 0 is the build status. Sections 1 to 3 are the original plan summary and decisions. Sections 4 onward are the full design.

---

## 1. The short version

**What you get.** One app on your Windows PC. Every 15 minutes it checks the career sites of roughly 2,000 to 3,000 companies (Fortune 500, US-hiring unicorns, and the Sequoia, a16z, Accel and Benchmark portfolios), keeps only postings that are new since you installed it and that pass your filters, and shows them in a plain page at `http://127.0.0.1:8765`. It starts by itself when you log in.

**How it works.**

1. A company list you can edit in Excel (`config/companies.csv`) says where each company's jobs live and which applicant tracking system (ATS) is behind the site.
2. One "adapter" per ATS family knows how to read that system's public job list. A generic adapter handles custom sites that publish a sitemap or structured job data.
3. The first fetch of each company is a silent baseline. After that, any job ID the app has not seen before is new.
4. New jobs go through title and US-location filters first. Only the survivors have their descriptions read, by rules first and by Groq's free AI only when the rules are unsure.
5. The dashboard shows the matches, newest first, and a Health page shows exactly which companies are working, blocked or unsupported.

**Build order.** Company lists, then ATS detection, then the fetch engine with the four biggest adapters, then filters and the description reader, then AI fallback, then the dashboard, then the remaining adapters, then Windows packaging, then a measured full run.

**Four things to know before you say yes.**

1. **Coverage will not be 100%.** Sites that challenge automated clients, sites whose robots.txt forbids it, and fully custom sites with no machine-readable job list will show as blocked or unsupported. My working estimate is 75 to 85% of companies working at launch. You get the real number, per company, on the Health page.
2. **"Within minutes" means 15 minutes at worst for most companies.** A job published just after a check waits for the next one. A few sources are slower by nature (sitemap-based sites often update once a day) and will be labelled as delayed.
3. **I am building from a cloud machine, and blocking depends on where requests come from.** Today, two of three Workday sites I tried answered my cloud address with a browser challenge. From a home connection that usually does not happen, but I cannot confirm it from here. The true coverage numbers come from the first run on your PC.
4. **Groq's free tier is small.** Per its docs today, each usable model allows about 200,000 tokens a day. With three models in the fallback chain that is roughly 400 to 600 AI checks a day. On a heavy day some jobs will show a "checking" badge for a while, using the rules-only reading until AI capacity returns.

---

## 2. Your answers, and what is still needed

**What you answered on 2026-12-07.**

| Question | Your answer |
|---|---|
| Windows version | Windows 11 |
| PC uptime | On 24/7 |
| Contact email in the app's User-Agent | None |
| Final check on your PC | You connect the PC folder to the session and I run the install and first cycles there |
| Open-ended experience ("N+ years") | Every open-ended posting shows, whatever the number |
| "US citizen or permanent resident only" wording | Counted under the US-persons flag: hidden by default, with a toggle |
| Borderline role titles | My call. See section 10. |
| Part-time jobs and jobs with no stated type | Both shown, each with a label |
| VC portfolios | Private and public companies both included |
| Groq key | Given during the build, through a secure form |
| Next step | Update the plan only. Do not build yet. |

**Still needed from you.**

1. **Your go-ahead to build.** Say so in chat when you have read this.

2. **A Groq API key, when I reach the AI step** (free, about 3 minutes):
   1. Go to `https://console.groq.com` and sign up. No card is required.
   2. Open **API Keys**, choose **Create API Key**, name it `jobportal`, and copy the key.
   3. Do not paste it into chat. I will open a secure form and you paste it there. On your PC the same key later goes in a file named `.env` in the app folder, as one line: `GROQ_API_KEY=your_key_here`.
   4. Open **Settings, then Limits** in the Groq console and tell me if the numbers for `openai/gpt-oss-120b` differ from 30 requests/minute, 1,000 requests/day, 8,000 tokens/minute, 200,000 tokens/day. The docs page did not clearly label which plan its table describes, so your account page is the authority.

3. **Your PC folder connected, at the final-check step.**
   1. On the PC, install Git and uv (uv installs the right Python and all libraries):
      `winget install Git.Git`
      `winget install astral-sh.uv`
   2. Download the app: `git clone https://github.com/zythos-god-complex/jobportal` (a browser window asks you to sign in to GitHub once). Put it somewhere like `C:\jobportal`, not directly in your user folder.
   3. In the Claude desktop app on that PC, open **Settings, then Claude Code, then Remote Control**, and add the `jobportal` folder.
   4. Tell me it is ready. I ask to use the folder, you approve the request, and I run the install, the first cycles and the report there.

   If the folder cannot be connected to this cloud session, there are two fallbacks: open a Claude Code session on the PC itself and continue there, or run one command and paste back the report.

Nothing here costs money. No admin rights are needed.

---

## 3. Decisions

"You chose" marks your answers. The rest are my defaults and stand unless you object.

| # | Topic | Decision |
|---|---|---|
| 1 | Stack | Python 3.13, SQLite, FastAPI with uvicorn, plain HTML and JavaScript with no build step. No Docker. |
| 2 | Address | `http://127.0.0.1:8765`, reachable only from your own PC. |
| 3 | Autostart | A shortcut in your Windows Startup folder. No admin rights, easy to remove. |
| 4 | VC portfolios | **You chose:** include every portfolio company still operating on its own, private or public. Acquired and shut-down companies go into `config/excluded_companies.csv` with the reason, so nothing vanishes silently. |
| 5 | "US-hiring" unicorns | All US-headquartered unicorns, plus foreign ones that show at least one US job when the registry is built. The rest stay in the file with `enabled = no`. |
| 6 | Benchmark | Benchmark publishes no portfolio page that I could find. I will assemble its list from public secondary sources and mark the provenance. |
| 7 | Fully custom sites (for example Google, Apple, Meta) | Try the generic adapter only. If it fails they are marked unsupported. One-off adapters for the biggest ones are on the suggestions list. |
| 8 | SmartRecruiters | Its API host's robots.txt disallows everyone except one named bot. I will read the hosted career pages instead, and mark the family unsupported if those are off limits too. |
| 9 | Headless browser | Used only by the one-time registry-building tool, to see which ATS a JavaScript-heavy careers page calls. Never used by the 15-minute checker. It stops and marks the company blocked if it meets a challenge or CAPTCHA. |
| 10 | Open-ended experience | **You chose:** every posting that states only a minimum ("2+ years", "7+ years", "at least 10 years") is shown, whatever the number. Only a bounded range that misses 3 to 6 is hidden, such as "0 to 2 years" or "8 to 10 years". Consequence: senior postings like "10+ years" appear in the feed. The feed's experience filter can narrow by stated minimum at any time, and the rule itself is a setting. |
| 11 | Job type | **You chose:** part-time jobs are shown with a "part-time" label, and jobs that state no type are shown labelled "type not stated". Internships stay excluded. |
| 12 | "US citizen or permanent resident" wording | **You chose:** counted under the "US persons only" flag (hidden by default), not under "US citizens only" (always hidden). |
| 13 | Clearance | "Required" and "must be able to obtain" are hidden. "Preferred" or "a plus" is shown with a label. |
| 14 | Borderline role titles (you left this to me) | Product Owner counts as Product Manager. "Member of Technical Staff" counts as Software Engineer. Applied Scientist and Machine Learning Scientist count as AI Engineer. Not included: DevOps, SRE and Platform Engineer (a different job family from the developer roles you listed), Data Scientist, and Research Scientist. Each is a one-line add in Settings. |
| 15 | Storage | Full description text only for jobs that currently match. For jobs that pass the title and US checks but fail another filter, I keep only the extracted facts (a few numbers and flags) so a Settings change takes effect instantly. Everything else: ID, title, first-seen time, plus the minimum bookkeeping needed to detect closure (company, last-seen time, open or closed). |
| 16 | Closed-job detection | Every 15 minutes for sources that return their whole list in one request. For paged sources: within 6 hours for jobs in your feed, within 24 hours for the rest. Detection of new jobs is every 15 minutes for everyone. |
| 17 | Windows testing | A free GitHub Actions job runs the test suite on a Windows machine on every change, since I am not building on Windows. It tests the code only and deploys nothing. Say no and I will drop it. |
| 18 | User-Agent | **You chose:** no contact email. |
| 19 | AI chain order | Decided by measured accuracy on the test set, not by guesswork. Starting order in section 11. |

---

## 4. What I checked today

These are live checks made on 2026-12-07 from a cloud machine, plus Groq's documentation as read the same day.

| Check | Result |
|---|---|
| Greenhouse public job board API | Works. One request returned a 747-job board. Gives a first-published date and an internal job ID shared by the same job posted in several locations. Supports conditional requests (a repeat request returned 304 Not Modified). |
| Lever public postings API | Works. Gives creation time, country, workplace type and all locations. Conditional requests work. Its robots.txt asks for a 1-second delay between requests. |
| Ashby public posting API | Works. One request returned a 185-job board with descriptions: 3.3 MB raw, 0.3 MB compressed. Gives published date, employment type and per-location country. Conditional requests work. |
| Ashby hosted-page data endpoint | Works, but robots.txt on that host disallows `/api/`, so the app will not use it. |
| Workday | One company's site answered normally (1,510 jobs, newest first). Two others answered with a browser challenge. Each Workday site's robots.txt lists all of that company's career sites and allows them. |
| Oracle Recruiting Cloud | Works. Sortable by posting date, newest first. Gives posted date, country and workplace type. |
| SmartRecruiters API | robots.txt: `Disallow: /` for everyone except LinkedInBot. |
| Workable | Returned "too many requests for resources that do not exist". Lesson: never guess company identifiers against Workable. |
| Groq models (docs) | Text models with listed limits: `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b` (preview). Each: 30 requests/min, 1,000 requests/day, 8,000 tokens/min, 200,000 tokens/day. |
| Groq deprecations (docs) | `llama-3.1-8b-instant` and `llama-3.3-70b-versatile` were shut down for free and developer accounts on 2026-08-16, although the models page still lists them. They are not in the chain. |
| Groq strict JSON output (docs) | Supported on `openai/gpt-oss-120b`, `openai/gpt-oss-20b` and `qwen/qwen3.8-27b`. Every field must be marked required. |
| Groq limits scope (docs) | "Rate limits apply at the organization level, not individual users." A `retry-after` header (seconds) is sent with a 429. |

Not probed today, so the details in section 7 come from prior knowledge and get confirmed during the build: SuccessFactors, iCIMS, Taleo, Jobvite, Eightfold, Phenom, Radancy, Avature and the smaller families.

---

## 5. Company registry

**Sources.**

| Group | Source | Expected size |
|---|---|---|
| Fortune 500 | Fortune's 2026 ranking, cross-checked against a second public copy | 500 |
| Unicorns | CB Insights unicorn tracker, cross-checked against Wikipedia's list | About 1,400 worldwide, about 800 US-based (third-party reading from September 2026; I take the live figure at build time) |
| Sequoia | `sequoiacap.com/our-companies` | To be counted |
| a16z | `a16z.com/investments` (official; a16z notes it omits investments it may not disclose) | To be counted |
| Accel | Accel's own site | To be counted |
| Benchmark | Public secondary sources, provenance recorded | To be counted |

Company websites come from the list sources where given, otherwise from Wikidata's "official website" field, otherwise from a manual lookup by me.

**Merge and de-duplication.** Match on website domain first, then on normalised name (lower case, legal suffixes such as Inc, Corp, LLC, Holdings removed). A company in several lists becomes one entry carrying every group tag. Parent and subsidiary stay separate only when they run separate career sites. Near-matches that the rules cannot settle are listed for me to resolve by hand.

**The file you edit: `config/companies.csv`.** Opens in Excel. One row per career source; a company with two career sites has two rows.

| Column | Meaning |
|---|---|
| `name` | Company name as shown in the dashboard |
| `groups` | One or more of `fortune500`, `sp500`, `unicorn`, `cloud100`, `ai50`, `fast500`, `vc-sequoia`, `vc-a16z`, `vc-accel`, `vc-benchmark`, `community`, separated by `\|` |
| `website` | Company home page |
| `careers_url` | Careers page. May be left blank for a new row. |
| `ats_type` | For example `greenhouse`, `workday`. Leave blank to auto-detect. |
| `ats_id` | The identifier the adapter needs, for example `stripe`, or `salesforce\|wd12\|External_Career_Site` |
| `enabled` | `yes` or `no` |
| `notes` | Free text |

Rules for the file:

- To add a company, add a row with at least `name` and `website`. The app detects the ATS on the next cycle, runs a silent baseline, and records the evidence.
- A filled-in `ats_type` and `ats_id` always win over auto-detection.
- Removing a row or setting `enabled = no` stops checking that company. Its jobs stay until they age out.
- If the file is malformed, the app keeps using the last good copy and shows the error on the Health page.

**Evidence.** For each company the app stores which page was examined, the pattern that matched, the matching snippet, the result of a live test call, and the time. This is shown on the Health page and exported to `reports/registry_evidence.csv`.

**Count before first run.** When the registry is built I give you: total companies, count per group, overlap between groups, count per ATS family, and count per status. The first fetch happens only after that.

---

## 6. ATS detection

Run once for the whole list by `tools/build_registry.py`, and by the app itself for any company you add later.

1. **Find the careers page.** Look on the home page for links whose text or address contains careers, jobs, join us or work with us. Then try `/careers`, `/jobs`, `careers.<domain>`, `jobs.<domain>`.
2. **Fetch it and follow redirects.** Record the redirect chain. Many career pages redirect straight to the ATS.
3. **Scan for fingerprints** in the final address, links, iframes, script addresses and inline data. Examples:

   | ATS | Fingerprint |
   |---|---|
   | Greenhouse | `boards.greenhouse.io/<token>`, `job-boards.greenhouse.io/<token>`, `grnh.se` |
   | Lever | `jobs.lever.co/<site>` |
   | Ashby | `jobs.ashbyhq.com/<org>` |
   | Workday | `<tenant>.wd<N>.myworkdayjobs.com/<site>` |
   | Oracle | `<host>.oraclecloud.com/hcmUI/CandidateExperience/…/sites/<site>` |
   | Taleo | `<company>.taleo.net/careersection/` |
   | SuccessFactors | `career<N>.successfactors.com`, `rmkcdn.successfactors.com` |
   | iCIMS | `careers-<company>.icims.com`, `<x>.icims.com/jobs` |
   | SmartRecruiters | `jobs.smartrecruiters.com/<Company>` |
   | Workable | `apply.workable.com/<account>` |
   | Jobvite | `jobs.jobvite.com/<company>` |
   | Eightfold | `<company>.eightfold.ai`, `/api/apply/v2/jobs` |
   | Phenom | `cdn.phenompeople.com`, `phApp.ddo` |
   | Radancy | `tbcdn.talentbrew.com` |
   | Others | Avature, BambooHR, Rippling, Gem, Teamtailor, Recruitee, Breezy, Personio, Pinpoint, UKG, ADP, Paylocity, Dayforce, Cornerstone, JazzHR |

4. **Go one level deeper** if nothing matched: follow up to five links that look like "view openings" or "search jobs".
5. **Render once in a headless browser** (registry tool only) if the page is built entirely by JavaScript, and read which job service it calls. A challenge or CAPTCHA ends the attempt; the company is marked blocked.
6. **Last resort for small companies:** try the company's name as an identifier against Greenhouse, Lever and Ashby, and accept it only if the returned board name or job links clearly belong to that company. Never against Workable.
7. **Verify** every candidate with a live call through the adapter. It must return a valid job list that belongs to the right company.
8. **Front-ends over another ATS.** Phenom, Radancy and similar sites often sit in front of Workday or another system. When the apply links reveal the underlying ATS, the registry points at that instead.

Outcomes: verified (goes live), blocked (reason recorded), unsupported (reason recorded), or needs review (ATS unclear, several candidates, or name mismatch). I resolve needs-review entries by hand, largest employers first, and hand you whatever remains as a list.

---

## 7. Adapters

One adapter per ATS family. Each provides the same three operations: list jobs (ID, title, locations, link, posted date when available), fetch one job's details, and test an identifier. Final build order follows the real company counts from the registry; the order below is my expectation.

| # | Family | Where the list comes from | Whole list in one request | Newest-first paging | Own posted date | Checked today |
|---|---|---|---|---|---|---|
| 1 | Greenhouse | Public job board API. Description fetched per job, only for jobs that pass the title and US checks. | Yes | Not needed | Yes | Yes |
| 2 | Workday | The JSON endpoint the career site itself calls, 20 jobs per page. Details per job. | No | Yes | Yes, in details | Partly |
| 3 | Ashby | Public posting API, descriptions included. | Yes | Not needed | Yes | Yes |
| 4 | Lever | Public postings API, descriptions included. US and EU hosts. | Yes | Not needed | Yes | Yes |
| 5 | Oracle Recruiting Cloud | Public REST endpoint the career site calls, sorted by posting date. | No | Yes | Yes | Yes |
| 6 | SuccessFactors | Career site search pages sorted by date (HTML), plus job pages. | No | Yes | Yes | No |
| 7 | iCIMS | Classic portals: search result pages (HTML). Newer "career sites": the JSON endpoint the page calls, sorted by posted date. | No | Yes | Usually | No |
| 8 | Taleo (older Oracle) | The JSON search endpoint the career section calls. | No | Yes | Yes | No |
| 9 | SmartRecruiters | Hosted career pages and the structured data on job pages. API not used (robots.txt). | No | To confirm | Yes | robots only |
| 10 | Workable | The JSON endpoint the hosted page calls. | No | To confirm | Yes | No |
| 11 | Jobvite | Hosted job list page (HTML), all jobs on one page. | Yes | Not needed | No | No |
| 12 | Eightfold | JSON endpoint the page calls, sortable by time. | No | Yes | Yes | No |
| 13 | Phenom | JSON endpoint the page calls, sortable by most recent. Used only when no underlying ATS is exposed. | No | Yes | Yes | No |
| 14 | Smaller families | Built only when the registry shows at least 5 companies on the family. Otherwise those companies go through the generic adapter. | Varies | Varies | Varies | No |
| 15 | Generic | See below. | No | By sitemap date | Often | Not applicable |

**Workday specifics.**

- A company can have several career sites on one tenant. The tenant's robots.txt lists them all, which is how the registry finds them.
- Newest-first order was observed on one tenant with an empty search. The registry tool confirms it per tenant, and a tenant that does not sort by date is treated as a full-paging source.
- Workday is reported to stop returning results past about 2,000 per query. To be verified. If true, large tenants are split by the site's own filters (country first) so each slice stays under the cap.
- A challenge page instead of JSON means blocked. No retries, no tricks.

**Generic adapter for custom sites.**

1. Read robots.txt for sitemap addresses. Find job page addresses in the sitemap and use each entry's last-modified date.
2. Fetch only addresses not seen before. Read the page's `JobPosting` structured data (title, date posted, location, employment type, description).
3. If there is no sitemap, look for a job list in structured data on the careers page itself.
4. If none of that exists, the company is marked unsupported with the reason "no machine-readable job list".

Companies covered this way are labelled "delayed source" because sitemaps often refresh only daily.

---

## 8. Fetch engine

**The 15-minute cycle.**

1. Take the run lock. If a run is still going when the next tick arrives, that tick is skipped and logged. Runs never overlap.
2. Reload `companies.csv` if it changed.
3. Check every enabled company for new jobs. Requests fan out across hosts in parallel, each host in its own rate-limited lane.
4. For each new job: title check, US check, then details and rules for the survivors.
5. With whatever time is left before the 10-minute mark, do background work: continuing baselines, the closure sweep for paged sources, liveness checks for jobs in your feed, and a once-daily single re-probe of blocked companies.
6. At 13 minutes, stop starting new work. Anything unfinished goes to the front of the next cycle and is reported on the Health page.
7. Save each company's results as it completes, record the run, and signal the dashboard to refresh.

**Sleep and wake.** Your PC is on 24/7, so this should rarely matter, but it is handled. The scheduler compares the wall clock with the next due time every 30 seconds. After sleep it sees one overdue run, runs once, and schedules the next for 15 minutes later. Missed runs are not replayed.

**Politeness.**

| Rule | Setting |
|---|---|
| User-Agent | `JobPortalLocal/1.0 (personal single-user job reader; checks every 15 min)`. No contact address, as you chose. |
| Overall concurrency | 16 requests in flight at most |
| Per host | One request at a time, at least 1 second apart, with 30% random jitter |
| Shared ATS hosts | Lever 1 per second (its robots.txt asks for this). Greenhouse up to 3 per second and Ashby up to 2 per second, because hundreds of companies share one host and most answers are "not modified". Halved for an hour after any 429. |
| Conditional requests | Store each list's ETag or Last-Modified and send it back. A 304 counts as a successful check with nothing to parse. |
| Compression | Always requested |
| 429 and 5xx | Honour `Retry-After`. Otherwise back off 2 s, 8 s, 30 s, then give up for this cycle. Repeated failures put the company in a growing cool-off: 15 min, 30 min, 1 h, up to 6 h. |
| robots.txt | Fetched per host, cached 24 hours, checked for every address. Disallowed means blocked with that reason. A missing robots.txt (any 4xx) means no restrictions. An erroring one (5xx) means treat as disallowed until it recovers. `Crawl-delay` is honoured. |
| Blocks | 401, 403, challenge pages, CAPTCHA markers, or HTML where JSON was expected: mark blocked, record the evidence, move on. One quiet re-probe per day. |
| Off limits | Logins, cookies from a signed-in session, CAPTCHA solving, proxies, pretending to be a browser. |

**Expected cycle time.** Roughly 2,500 to 3,500 list requests per cycle plus a small number of detail requests. Shared-host lanes set the pace: about 600 Greenhouse companies at 3 per second is a little over 3 minutes. My estimate is 4 to 8 minutes per cycle. The first run is different: silent baselines for paged sources take a few hours in the background and show nothing by design.

If the measured cycle does not fit well inside 15 minutes, I report the real time and propose a tiered schedule (for example, sources with a history of frequent postings every 15 minutes, the long tail every 30).

**Traffic.** A few hundred megabytes a day, mostly small "not modified" answers.

---

## 9. "New only" logic

**Per-company states:** new, then baselining, then live.

- **Baselining.** Every job seen is recorded as already seen and none is shown. A company goes live only after one complete, error-free listing. A partial listing keeps it in baselining.
- **Live.** A job ID not in the seen set is new. If the posting carries its own date and that date is before the company's baseline time, it is recorded as old and not shown.
- **Companies added later** go through the same silent baseline.
- **First-look window (added later, `first_look_days`, default 2).** During a company's first look, and afterwards, a posting whose own date is no more than 2 days older than that first look counts as new instead of old. It is screened like any new job and marked so that no later re-check hides it as old. Postings without a date stay silent. This reuses the path of the one-time `show_posted_since` setting.
- **Surge guard.** For sources with no posted dates, if a live company suddenly shows more new jobs than 25 or 40% of its known open jobs (whichever is larger), the batch is held, the company is marked needs review, and nothing floods your feed. This catches a company switching ATS or renumbering its jobs.

**Closing jobs.**

- Whole-list sources: a job missing from two consecutive successful listings is closed. Two, so a single short response cannot close jobs by mistake.
- Paged sources: jobs in your feed have their own page re-checked about every 6 hours (gone means closed). A full sweep of each company runs about once a day, spread across cycles.
- A failed or partial fetch never closes anything.
- A closed job that reappears with the same ID is reopened, not shown as new.
- Closed jobs are deleted 45 days after closing.

**Same job, several locations.** One row in the feed. Grouping uses the ATS's own shared ID where it has one (Greenhouse's internal job ID). Otherwise: same company, same normalised title, same description text with location lines removed, first seen within a few days of each other.

---

## 10. Filters

All defaults below are editable on the Settings page. Checks run cheapest first, so most jobs are rejected before any description is fetched.

**Order:** title, then US location, then (details fetched) posted-date check, job type, extracted facts, always-hide rules, experience, toggles.

**Title matching.** Titles are normalised first: lower case, punctuation removed, abbreviations expanded ("Sr." to senior, "SWE" to software engineer), and comma forms un-reversed ("Engineer, Software" to "software engineer"). A role matches when at least one include phrase appears as whole words and no exclude phrase does. A job matching two roles takes the first in this order. Titles left out on purpose (DevOps, SRE, Platform Engineer, Data Scientist, Research Scientist) are simply absent from the include lists rather than excluded, so "Software Engineer, DevOps" still matches.

| Role | Include | Exclude |
|---|---|---|
| Product Manager | product manager, product management, product owner, product lead, group product manager, technical product manager | project manager, program manager, product marketing, production manager |
| Business Analyst | business analyst, business systems analyst, business analysis, IT business analyst, technical business analyst | (none) |
| AI Engineer | AI engineer, ML engineer, machine learning engineer, GenAI engineer, generative AI engineer, LLM engineer, applied AI engineer, MLOps engineer, NLP engineer, deep learning engineer, computer vision engineer, applied scientist, machine learning scientist, and research engineer when the title also names AI or ML | manager, director |
| Software Engineer | software engineer, software developer, software development engineer, SDE, backend, back end, frontend, front end, full stack, fullstack, web developer, mobile engineer, iOS engineer or developer, Android engineer or developer, application developer, member of technical staff | engineering manager, director, sales engineer |
| Cybersecurity | security engineer, security analyst, SOC, security operations, application security, AppSec, cloud security, product security, cybersecurity, information security, InfoSec, security architect, penetration tester, red team, detection engineer, incident response, threat intelligence, vulnerability management, DevSecOps | security guard, security officer (unless with "information" or "cyber"), physical security, loss prevention |

**Location.** Structured country fields are used where the ATS gives them. Otherwise location text is parsed against a bundled list of US states, abbreviations, major US cities and country names. A job is kept when at least one location is in the US or the location is unclear, and dropped only when every location is positively outside the US. A bare "Remote" with no country is kept and labelled "remote, country not stated".

**Experience.** Default 3 to 6 years.

| The posting says | Result |
|---|---|
| Only a minimum: "2+ years", "7+ years", "at least 5 years", "minimum of 10 years", or a bare "4 years of experience" | Shown, whatever the number |
| A bounded range that overlaps 3 to 6: "2 to 4 years", "5 to 8 years" | Shown |
| A bounded range that misses 3 to 6: "0 to 2 years", "8 to 10 years" | Hidden |
| No years at all | Shown, labelled "experience not stated" |

The Settings page offers two stricter alternatives for the first row: show only 2+ through 6+, or show only a minimum of 3 to 6. The feed also has its own experience filter, which narrows what is on screen by stated minimum without changing this rule.

**Job type.** Full-time, contract, contract-to-hire and part-time are shown, each labelled. A job that states no type is shown, labelled "type not stated". Internships are excluded.

**Always hidden.** Security clearance required. US citizens only.

**Hidden by default, with a toggle.** "US persons only" export-control wording.

**Toggle, off by default.** Hide jobs that say they will not sponsor visas.

**When you change a setting.** Stored facts are re-checked immediately, so the feed updates at once. If you add role keywords, the stored titles of open jobs first seen after baseline are re-screened, and details are fetched for the new matches.

---

## 11. Reading job descriptions

**What is extracted:** minimum and maximum years, sponsorship (offered, not offered, not mentioned), US-citizen requirement, US-person requirement, clearance (required, preferred, none), job type, work arrangement. Each fact is stored with the sentence it came from and whether rules or AI produced it.

**Rules first.** Structured ATS fields are used before text. Then patterns:

- **Years.** "5+ years", "3 to 5 years", "at least four years", "minimum of 3 yrs" and similar, including numbers written as words. A number counts only near words such as "experience", or inside a requirements section. Ignored: company age ("for over 20 years"), minimum age ("18 years or older"), benefit vesting, and the like. Required sections outrank preferred ones.
- **Sponsorship.** "Will not sponsor", "unable to sponsor", "without sponsorship now or in the future" mean not offered. "Visa sponsorship available" means offered. A screening question in the application form is not a stance.
- **Citizenship and US person.** "Must be a US citizen" is citizen-only. ITAR, EAR, "US person", and "citizen or permanent resident" set the US-person flag.
- **Clearance.** Secret, Top Secret, TS/SCI, "active clearance", "ability to obtain a clearance". "Preferred" and "a plus" are recorded as preferred.

Each field is marked sure or unsure. Unsure cases include: several conflicting year figures, degree-dependent alternatives ("BS with 5 years or MS with 3"), a trigger word such as "sponsor" or "clearance" with no clear pattern around it, and hedged wording ("may require").

**AI second.** Called only when a job has passed the title and US checks and at least one field is unsure.

- **What is sent.** Not the whole description. Only sentences containing trigger words, one neighbour on each side, and requirement-section headings, capped at about 2,500 characters.
- **What is asked.** Strict JSON against a fixed schema, with a short quoted evidence sentence per field.
- **Validation.** The schema must validate, years must be between 0 and 30 with minimum no greater than maximum, and each evidence quote must actually appear in the text sent. Anything else is rejected.
- **Merging.** AI fills only the fields the rules were unsure about. A rule that was sure is never overridden.
- **Cache.** Results are stored against a hash of the text sent plus the prompt version. Nothing is classified twice, including the same job posted for several locations.
- **Sites that opt out.** If a host's robots.txt carries a content signal refusing AI input, its descriptions are never sent to AI; rules only.

**Fallback chain, in `config/ai_chain.yaml`.** Each entry: provider, model, name of the environment variable holding the key. Starting order:

| Order | Provider | Model | Key variable |
|---|---|---|---|
| 1 | groq | `openai/gpt-oss-120b` | `GROQ_API_KEY` |
| 2 | groq | `openai/gpt-oss-20b` | `GROQ_API_KEY` |
| 3 | groq | `qwen/qwen3.8-27b` (preview) | `GROQ_API_KEY` |

All three use the same key on purpose. Groq counts limits per organization and per model, so the extra capacity comes from the extra models, not from extra keys.

| Event | What the app does |
|---|---|
| Limit nearly reached (from Groq's rate-limit headers) | Switches to the next entry before a 429 happens |
| 429 | Honours `retry-after`, cools that entry down until then, uses the next entry |
| 401 or 404 | Marks the entry unhealthy with the reason, shows it on the Health page, uses the next entry. Re-tested on restart, on a config change, or by a button on the Health page. |
| Three 5xx in a row | Marks the entry unhealthy for 30 minutes, then re-tests it |
| Invalid or unvalidated answer | One try on the next entry, then treated as unavailable for that job |
| Every entry unavailable | The job keeps its rules-only reading, stays queued, and is retried when the earliest cool-down ends |
| Startup | Asks Groq for its current model list and flags any chain entry whose model is gone |

A job waiting for AI appears in the feed straight away with a "checking" badge. The AI queue runs separately from the fetch cycle, so slow AI never delays a check.

**Capacity.** About 1,000 to 1,400 tokens per call against 200,000 tokens per model per day gives roughly 400 to 600 calls a day across the chain, newest jobs first. Groq's docs say cached tokens do not count toward limits; I will test whether a fixed prompt prefix earns that here.

**Keys.** Read from `.env` only. `.env` is excluded from Git. A log filter redacts key values, and a test fails the build if a key string ever reaches a log line.

---

## 12. Dashboard

Plain HTML, one small script, one small stylesheet, no outside files loaded. Four pages.

**Feed (`/`).**

- One table, newest first: title, company, group, location, arrangement, job type, experience, sponsorship label, first seen ("12 min ago").
- Clicking the title opens the company's own posting in a new tab.
- Jobs for several locations are one row ("Austin, TX +3"), expandable.
- Filters and search work instantly because all matching jobs are loaded once and filtered in the browser: role, group, company, arrangement, job type, experience, hide-no-sponsorship, show-US-person-flagged, free-text search.
- Your last filters are saved by the app, so they survive a browser restart.
- **New since last visit.** Jobs first seen after you last had the dashboard open carry a NEW mark. The mark stays for the whole visit, including on jobs that arrive while you watch, and clears when you close the tab or press "Mark all seen".
- **Auto-refresh.** The page asks the app every 20 seconds whether a fetch has finished and loads only what changed. A status line shows the last check and the time to the next.

**Job detail.** Extracted facts, the sentence behind each, whether rules or AI (and which model) produced it, which role keyword matched, how the location was judged, posted date, first seen, source ATS, all locations, and the link.

**Settings (`/settings`).** Role include and exclude lists, experience range, job types, the three toggles. The company list and AI chain are files; the page shows where they are and what is loaded.

**Health (`/health`).**

- Last run (start, duration, requests, new jobs, matches, errors), next run, whether one is running now, cycle times for the last day.
- Coverage summary by status and by ATS family.
- Per-company table: status, reason, ATS, last successful fetch, open jobs seen, matches, consecutive failures. Filterable to problems only. Also written to `reports/coverage.csv` each cycle.
- AI chain: each entry's state, cool-down end, reason if unhealthy, calls and tokens today, queue length.

**Statuses.**

| Status | Meaning |
|---|---|
| Working | Recent checks succeeded |
| Blocked | The site refused us, by challenge, 403, or robots.txt |
| Unsupported | No adapter fits and there is no machine-readable job list |
| Needs review | ATS unclear, identifier stopped working, repeated errors for 2 hours, or a held surge |

A company still in its silent baseline shows as working with a "baselining" note.

Not included, as you asked: profiles, application tracking, notifications, accounts.

---

## 13. Storage

One SQLite file, `data/jobportal.db`.

| Table | Holds |
|---|---|
| `companies` | Registry row, status and reason, baseline time, last success, failure count, saved ETags |
| `detection_evidence` | What was found where, and the verification result |
| `seen_jobs` | Every job ever seen: company, job ID, title, first seen, last seen, open or closed |
| `jobs` | Jobs that passed title and US checks: extracted facts, evidence sentences, locations, link, group key, AI state. Description text (compressed) only while the job currently matches. |
| `ai_cache` | Text hash to validated AI result |
| `ai_chain_state` | Health, cool-downs and daily counts per chain entry |
| `runs` | One row per cycle |
| `settings`, `ui_state` | Filters, saved dashboard state, last-visit marker |

- Each fetch updates rows in place. Raw responses are never stored.
- Expected size: 0.3 to 1 GB, almost all of it the seen-jobs list.
- Closed jobs are removed from both job tables 45 days after closing.
- Schema changes ship as numbered migrations that `update.bat` applies.

---

## 14. Running on Windows

| Task | How |
|---|---|
| Install | `install.bat`: installs Python and libraries through uv, creates `.env` from a template, adds the Startup shortcut |
| Start | `start.bat`: starts the app with no console window and opens the dashboard. If it is already running, it just opens the dashboard. |
| Stop | `stop.bat` |
| Update | `update.bat`: stops, pulls the latest version, updates libraries, applies migrations, starts |
| Start at login | Automatic after install. `autostart-off.bat` removes it. |
| Edit companies | Open `config/companies.csv` in Excel, save as CSV UTF-8. Picked up on the next cycle. |
| Edit filters | Settings page |
| Edit AI chain | `config/ai_chain.yaml` in Notepad, then restart |
| Logs | `data/logs/jobportal.log`, capped at 25 MB in total |

One process holds both the scheduler and the web server. It binds to `127.0.0.1` only, so nothing else on your network can reach it and no firewall prompt is expected.

**Project layout.**

```
jobportal/
  install.bat  start.bat  stop.bat  update.bat  autostart-off.bat
  README.md  PLAN.md  pyproject.toml  uv.lock  .env.example
  config/     companies.csv  excluded_companies.csv  ai_chain.yaml  app.yaml
  src/jobportal/
    registry/   loading the CSV, ATS detection, fingerprints
    fetch/      HTTP client, rate limits, robots.txt
    adapters/   one file per ATS family, plus generic
    pipeline/   cycle, new-only logic, filters, grouping
    classify/   rules, excerpt builder, AI chain
    store/      database and migrations
    web/        API and the dashboard files
  tools/      build_registry, record_fixture, eval_classifier, first_run_report
  tests/      adapters, fixtures, pipeline, classifier cases
  data/       database and logs (not in Git)
  reports/    coverage.csv, registry_evidence.csv (not in Git)
```

---

## 15. Tests and acceptance

| Area | Tests |
|---|---|
| Every adapter | Runs against saved real responses, with no network: list parsing, paging and stop-at-seen, detail parsing, 304 handling, 429 with `Retry-After`, 5xx, and a saved challenge page that must produce "blocked" |
| New-only logic | Silent baseline, partial baseline stays silent, new detection, posted-date guard, surge guard, two-miss closing, reopen, company added later, 45-day purge |
| Scheduler | No overlap, one catch-up run after simulated sleep, hard stop at the deadline, carry-over |
| Filters | About 200 real titles with expected role or no match. About 200 real location strings with expected US, non-US or unclear. |
| Classifier | At least 60 real job descriptions drawn from several ATS families, weighted toward hard cases (defense and aerospace for clearance and export wording, varied sponsorship phrasing, degree-dependent years). I label the expected minimum years, maximum years, sponsorship, citizenship, US-person and clearance for each. |
| AI chain | Simulated 429 with `retry-after`, 401, 404, three 5xx, every entry down, invalid JSON, evidence quote not in text |
| Keys | A fake key must never appear in any log output |
| Dashboard API | Each endpoint, settings round trip, last-visit marker |
| Windows | The whole suite on a Windows runner |

**Classifier report.** Accuracy per field for rules alone and for rules plus AI, with every miss listed. Targets: at least 95% on clearance and citizenship with no missed "required" case, at least 90% on years, at least 90% on sponsorship. I report the real numbers whether or not they meet the targets.

**Done means.**

1. All tests above pass, on Linux and on Windows.
2. The classifier report is delivered.
3. Three consecutive real cycles across the full registry are timed, first from the cloud, then on your PC through the connected folder. Each is well inside 15 minutes, or you get the real time and a tiered schedule proposal.
4. You have the coverage numbers from your PC: working, blocked, unsupported, needs review, in total and per group.
5. You have the handover in section 18.

---

## 16. Build sequence

After you confirm, I build straight through. I stop only for a decision that changes scope or cost.

| Step | Work | You see |
|---|---|---|
| 1 | Collect the six lists, merge, de-duplicate, tag | Raw counts per group and overlaps |
| 2 | Detect and verify the ATS for every company; resolve needs-review by hand, largest first | **The final company count**, the split by ATS family, and the adapter build order it implies |
| 3 | Database, fetch engine, scheduler, new-only logic, with Greenhouse, Workday, Ashby and Lever | |
| 4 | Title and location filters, rules-based description reader, the labelled test set | Rules-only accuracy |
| 5 | AI chain with fallback. I open the secure form for your Groq key here. | Rules-plus-AI accuracy, measured against the live models |
| 6 | Dashboard: feed, detail, settings, health | |
| 7 | Remaining adapters in coverage order, then generic | Coverage after each |
| 8 | Windows scripts, README | |
| 9 | Full timed runs from the cloud, tuning | Cycle time and cloud-side coverage |
| 10 | You connect the PC folder (section 2). I run the install and the first cycles there and fix what your PC reveals. I ask before installing any software on it. | Real coverage and cycle time |
| 11 | Handover | Section 18 |

**Things that would make me stop and ask:**

- The measured cycle cannot fit in 15 minutes without a tiered schedule.
- A whole ATS family turns out to be off limits (as SmartRecruiters may be), changing coverage for a group by more than a few points.
- The merged company count lands far outside 2,000 to 3,000.
- Anything that would cost money.

---

## 17. Risks

| Risk | Effect | What the plan does about it |
|---|---|---|
| Blocks differ between my cloud address and your home address | Coverage numbers I measure are not yours | Detection facts are address-independent. Status is measured again on your PC. |
| A site starts blocking after weeks of polling | That company goes quiet | It is marked blocked on the Health page the same cycle, never silently. Rates halve automatically after any 429. |
| Groq retires or renames models (three were shut down in August 2026) | AI checks fail | The chain skips dead entries, the Health page names them, startup checks the live model list, and the fix is a one-line edit in `ai_chain.yaml`. |
| Free AI capacity runs short on heavy days | Longer "checking" badges | Rules-only reading is shown meanwhile. Queue is newest first. |
| Unicorn and VC lists go stale | New companies missing | You can add rows yourself. Refreshing the lists is a suggestion in section 19. |
| A company changes ATS | Its identifier stops working | Needs review after 2 hours of failures; the surge guard stops a flood of false "new" jobs. |
| ATS front-ends change their page endpoints | An adapter breaks for many companies at once | Health page shows the family failing. Fixtures make the fix quick to test. |
| Windows-specific behaviour I cannot see from here | Install or sleep/wake problems | Windows test runner, plus step 10 on your PC. |
| Some ATS terms of use restrict automated reading of even public pages | A provider may object or block | Low rates, honest identification, robots.txt respected, immediate stop on any block, personal use only. |

---

## 18. What you get at the end

1. The app in the repository, with `install.bat`, `start.bat`, `stop.bat`, `update.bat`.
2. Coverage numbers from your PC: working, blocked, unsupported, needs review, in total, per group and per ATS family, with the reason for every company that is not working.
3. The measured cycle time over at least three runs.
4. The classifier accuracy report with every miss listed.
5. A one-page README: start, stop, update, edit companies, edit filters, edit the AI chain, where the logs are, what each Health status means.
6. A short list of what I would improve next.

---

## 19. Suggestions for later (not built unless you ask)

1. **One-off adapters for the largest custom sites** (Amazon, Google, Apple, Microsoft, Meta), which no ATS family covers.
2. **A second free AI provider in the chain.** The chain format already accepts any provider with an OpenAI-style API; adding one roughly doubles daily AI capacity.
3. **Quiet hours.** Check less often overnight US time, when almost nothing is posted, to cut requests by about a third.
4. **A monthly list refresh** that proposes newly minted unicorns and new portfolio companies for you to approve.
5. **More VC portfolios**, using the same registry tool.
6. **Salary extraction** from descriptions and from ATS pay-range fields.

---

## Sources

- Groq docs: [rate limits](https://console.groq.com/docs/rate-limits), [models](https://console.groq.com/docs/models), [structured outputs](https://console.groq.com/docs/structured-outputs), [deprecations](https://console.groq.com/docs/deprecations)
- [Fortune 500, 2026 ranking](https://fortune.com/ranking/fortune500/2026/explore/)
- [a16z investment list](https://a16z.com/investments/)
- [Sequoia, Our Companies](https://sequoiacap.com/our-companies/)
- Unicorn counts (third-party reading of the CB Insights tracker): [Second Talent](https://www.secondtalent.com/resources/countries-with-most-unicorns/)
- Workday's share of the Fortune 500: [SHRM](https://shrm.org/topics-tools/news/talent-acquisition/workdays-ats-top-choice-fortune-500), [Geekflare citing Jobscan 2026](https://geekflare.com/guides/ats-stats/)
- Live endpoint and robots.txt checks listed in section 4 were made directly on 2026-12-07.
