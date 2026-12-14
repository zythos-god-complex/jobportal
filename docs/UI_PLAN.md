# Dashboard redesign: UI and UX plan

> **Superseded on 2026-12-13** by `docs/UI-UX-HANDOFF.md`. The look described below ("night desk") is gone; use the newer plan.

Status: built. The structure in this plan (filter rail, two-line rows, detail page order, Settings sections, Health verdict and tiles) is what the app has. The **look** described in section 4 was replaced on 2026-12-08 after the first build came out too plain.

**The look as built ("night desk").** Dark by default, with a light theme and a follow-Windows option in the header switch. Near-black canvas with a warm ember glow and a faint dot grid. A floating glass header. Geist for the interface, Geist Mono for numbers and small labels, Instrument Serif italics for the big moments (the feed headline, job titles on the detail page, quoted sentences). All three fonts are open-licence files bundled in `static/fonts`. One accent, an amber-to-coral gradient, means new or live. Green, amber and red only mean good, caution and problem. Additions over the plan: a headline band on the feed ("6 new jobs") with a ring counting down to the next check, role filters as pills above the list, a search bar above the list, and coloured letter tiles standing in for company logos (nothing is fetched).

Your brief, as I understood it: the product works, now make it look genuinely good without hurting usability. No per-job actions (no hide, save or applied). Job detail stays a separate page. Free hand on the design.

---

## 1. The short version

**The idea: a wire, not a spreadsheet.** This app's whole value is time: it catches a posting minutes after a company publishes it. So the redesign organises everything around time. The feed becomes a ledger with a time gutter down the left edge, day headings, and one colour that means exactly one thing: *new since you last looked*.

**Three rules the whole design follows.**

1. **The job title is the hero.** Everything else on a row is quieter than the title.
2. **Colour means something or it isn't there.** Yellow means new. Blue means "you can act here" or "your current selection". Green, orange and red appear only for good, caution and problem. Everything else is ink and paper.
3. **Silence for unknowns.** Today the feed prints "not stated" up to three times per row. In the new design an unknown is a quiet dash, so the facts that *are* stated stand out.

**What changes for you day to day.**

| Today | After |
|---|---|
| A row of nine dropdowns and boxes | A filter rail on the left: every option visible, with a live count next to each, one click to toggle |
| Nine equal-weight columns | A two-line row: title on top, company and location under it, four aligned fact columns on the right |
| "last check 9:03:05 · next in 15 s" (that is the page refreshing, not the job check) | "Checked 4 min ago · next check in 11 min", or "Checking now" |
| Empty page while the first look runs | A panel that says what is happening and how far along it is |
| Job detail is a dump of 16 fields with values like `not_needed` and `Us` | A page that answers three questions in order: what is it, why am I seeing it, what does the posting say |
| Settings is one long column of text boxes with Save at the bottom | Sections with a side index, phrase chips, rules explained by example, and a save bar that appears when something changed |
| Health opens with a table of raw numbers, then 3,408 company rows, most of them "disabled" | One verdict sentence first, then five tiles, then detail. The company table opens on "Problems", and the 2,855 companies that were never set up sit behind their own tab |

**What does not change.** Every function you have now stays (section 9 is a checklist). No new product features. No per-job actions. Detail stays its own page. Nothing is loaded from the internet. Still plain HTML, one stylesheet, one script, no build step.

---

## 2. Decisions for you to confirm

| # | Choice | My recommendation | Alternative |
|---|---|---|---|
| 1 | Fonts | Bundle two open-licence font files with the app (IBM Plex Sans and IBM Plex Mono, about 250 KB together). It looks the same everywhere and gives the design its character. | Use Windows' own fonts (Segoe UI Variable and Cascadia Mono). Zero extra files, looks more like a standard Windows app. |
| 2 | Theme | Follow Windows' light or dark setting, with a switch in the header to override. | Light only. |
| 3 | Row density | Comfortable (two-line rows, about 14 jobs per screen at 1080p) with a switch to Compact (about 22). | Compact by default. |
| 4 | New count in the browser tab title, like "(3) Jobs" | Yes. It is passive and only visible if you look at the tab. | No, if that counts as a notification to you. |
| 5 | A "New only" quick view at the top of the feed | Yes. It is the existing NEW mark used as a filter. | Leave it out. |
| 6 | Previous / next job buttons on the detail page | Yes. Lets you step through the feed without going back each time. | Leave it out. |

Items 4 to 6 are the only places where the plan adds a small convenience beyond restyling. Say no to any and it is dropped.

---

## 3. What I saw in your screenshots

**Feed**

- The filter row is the first thing the eye lands on, and it is the least important thing on the page.
- All nine columns have the same weight. The title does not stand out from "fortune500".
- "not stated" appears five times across three rows. It drowns the real facts.
- The "details" link is tiny and easy to miss. The location "+4" is styled as a link although it expands in place.
- The status line counts down to the next page refresh (every 20 seconds). What you actually want to know is when the next job check is.
- Group shows the raw code `fortune500`.

**Job detail**

- No header or navigation at all. The only way back is the browser's Back button.
- Raw internal values: `oracle / oracle`, `Us`, `not_needed`, `yes`.
- "Open the company's posting" is a small text link, although it is the main thing to do on this page.
- Facts with no evidence ("Citizen only: no", "Clearance: none") take as much room as the ones that matter.

**Settings**

- Ten text boxes in one column. No sign of which role you are in once you scroll.
- "Ai engineer" capitalisation. Save is at the bottom with no feedback and no warning about unsaved changes.
- The open-ended experience rule is a dropdown. It is the most consequential setting on the page and nothing shows what it does.

**Health**

- "Running now: yes" and "Deadline hit: no" are answers to questions you have to know to ask.
- The company table is 3,408 rows, and the first screens are all "disabled, needs review, ATS not detected yet". The 9 real problems are buried.
- Dates read as `8/12/2026`, which is ambiguous between 8 December and 12 August.

**Not design problems, but visible in the screenshots.** These are listed in section 11 so they are not lost: the same Albertsons job appears as two rows; a cycle is noted as "cancelled" when you ran stop.bat.

---

## 4. Design system

### 4.1 Type

| Use | Font | Notes |
|---|---|---|
| Everything you read | IBM Plex Sans (variable file, SIL Open Font Licence, bundled in `/static/fonts`) | Fallback: Segoe UI Variable, Segoe UI, system-ui |
| Times, counts, IDs, file paths | IBM Plex Mono (same licence, bundled) | Fallback: Cascadia Mono, Consolas. Digits line up in columns. |

Scale (pixels, line height in brackets):

| Token | Size | Used for |
|---|---|---|
| `display` | 28 (34), weight 600 | Job title on the detail page, Health verdict |
| `h1` | 22 (28), 600 | Page titles |
| `h2` | 16 (24), 600 | Section headings |
| `title` | 15 (22), 600 | Job title in a feed row |
| `body` | 14 (20), 400 | Default text |
| `meta` | 13 (18), 400 | Company line, table cells |
| `small` | 12 (16), 500 | Chips, column headings, captions |

Column headings and section eyebrows are 12 px, medium weight, slightly letter-spaced, in the muted colour. No all-caps anywhere except the three-letter NEW mark.

### 4.2 Colour

Every pair below was checked against the WCAG AA contrast rule (4.5 to 1 for text). The lowest text pair is 4.69.

| Token | Light | Dark | What it is for |
|---|---|---|---|
| `page` | `#F5F6F8` | `#0E1014` | Page background |
| `surface` | `#FFFFFF` | `#161920` | Cards, the feed list, panels |
| `sunken` | `#EEF0F4` | `#1E222B` | Row hover, input backgrounds, quiet chips |
| `line` | `#DDE1E8` | `#2A2F3A` | Hairlines between rows and sections |
| `line-strong` | `#8B93A3` | `#6B7385` | Input and button outlines |
| `ink` | `#14171F` | `#ECEEF2` | Titles and main text |
| `ink-2` | `#454D5E` | `#B3BAC8` | Company line, secondary text |
| `ink-3` | `#636B7C` | `#8F97A8` | Times, captions, unknown dashes |
| `action` | `#2447D6` | `#9DB0FF` | Focus ring, selected filters, links in running text |
| `action-fill` | `#2447D6` with white text | `#3D5BE8` with `#ECEEF2` text | The one primary button per page |
| `action-soft` | `#E6EBFD` | `#1C2548` | Background of a selected filter |
| `new` | `#FFD60A` | `#FFD60A` | The NEW mark, the new-row edge, the divider |
| `new-soft` | `#FFF7D1` | `#2B2607` | Faint tint behind a new row |
| `good` / soft | `#17703F` / `#E3F5EA` | `#5BD08D` / `#11301F` | Working, healthy, "sponsors visas" |
| `caution` / soft | `#8A4B00` / `#FDEFD3` | `#F2B24A` / `#33260A` | Needs review, cooling down, US-persons flag |
| `problem` / soft | `#B42323` / `#FCE8E8` | `#FF8A8A` / `#3A1717` | Blocked, failed, "no sponsorship" |
| `visited` | `#6A6480` | `#9A93B5` | A job title whose posting you have already opened |

The greys lean slightly blue so they sit comfortably with the blue action colour.

**Role colours.** Each role gets a small dot, always shown next to the role's name or in a row where the legend is on screen, never as the only signal.

| Role | Light | Dark |
|---|---|---|
| Product Manager | `#7C4DE8` | `#A98BFF` |
| Business Analyst | `#0B8F8A` | `#3CC9C2` |
| AI Engineer | `#C2338C` | `#F06BBB` |
| Software Engineer | `#2F6FE4` | `#6FA2FF` |
| Cybersecurity | `#C85A12` | `#F59A52` |

### 4.3 Space, shape, depth

- Spacing steps: 4, 8, 12, 16, 24, 32, 48 px. Nothing in between.
- Corners: 6 px for inputs, buttons and chips; 10 px for cards and panels; fully round for dots and the status pill.
- Depth: hairlines, not shadows. One soft shadow exists, for things that float above the page (menus, the "new jobs" pill, the save bar).
- Content width: the feed list is capped at 1,180 px and the filter rail is 272 px, so on your 1,850 px window the layout sits centred instead of stretching edge to edge.

### 4.4 Chips

A chip is a small rounded label. There are four kinds and no others.

| Kind | Look | Used for |
|---|---|---|
| Quiet | `sunken` background, `ink-2` text | Group ("Fortune 500", "a16z"), "delayed source", "+4 locations" |
| Meaning | Soft colour background, matching text, a small icon | "No sponsorship" (problem), "Sponsors visas" (good), "US persons only" (caution), "Clearance preferred" (caution) |
| Live | Quiet chip with a pulsing dot | "AI checking" |
| New | Solid yellow, ink text, bold | NEW |

Arrangement, job type and experience are *not* chips in the feed. They are plain text in aligned columns, because a column of plain words is faster to scan than a column of boxes.

### 4.5 Icons

One small file of line icons, `/static/icons.svg`, drawn at 16 px with a 1.5 px stroke (a subset of the Lucide set, ISC licence, bundled). About 18 icons: external link, chevron, search, clock, check, alert, block, refresh, sun, moon, copy, filter, close, flag, building, pin, sparkle for AI, arrow left.

### 4.6 Motion

- Hover and focus changes: 120 ms.
- Expanding locations or a section: 160 ms.
- A job that arrives while you watch: its row fades from the yellow tint to normal over 1.2 seconds.
- "Checking now" and "AI checking": a slow pulse on the dot.
- All of it switches off if Windows is set to reduce motion.

### 4.7 Wording and formats

- Dates: `8 Dec, 9:03 am`. Never `8/12/2026`.
- Recent times: `4 min ago`, `2 h ago`, then `Yesterday 4:12 pm`, then the date.
- Time gutter in the feed: `4m`, `17m`, `2h`, `Mon`.
- Names are written for people: "Fortune 500", "a16z", "Oracle Recruiting", "AI Engineer", "United States", "Rules", "Not needed".
- Unknown values: a dash in tables, "Not stated" in sentences.

---

## 5. Shared frame

```
+------------------------------------------------------------------------------------------------+
| (o) Jobs     Feed [3]   Settings   Health (.)          (*) Checked 4 min ago . next in 11 min  ◐ |
+------------------------------------------------------------------------------------------------+
```

- **Left:** a small mark (a yellow dot inside a ring) and the word Jobs.
- **Navigation:** Feed, Settings, Health. The current page is underlined in the action colour. Feed carries the count of new jobs. Health carries a small dot that is green, orange or red, so a problem is visible from any page.
- **Status pill (right):** always the truth about the job check, not the page refresh.

  | State | Pill reads |
  |---|---|
  | Idle | green dot, "Checked 4 min ago · next in 11 min" |
  | Running | pulsing blue dot, "Checking now" |
  | First look still under way | pulsing blue dot, "First look: 428 of 553 companies" |
  | No check for over 30 min | orange dot, "Last check 47 min ago" (links to Health) |
  | The page cannot reach the app | red dot, "Can't reach the app. Is it running? Use start.bat." |

- **Theme switch:** system, light, dark. Remembered in the browser.
- The job detail page gets this same header. Today it has none.
- A "Skip to content" link is the first thing the Tab key reaches.

---

## 6. Feed

**Its one job:** let you see what is new, scan it fast, and open a posting.

```
+------------------------------------------------------------------------------------------------+
| (o) Jobs     Feed [3]   Settings   Health (.)          (*) Checked 4 min ago . next in 11 min  ◐ |
+----------------------+-------------------------------------------------------------------------+
| [/ Search titles,   ]|  7 jobs    [ All ] [ New 3 ]                    Compact | Comfortable   |
| [  companies, places]|                                                                         |
|                      |  Role . Company . Location          Arrangement Type      Exp     Visa  |
| ROLE                 | ----------------------------------------------------------------------- |
| [x] * Product     1  |  TODAY                                                                   |
| [x] * Analyst     0  | ||17m  * Vice President - Core Experiences Product Manager  [NEW]      > |
| [x] * AI          0  | ||     JPMorgan Chase  (Fortune 500)  New York, NY                       |
| [x] * Software    6  | ||                                   -           Full-time 7+ yrs [No sp]|
| [x] * Security    0  | ----------------------------------------------------------------------- |
|                      | ||17m  * Front End Entry Level  [NEW]                                  > |
| GROUP                | ||     Albertsons  (Fortune 500)  Redmond, WA  [+4]                      |
| [ ] Fortune 500   7  | ||                                   -           Part-time -       -     |
| [ ] Unicorn       0  | ----------------------------------------------------------------------- |
| [ ] Sequoia       0  |  ====== 2 new since your last visit at 8:40 am .  Mark all seen ======   |
| [ ] a16z ...         | ----------------------------------------------------------------------- |
|                      |   1h   * Senior Software Engineer, Payments                            > |
| COMPANY              |        Stripe  (Sequoia) (a16z)  Remote, United States                   |
| [ Find a company   ] |                                      Remote      Full-time 5+ yrs [Spons]|
|   Albertsons      2  | ----------------------------------------------------------------------- |
|   JPMorgan Chase  1  |  YESTERDAY                                                               |
|                      |   Mon  * Security Engineer, Detection                                  > |
| ARRANGEMENT          |        ...                                                               |
| ( ) Any (o) Remote.. |                                                                         |
| JOB TYPE  ...        |                                                                         |
| EXPERIENCE           |                                                                         |
| min [0] to [ ] yrs   |                                                                         |
| [x] include unstated |                                                                         |
| VISA AND FLAGS       |                                                                         |
| [ ] Hide no-sponsor  |                                                                         |
| [ ] Show US-persons  |                                                                         |
|                      |                                                                         |
| Reset filters        |                                                                         |
+----------------------+-------------------------------------------------------------------------+
```

(The wireframe folds each row onto three lines to fit the page. On screen a row is two lines: title on the first, company and location on the second, with the four fact columns on the right spanning both.)

### 6.1 The filter rail

- Stays in place while the list scrolls.
- **Search** is at the top. Press `/` anywhere to jump to it, `Esc` to clear it.
- **Every option shows a live count** of how many jobs in the current feed it would match. An option with zero is dimmed, not hidden, so the list never jumps around.
- **Role** and **Group** are tick lists. Today they are single-choice dropdowns; ticks let you see "Product and AI" together. All roles ticked is the same as "Any".
- **Company** is a search box over a short list, most jobs first. With 553 companies a dropdown is the wrong tool.
- **Arrangement** and **Job type** are small button groups: Any, Remote, Hybrid, On-site, Not stated; Any, Full-time, Part-time, Contract, Contract-to-hire, Not stated.
- **Experience**: the same two number boxes and "include not stated" tick as now.
- **Visa and flags**: the two existing ticks, with plain names.
- A filter that is on is drawn in the action colour. The heading of a group with something selected gets a small blue dot, and "Reset filters" becomes active. You can always tell at a glance what is applied.
- Your filters are remembered exactly as now.

### 6.2 The row

| Part | Where | Detail |
|---|---|---|
| Time gutter | Far left, mono, muted | When the app first saw the job: `17m`, `2h`, `Mon`. Hover shows the exact time and the posting's own date. |
| New edge | A 3 px yellow bar on the row's left edge, plus a faint yellow tint | Only on jobs first seen since your last visit. |
| Role dot | Before the title | The role's colour. Hover names the role and the phrase that matched. |
| Title | Line 1, 15 px, semibold, ink | Clicking it opens the company's own posting in a new tab, as now. An "opens in new tab" arrow appears on hover. Once you have opened a posting, its title turns the muted `visited` colour. Your browser does that by itself; the app stores nothing. |
| NEW chip, "AI checking" chip | After the title | |
| Company | Line 2, 13 px, medium weight | |
| Group chips | After the company | "Fortune 500", "a16z". Quiet. |
| Location | After the groups | First US location. "+4" is a button that opens the full list under the row. |
| Flag chips | End of line 2 | "US persons only", "Clearance preferred", "Remote, country not stated", "Delayed source". Only when they apply. |
| Arrangement, Type, Experience | Three aligned text columns on the right | Remote / Hybrid / On-site; Full-time / Part-time / Contract; "7+ yrs", "3 to 5 yrs". Unknown is a muted dash, with "not stated" on hover and for screen readers. |
| Visa | Fourth column | A red-tinted "No sponsorship" chip or a green-tinted "Sponsors" chip. Empty when the posting says nothing. This is the only coloured fact, because it is the only one that can rule a job out by itself. |
| Details | Far right | A chevron button labelled "Details". Always visible, stronger on hover. Opens the detail page. |

The column headings stay pinned under the header while you scroll.

### 6.3 New since last visit

- New rows carry the yellow edge, tint and NEW chip for your whole visit, exactly as now.
- A yellow rule is drawn under the last new row: "2 new since your last visit at 8:40 am · Mark all seen".
- "New 3" at the top filters the list to just the new ones.
- **Jobs that arrive while you are looking never move the list under your cursor.** If you are at the top, they slide in with a fade. If you have scrolled down, a floating pill appears at the top, "2 new jobs", and clicking it takes you up.

### 6.4 Day headings

"Today", "Yesterday", then "Mon 7 Dec". They scroll with the list. They make the time gutter readable at a glance and break a long list into pieces.

### 6.5 States

| State | What you see |
|---|---|
| Loading | Six grey placeholder rows shaped like real rows. No spinner. |
| First look under way, nothing to show yet | A panel in place of the list: "Taking a first look at your companies. 428 of 553 done. Jobs that already exist are recorded quietly and not shown. New ones will appear here as companies publish them." With a progress bar and the time of the next check. |
| First look done, still nothing | "No matching jobs yet. 553 companies are being checked every 15 minutes. The last check was 4 min ago." |
| Filters hide everything | "No jobs match these filters. 7 jobs are hidden by them." with a "Reset filters" button. |
| The app stops answering | The list stays as it was, slightly dimmed, with a bar: "Can't reach the app. Showing what was loaded at 9:03 am." |
| A check is running | Only the status pill changes. The list is not disturbed. |
| AI is off (no key) | Nothing on the feed. It is a Health matter. |

### 6.6 Keyboard

| Key | Does |
|---|---|
| `/` | Jump to search |
| `j` / `k` or arrow keys | Move the highlight down / up a row |
| `Enter` | Open the highlighted job's posting |
| `d` | Open its detail page |
| `n` | Toggle "New only" |
| `Esc` | Clear search, or leave a field |

### 6.7 Narrower windows

- Under about 1,100 px wide, the four fact columns fold into a third line of the row as text separated by dots.
- Under about 860 px, the rail becomes a "Filters (2)" button that opens it as a panel.

---

## 7. Job detail

**Its job:** answer, in this order, *what is it*, *why am I seeing it*, *what does the posting say*.

```
+------------------------------------------------------------------------------------------------+
| (o) Jobs     Feed [3]   Settings   Health (.)          (*) Checked 4 min ago . next in 11 min  ◐ |
+------------------------------------------------------------------------------------------------+
|  <- Back to feed                                                   < Previous     Next >       |
|                                                                                                |
|  * PRODUCT MANAGER                                                                             |
|  Vice President - Core Experiences Product Manager                                             |
|  JPMorgan Chase  (Fortune 500)  .  New York, NY, United States                                 |
|  Posted 8 Dec, 7:18 am  .  caught 1 h 27 min later                                             |
|                                                                                                |
|  [ Open the posting  -> ]   [ Copy link ]                                                      |
|                                                                                                |
|  +------------------+ +------------------+ +------------------+ +---------------------------+  |
|  | ARRANGEMENT      | | JOB TYPE         | | EXPERIENCE       | | VISA                      |  |
|  | Not stated       | | Full-time        | | 7+ years         | | No sponsorship            |  |
|  |                  | | from job board   | | from rules       | | from rules                |  |
|  +------------------+ +------------------+ +------------------+ +---------------------------+  |
|                                                                                                |
|  WHY YOU ARE SEEING THIS                                                                       |
|   v  Title matches Product Manager          matched phrase: "product manager"                  |
|   v  Located in the United States           New York, NY                                       |
|   v  Posted after your install              or on/after your "show since" date                 |
|   v  No security clearance required                                                            |
|   v  Not limited to US citizens or US persons                                                  |
|   v  Experience rule                        states a minimum only (7+), which you chose to show|
|                                                                                                |
|  WHAT THE POSTING SAYS                                                                         |
|   Experience . 7+ years . Rules                                                                |
|   | "7+ years of product management experience developing and launching customer-facing        |
|   |  products at scale"                                                                        |
|                                                                                                |
|   Visa . No sponsorship . Rules                                                                |
|   | "We are not able to provide immigration sponsorship or take over sponsorship of an         |
|   |  employment visa at this time."                                                            |
|                                                                                                |
|  LOCATIONS (1)                                                                                 |
|   New York, NY, United States                                                                  |
|                                                                                                |
|  > Record   (source, dates, AI reading)                                                        |
+------------------------------------------------------------------------------------------------+
```

- **Top block.** Role in its colour as a small heading, then the title at 28 px, then company, groups and location. Under that, "Posted 8 Dec, 7:18 am · caught 1 h 27 min later". That second number is the app proving its worth on every job; both dates already exist.
- **Open the posting** is the one filled button on the page. "Copy link" copies the posting's address.
- **Four fact cards.** Each shows the value large and where it came from underneath: "from rules", "from AI (model name)" or "from job board". A value the rules were unsure about shows an "unsure" caution chip. While AI is still working, the card shows "AI checking".
- **Why you are seeing this.** A tick list that mirrors the filter order the app actually runs. Each line is a filter the job passed, with the specific reason. It includes any labels on the job, such as "Clearance preferred".
- **What the posting says.** Only facts that have a sentence behind them, shown as a quote with the fact, the value and the source above it. Facts with nothing behind them ("Citizen only: no") are folded into the tick list above instead of each taking a table row.
- **Locations.** The full list, US first. When the same job was posted separately per location, each line links to that location's own posting.
- **Record.** Closed by default. Source system and ID, department, posted, first seen, last seen, whether details were fetched, AI state. All in plain words.
- **Back to feed** returns you to the same scroll position with the same filters. Previous and Next step through the feed in the order you had it.

| State | What you see |
|---|---|
| Loading | Grey placeholders in the shape of the page |
| Job no longer in the feed | "This job is no longer open or no longer matches your filters." and a Back button |
| Details not fetched yet | The fact cards say "Not read yet" and the page says the description is fetched on the next check |
| US-persons-flagged job | A caution bar under the title: "Flagged: US persons only. Hidden from the feed unless you turn on 'Show US-persons jobs'." |

Keyboard: `Esc` or `Backspace` goes back, left and right arrows go to previous and next, `Enter` opens the posting.

---

## 8. Settings

**Its job:** let you tune what you see and be certain what a change will do.

```
+------------------------------------------------------------------------------------------------+
|  Settings                                                                                      |
|                                                                                                |
|  Roles          |  ROLES                                                                       |
|  Experience     |  A job matches a role when its title contains one of the "include" phrases   |
|  Job types      |  as whole words and none of the "exclude" phrases.                           |
|  Visibility     |                                                                              |
|  Files          |  * Product Manager                                           1 job in feed   |
|                 |    Include  (product manager x) (product management x) (product owner x)     |
|                 |             (product lead x) (group product manager x) [ add a phrase     ]  |
|                 |    Exclude  (project manager x) (program manager x) (product marketing x)    |
|                 |             (production manager x) [ add a phrase                         ]  |
|                 |  --------------------------------------------------------------------------  |
|                 |  * Business Analyst                                          0 jobs in feed  |
|                 |    ...                                                                       |
|                 |                                                                              |
|                 |  EXPERIENCE                                                                  |
|                 |  Show postings that ask for  [ 0 ]  to  [ 6 ]  years.                        |
|                 |                                                                              |
|                 |  When a posting gives only a minimum, like "5+ years":                       |
|                 |  (o) Show them all            2+ yrs shown . 7+ yrs shown . 10+ yrs shown    |
|                 |  ( ) Only 2+ through 6+       2+ yrs shown . 7+ yrs hidden . 1+ yrs hidden   |
|                 |  ( ) Only if minimum in range 2+ yrs hidden . 5+ yrs shown . 7+ yrs hidden   |
|                 |  Always: "3 to 5 years" shown . "8 to 10 years" hidden . no years: shown     |
|                 |                                                                              |
|                 |  JOB TYPES                                                                   |
|                 |  [Full-time v] [Part-time v] [Contract v] [Contract-to-hire v] [Internship ] |
|                 |  [Temporary v] [Other v]        Jobs that state no type are always shown.    |
|                 |                                                                              |
|                 |  VISIBILITY                                                                  |
|                 |  ( o) Hide jobs that say they will not sponsor visas                         |
|                 |  (o ) Show jobs flagged "US persons only"                                    |
|                 |  [lock] Always hidden: security clearance required . US citizens only        |
|                 |                                                                              |
|                 |  FILES                                                                       |
|                 |  Company list   C:\...\config\companies.csv                    [ Copy path ] |
|                 |                 553 of 3,408 companies enabled . 3 rows had problems         |
|                 |  AI models      C:\...\config\ai_chain.yaml                    [ Copy path ] |
|                 |  App config     C:\...\config\app.yaml                         [ Copy path ] |
+------------------------------------------------------------------------------------------------+
|  3 unsaved changes                                            [ Discard ]  [ Save changes ]    |
+------------------------------------------------------------------------------------------------+
```

- **Side index.** Five sections. The one on screen is highlighted. Clicking jumps to it.
- **Phrases as chips.** Each phrase is its own chip with a remove button. Type a phrase and press Enter to add it. Pasting several lines adds them all. This replaces the text boxes, where one stray blank line or typo was invisible.
- **Each role shows how many jobs in the feed it currently matches**, so you can see which roles are doing work.
- **The open-ended experience rule is shown by example.** Three choices, each with sample postings marked shown or hidden. The examples update when you change the range.
- **Job types** are on/off chips. **Visibility** uses switches, each with one line saying what it does.
- **The two rules you cannot switch off are shown, locked**, so the page is honest about everything that hides jobs.
- **Save bar.** It appears at the bottom of the window the moment anything differs from what is saved, with a count of changes. "Discard" puts everything back. After saving, a short message confirms it and says the feed was re-checked. Leaving the page with unsaved changes asks first.
- **Files.** Paths in the mono font with a copy button. Under the company list: how many are enabled and whether the last load had row problems (the app already records this).

| State | What you see |
|---|---|
| Loading | Placeholders |
| Save failed (for example, an empty include list) | The save bar turns red with the server's message, and the offending field is outlined |
| Saved | "Saved. Feed re-checked." for four seconds |

---

## 9. Health

**Its job:** answer "is everything fine?" in one second, then let you dig.

```
+------------------------------------------------------------------------------------------------+
|  Health                                                              [ Run a check now ]       |
|                                                                                                |
|  (v) Running normally                                                                          |
|      Last check finished 9:07 am and took 11.9 min. Next check at 9:10 am.                     |
|                                                                                                |
|  +----------------+ +------------------+ +----------------+ +--------------+ +---------------+ |
|  | COMPANIES      | | FIRST LOOK       | | LAST CHECK     | | IN YOUR FEED | | AI READING    | |
|  | 544 of 553     | | 428 of 553       | | 11.9 min       | | 7 jobs       | | 3 models ok   | |
|  | working        | | done             | | of 15          | |              | | 0 waiting     | |
|  | [=========== ] | | [========    ]   | | [=======|  ]   | | 3 new today  | |               | |
|  | 9 blocked      | | 125 to go        | | limit 13 min   | |              | |               | |
|  +----------------+ +------------------+ +----------------+ +--------------+ +---------------+ |
|                                                                                                |
|  CHECKS, LAST 24 HOURS                                                                         |
|   15m |              ..........................................  (13 min limit)               |
|       |  []  []                                                                                |
|       |  []  []  ()                                                                            |
|       +--8:26--8:43--8:55------------------------------------------------------  now           |
|   Started          Took      Requests   Companies   New   Matches   Errors   Notes             |
|   8 Dec, 8:55 am   running   -          -           -     -         -                          |
|   8 Dec, 8:43 am   11.9 min  3,815      397         3     0         0        Stopped by you    |
|   8 Dec, 8:26 am   13.8 min  4,063      407         0     0         3        Hit the time limit|
|   Show all 3                                                                                   |
|                                                                                                |
|  SOURCES                                                                                       |
|   Ashby            221  [==========================================]                           |
|   Greenhouse       131  [=========================]                                            |
|   Workday           49  [=========]                                                            |
|   Phenom            46  [=========]                                                            |
|   Eightfold         20  [==|##]                                 11 working . 9 blocked         |
|   ...                                                                                          |
|                                                                                                |
|  AI MODELS                                               0 jobs waiting                        |
|   groq / openai/gpt-oss-120b    (v) Healthy     0 calls . 0 tokens today          [ Retest ]   |
|   groq / openai/gpt-oss-20b     (v) Healthy     0 calls . 0 tokens today          [ Retest ]   |
|   groq / qwen/qwen3.8-27b       (v) Healthy     0 calls . 0 tokens today          [ Retest ]   |
|                                                                                                |
|  COMPANIES                                                                                     |
|   [ Problems 9 ] [ Working 544 ] [ Not set up 2,855 ] [ All 3,408 ]     [ Find a company    ]  |
|   Company          Status       Reason                  Source        Last ok   Jobs  Matches  |
|   Citigroup        (x) Blocked  Site asked for a ...    Eightfold     never     -     0        |
|   HP               (x) Blocked  ...                                                            |
|   Show 100 more                                                                                |
+------------------------------------------------------------------------------------------------+
```

### 9.1 The verdict

One sentence with an icon and colour, worked out from numbers the app already has.

| Verdict | When |
|---|---|
| Running normally (green) | A check finished within the last two intervals and nothing below applies |
| Needs attention (orange) | The last three checks all hit the time limit, or an AI model is unhealthy, or the company file failed to load, or a check had many errors. The sentence says which. |
| Not running (red) | No check has started for more than two intervals |
| First look in progress (blue) | Companies are still being looked at for the first time. Says how many are left. |

Blocked companies alone do not turn it orange. Some are expected, and the tile shows the count.

### 9.2 The tiles

| Tile | Shows | Bar |
|---|---|---|
| Companies | Working out of enabled | Split bar: working, blocked, needs review |
| First look | Companies that have finished their silent baseline | Progress bar. The tile disappears once all are done. |
| Last check | Duration | Bar out of 15 minutes with a tick at the 13-minute limit. Orange when the limit was hit. |
| In your feed | Open matches, and how many were first seen today | Links to the feed |
| AI reading | Models healthy, jobs waiting | If there is no key: "Off. No key set. Rules only." with one line on how to add one |

### 9.3 Checks, last 24 hours

- A strip of bars, one per check, height by duration, with a dotted line at the 13-minute limit. Green normally, orange if it hit the limit, red if it had errors, hollow while running. Hovering a bar shows that check's numbers.
- Under it the same table as today, three rows by default and a "Show all" link. Notes are in plain words: "Hit the time limit", "Stopped by you".

### 9.4 Sources

The ATS-family table becomes horizontal bars, largest first, with proper names (Ashby, Greenhouse, Workday). A source with blocked companies shows the blocked part of its bar in red and the two numbers at the end. Sources with no problems show just the total.

### 9.5 AI models

Same data as now. State is a chip: Healthy (green), Cooling down until 9:40 am (orange), Unhealthy with the reason (red). Retest stays.

### 9.6 Companies

- **Four tabs with counts**: Problems, Working, Not set up, All. It opens on **Problems**. If there are none it says "No problems" and opens on Working.
- **Not set up** is where the 2,855 disabled "ATS not detected yet" rows live. A note at the top explains what they are and how to enable one (fill in `website` or `careers_url` in the company file).
- A search box filters by name. Clicking a column heading sorts by it.
- 100 rows at a time with "Show 100 more", so the page never has to draw 3,408 rows at once.
- Status is a chip with an icon. Reasons are sentences. "Last ok" is relative time. Baselining companies show a small "first look" chip.

| State | What you see |
|---|---|
| Loading | Placeholder tiles and rows |
| After "Run a check now" | The button shows "Starting", then the verdict and pill switch to "Checking now". If one is already running the button says so and does nothing. |
| App unreachable | The verdict becomes "Can't reach the app" in red and the rest dims |

---

## 10. Checklist: everything you have now, and where it lives

| Existing function | Where in the new design |
|---|---|
| Filter by role, group, company | Rail: tick lists and company search |
| Filter by arrangement, job type | Rail: button groups |
| Experience from / to, include not stated | Rail: same controls |
| Hide no-sponsorship, show US-person-flagged | Rail: "Visa and flags" |
| Free-text search | Top of the rail, `/` shortcut |
| Reset | "Reset filters" at the foot of the rail |
| Filters remembered | Unchanged |
| NEW since last visit | Yellow edge, tint, NEW chip, divider |
| Mark all seen | On the divider |
| "Checking" badge while AI works | "AI checking" chip with pulsing dot |
| "Delayed source" note | Quiet chip on line 2 |
| One row for several locations, expandable | "+4" button, opens the list under the row |
| Labels (experience not stated, part-time, contract, clearance preferred, sponsorship) | Fact columns, the Visa chip and flag chips. "Not stated" becomes a dash with the words on hover. |
| First seen, relative | Time gutter |
| Auto-refresh every 20 s | Unchanged underneath. New arrivals never shift the list. |
| Status line | Header pill, now about the job check |
| Title opens the company's posting in a new tab | Unchanged |
| Link to detail | "Details" chevron on every row |
| Detail: facts, sentence, source, keyword, location, dates, locations | Fact cards, "Why you are seeing this", "What the posting says", Locations, Record |
| Settings: role include / exclude | Phrase chips per role |
| Settings: experience range and open-ended mode | Range boxes and three choices with examples |
| Settings: job types, two toggles | Chips and switches |
| Settings: file locations, companies loaded | Files section |
| Health: last run, next run, running now | Verdict and tiles |
| Health: cycles in the last day | Bar strip and table |
| Health: coverage by status and by ATS family | Companies tile and Sources bars |
| Health: per-company table, problems-only | Companies tabs, opening on Problems |
| Health: AI chain with Retest, queue length | AI models |
| Health: Run a check now | Top right of Health |

---

## 11. How it would be built, when you say go

Each step leaves the app fully working, and each has something you can check by eye.

| Step | What | Files | You check |
|---|---|---|---|
| 1 | Foundations: fonts, icons, colour and spacing tokens, light and dark themes, the shared header on all four pages including job detail, date and name formatting | `style.css`, new `fonts/`, `icons.svg`, `theme.js`, all four HTML files, helper functions in `app.js` | Every page has the new header and colours. Switching Windows to dark mode switches the app. Dates read "8 Dec". |
| 2 | Feed rows: two-line layout, time gutter, fact columns, chips, day headings, new divider, loading and empty states | `index.html`, `app.js` (the feed drawing functions) | Rows look like section 6. NEW rows are yellow-edged. |
| 3 | Feed filters: the rail, live counts, company search, keyboard keys, "new jobs" pill | `index.html`, `app.js` | Each filter gives the same results as the old dropdowns. |
| 4 | Job detail | `job.html`, `app.js` | Compare one job against your current screenshot: every fact is still there. |
| 5 | Settings | `settings.html`, `app.js` | Change a phrase, save, reload: it stuck. |
| 6 | Health | `health.html`, `app.js` | Numbers match the old page. Problems tab shows the 9 blocked. |
| 7 | Narrow-window behaviour and a keyboard-only pass | `style.css` | Shrink the window; Tab through every page. |

**Small things the server would need to add.** These are data it already has, just not sent to the page that needs it.

1. The time of the next check and when the last one finished, sent with the feed's 20-second poll. Needed for the header pill.
2. The count of companies still on their first look, sent to the feed when it is empty. Needed for the first-look panel.
3. How many jobs were re-checked and changed, returned when settings are saved. Needed for the confirmation message.

**Risks.**

- `app.js` is one 743-line file with no tests run against it. Steps 2 and 3 rewrite about a third of it. The filter logic itself is left alone; only how things are drawn changes.
- The security policy blocks inline styles. Bar widths and the duration strip are therefore drawn as small SVGs with width attributes, which the policy allows.
- The "visited" title colour depends on your browser history. Clearing history resets it.
- With several thousand rows the feed must stay instant. Rows are drawn 200 at a time and the browser is told to skip drawing rows that are off screen.

---

## 12. Not part of this plan

Ideas that came up and would be new features. None is built unless you ask.

1. A "try a title" box in Settings that tells you which role a title would match.
2. Sorting the feed by something other than newest.
3. Company logos (would need fetching from the internet, which the app does not do).
4. Editing the company list or the AI models in the browser.

**Bugs visible in your screenshots, separate from the redesign.**

1. The same Albertsons job ("Front End Entry Level") shows as two rows, one for Redmond and one for Medford +4. The grouping that should merge them is missing some cases.
2. The run you stopped with stop.bat is recorded with the note "cancelled" and counted like a normal check.
3. The page status counts down to its own refresh, not to the next job check. The redesign fixes this one.

---

## 13. Open questions

1. The six choices in section 2.
2. Do you want a name on it other than "Jobs"? It appears in the header and the browser tab.
3. Is anything in your daily use awkward that the screenshots do not show? The feed had only three jobs when you took them, so I have not seen it under load.
