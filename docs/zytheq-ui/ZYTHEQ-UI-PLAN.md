# Zytheq: make it look like the job portal, and fix how it works

For the Claude chat that builds Zytheq. Written on 2026-12-09 by the chat that builds the job portal, at the
owner's request. He carries this to you.

## 0. What this is, and what comes with it

The owner asked for two things. Zytheq should **look like the job portal** (he calls that look "ours"), and it
should be **easier to use**: in his words the way it works today is broken.

**What I saw.** Three screens as pictures: Settings, Applications and Profile. I have not seen your code, the
other five pages (Answer bank, Collected, Problems, Sites, Backup), the panel that opens on application pages,
or the popup. Where this plan guesses how something works it says "I assume". Correct the guess and keep the
intent.

**What comes with this file** (the folder `zytheq-ui`):

| File | What it is |
|---|---|
| `night-desk.css` | The portal's real stylesheet: colours, type, shapes and every shared part. Part 2 of the file adds the parts your screens need. This is the source of truth for the look. |
| `reference.html` | The redesigned screens, built only from that stylesheet. Open it in Chrome. It has no script; the rail switches screens. The people, companies and jobs in it are invented. |
| `fonts/` | The four font files the look needs, and their licence note. If they do not reach you: they are the latin subsets of Geist, Geist Mono and Instrument Serif from the Fontsource npm packages, under the SIL Open Font License. |
| `shots/` | Pictures of the reference screens, dark and light. |

**How to use them.** Take colours, sizes and parts from the stylesheet. Look at the reference to see how the
parts go together. Read this file for how things behave and why.

**Nothing of Zytheq was run.** I drew the reference page in Chromium to make the pictures; that is all. The
one-line descriptions of settings in the reference are my guesses at what each setting does. Rewrite them from
what the code does.

## 1. What is wrong today

These are the causes. Fixing them is the job; the new look alone would not.

**You cannot see what needs you.**

1. The job inbox, the reason the page exists, is a box about five rows tall in the middle of the Applications
   page. The rest of the queue is behind a scrollbar.
2. Titles are cut to about ten letters ("Network S…", "Senio …"). The company is not shown at all. The reason
   is cut too ("Screened out: Asks for …").
3. Nothing sums it up. No line anywhere says how many jobs need a person, how many are ready, how many went out.
4. The Applications table is wider than its box and the box cuts it off. Whatever is to the right of the Job
   column cannot be seen, and long lines end mid-word ("· $1").

**You cannot tell what a control does.**

5. "Resume" on a button means the document. Next to "Needs you: Stopped" it reads as "carry on". One word, two
   meanings, on the most important screen.
6. "Keep", "Put back", "Apply ready (5 of 5)", "Continue remaining (1)", "0 of 1 done (stopped)" do not say what
   happens when pressed or what the numbers count.
7. States repeat themselves or say nothing: "Applied: Applied", "Needs you: Stopped" (stopped why, where?).
8. On Settings, a switch looks the same on and off. Only a small knob is drawn, with no track.
9. No setting has a line saying what it does. "Speed mode", "Keep form snapshots" and "Overwrite existing values"
   are left to guesswork, and the ones that act without asking (submit, accept terms) look like the harmless ones.
10. On Profile, dropdowns are drawn like text boxes, with no arrow.
11. "Submit at the last step" is on Settings and again in the inbox. Nothing says whether they are one setting.

**You cannot trust it not to lose something.**

12. "Delete" sits beside "Duplicate" at the top of Profile. "Clear list" sits among the run controls.
13. Profile is about ten screens of fields with no map, no word on whether a change was saved, and no checking: a
    Citizenship field can hold "no" although the grey hint under it says it wants a country.
14. Private answers (gender, race, disability) and the job-site password look like any other field. Nothing says
    where they are kept or who sees them.
15. A resume can be added in two places (the top of Profile and under Documents), one of them the browser's
    bare "Choose Files" control.

**Smaller things.** A five-line paragraph explains the inbox instead of the screen explaining itself. Page
widths differ between screens. The build time sits beside the logo. Scraped text shows raw ("locationsCalifornia",
"100 Salesforce, Inc.", a page title where the job title should be).

## 2. The idea

**The screen you open is the queue.** Zytheq exists to get applications out for a few people. So the first
screen says, in one line, what is waiting for the owner, and every row offers the one thing to do next.

Three rules the whole redesign follows:

1. **The first screen answers "what needs me?"** Everything else is a click away, not in the way.
2. **One word, one meaning.** Each state has one name and one colour. Each button says what it does. Section 5
   is the full list.
3. **Nothing is cut off, nothing is silent, nothing is lost without a question.** Text wraps. Every action
   answers with a short message. Anything that cannot be undone asks first and says what will go.

## 3. The look: "night desk"

It is the portal's look. Dark by default, with a light theme and a follow-the-computer option.

**The ten rules.**

1. **Canvas.** Near-black page (`#08080A`) with a warm glow at the top and a faint dot grid that fades out.
   Never a flat white or flat grey page.
2. **Panels are glass or soft cards.** A card is a faint top-lit gradient with a hairline border and a deep,
   soft shadow. The rail, toasts and menus are blurred glass. No white cards with a grey 1px border.
3. **Three typefaces, each with a job.** Geist for the interface. Geist Mono for numbers, times, counts and
   the tiny upper-case labels. Instrument Serif italic for one phrase in the big line of a page, filled with
   the ember gradient. Never Inter or the system font.
4. **Big and tight, or tiny and wide.** Page titles are 44px with tight letter spacing. Small labels are
   10.5px mono, upper case, widely spaced. Body is 14px. Little in between.
5. **One accent: ember.** The gradient `#FFD9A0` to `#FF8F45` to `#FF5A6E`. It marks the one main button of a
   screen, what is selected, and "your move".
6. **Colour only with meaning.** Amber is "needs a person". Green is "done". Red is "broke". Violet is
   "working by itself". Grey is "waiting or left out". Nothing is coloured for decoration.
7. **Shapes.** Controls 10px corners, cards 18 to 22px, chips and filter pills fully round.
8. **Icons.** 16px, 1.5px stroke, round ends, one colour. No emoji, no filled icons.
9. **Motion.** 140ms for colour, 220ms for movement, on the curve `cubic-bezier(0.2, 0.7, 0.2, 1)`. Blocks rise
   in once when a page opens. Nothing bounces. All of it stops when the computer asks for reduced motion.
10. **Company and person tiles.** A coloured letter tile stands in for a logo or a photo. Nothing is fetched.

**The main values** (all of them are in `night-desk.css`):

| Token | Dark | Light | Used for |
|---|---|---|---|
| `--page` | `#08080A` | `#F3F3F5` | the page |
| `--surface` | `#101013` | `#FFFFFF` | solid panels |
| `--sunken` | white at 5% | black at 4.5% | fields, quiet chips, pressed things |
| `--line` / `--line-strong` | white at 7.5% / 15% | black at 8.5% / 18% | hairlines / control borders |
| `--ink`, `--ink-2`, `--ink-3`, `--ink-4` | `#F4F4F6` `#A9A9B4` `#80808C` `#5C5C66` | `#0B0B0E` `#4E4E59` `#6A6A76` `#9A9AA5` | text, from strongest to faintest |
| `--accent` | `#FF8F45` | `#C2410C` | ember |
| `--caution` | `#FFC857` | `#8F5200` | needs a person |
| `--good` | `#3DDC97` | `#0B7A4B` | done |
| `--problem` | `#FF7272` | `#C62F3B` | broke |
| `--ai` | `#B7A1FF` | `#6A47E0` | working by itself |

**If your screens are built with a component kit.** The pictures look like a stock kit with its default theme.
That default is exactly what the owner does not want. Do not stop at changing its colour variables: restyle
every primitive (button, field, dropdown, switch, tabs, card, dialog, toast) until it matches the stylesheet.
Rough mapping, if it helps: background is `--page`, card is `--surface`, input is `--sunken`, border is
`--line-strong`, the primary button is the gradient `--grad` with `--on-accent` text, the focus ring is
`--accent`, muted text is `--ink-3`, destructive is `--problem`.

## 4. The shell

**A rail on the left**, drawn as a floating glass panel 12px off the window edge (the same material as the
portal's top bar). Top to bottom:

- The mark and the name. No version and no build time here.
- Three groups with tiny upper-case labels: **Work**, **People**, **Setup**.
- At the bottom: one status pill for the applying ("Not running · 4 of 10", "Applying · 4 of 10", "Stopped: 1
  job needs you"), the account with its sync time (pressing the sync time syncs now) and sign out, the
  three-way theme switch, and the version in small faint mono. The build time moves to its tooltip.

**Names.** I suggest these; the owner decides.

| Today | After | Why |
|---|---|---|
| Applications (holds the inbox and the record) | **Inbox** and **History**, two pages | One is what is still to do, the other is what was done. Today they share a page and neither can breathe. |
| Profile | **Candidates** | There are several people. The page first lists them. |
| Collected | **Questions** | I assume it holds questions that forms asked and no saved answer matched. The name should say so. |
| Problems, Answer bank, Settings, Sites, Backup | unchanged | |

The rail shows counts: on Inbox, the number of jobs that need a person, in the ember badge. On the others a
quiet grey count where it helps. **Inbox is the page that opens first.**

**Every page has the same top:** a 44px title, one line under it that says what the page is for, and at most
one main button on the right. No paragraphs of instructions.

**Widths.** Lists use the whole width beside the rail, up to about 1340px. Forms use up to about 1180px: a
200px section index and the sections. The same on every page.

**Also.** Theme and row density (comfortable or compact) are remembered. The browser tab title carries the
count: "(3) Zytheq".

## 5. Words: states and buttons

**States.** Use these names and colours everywhere: rows, the side panel, History, the panel on pages. The
left column is your own `state` value from your reply to the portal.

| Your state | Shown as | Colour | Group in the Inbox |
|---|---|---|---|
| `needs` | Needs you | amber | Needs you |
| `unassigned` | No candidate | amber | Needs you |
| `failed` | Failed | red | Needs you |
| `ready` | Ready to submit | ember | Ready |
| `waiting`, resume written | Ready to apply | ember | Ready |
| `in_progress`, filling | Applying now | violet, pulsing dot | Working |
| resume being written | Writing the resume | violet, pulsing dot | Working |
| `waiting`, no resume yet | Waiting for a resume | grey | Waiting |
| `waiting`, just arrived | Being checked | grey | Waiting |
| `applied` | Applied | green | Applied (hidden until ticked) |
| `skipped` | Skipped, or Screened out | grey | Left out (hidden until ticked) |
| `closed` | Closed | grey | Left out |

The reason goes on its own line under the title, in full, as a sentence: "Stopped at step 3 of 4. Two required
questions have no saved answer." Never "Needs you: Stopped". Never the state name twice.

**Buttons.**

| Today | After | What it does |
|---|---|---|
| Resume | **View resume** | Opens the resume written for that job. The bare word "Resume" is never a button again. |
| (missing) | **Continue** | Carries on a stopped application in its tab. |
| (missing) | **Review and submit** | Opens a filled form at its last step. |
| Apply | **Apply** | Starts applying to this job now. |
| Keep | **Keep anyway** | Puts a screened-out job back in line. |
| Put back | **Put back in line** | Returns a job to waiting. On a job already applied to it reads **Apply again…** and asks first. |
| Apply ready (5 of 5) | **Apply to 5 ready** | Works through the ready jobs, oldest first. |
| Continue remaining (1) | **Carry on with 1 left** | Goes on with a run that stopped. |
| Clear list | **Remove finished jobs…** | Asks first. Says how many go and that History keeps them. |
| Webhook address | **Copy address**, under Settings, Connections | |
| Copy candidate link | **Copy share link** | With one line saying what the link shows and to whom. |
| Delete | **Delete candidate…** | In a menu, behind a question. |

A label that ends in "…" always opens a question first.

## 6. Inbox

See `shots/1-inbox.jpg` and `shots/2-one-job-open.jpg`.

### 6.1 Top to bottom

1. **The big line.** "3 jobs *need you*", with the last words in the serif italic. Under it one line of
   counts: ready for you, working, waiting, applied so far. When nothing needs him: "Nothing *needs you*".
   When the inbox is empty: "Nothing *yet*".
2. **The run card**, to the right of the big line. Section 6.3.
3. **The command bar:** search first (the `/` key jumps to it), then "10 of 144 jobs", the density switch, and
   a menu holding "Remove finished jobs…" and "How the inbox works".
4. **Filter pills.** One per group of states, each with its colour dot and count: Needs you, Ready, Working,
   Waiting, Applied, Left out. Tick any mix. Applied and Left out start unticked. Then one pill per person.
   Counts never jump when you tick the pill itself.
5. **The list**, grouped under small headings in the order the owner should act: Needs you, Ready, Working,
   Waiting. Inside a group, oldest first, because that is the order Zytheq works in. Each heading carries a
   short hint on the right ("your move", "nothing for you to do").

### 6.2 A row

Left to right: the company tile; the job; who it is for; the state; how long it has been in that state; the
buttons.

- **The job** is two or three lines. The title, in full, wrapping if it must. Then company, place, the
  hiring system as a quiet chip, and pay in mono. Then the reason, only when the state has one.
- **For jobs sent by the portal, show the portal's own fields.** They arrive clean: `primary.title`,
  `primary.company`, `more.location`, `more.source_system`, and `primary.salary` once the portal fills it.
  Today's inbox rows show none of the company, place or system.
- **One main button per row**, by state: Continue, Review and submit, Apply, Try again, Keep anyway. It uses
  the ember outline style when it is the owner's move, the plain style otherwise. "View resume" is a small
  icon button beside it where a resume exists. Everything else is in the row's "more" menu.
- Rows that need a person or are ready carry a thin coloured bar on their left edge.
- Pressing a row anywhere else opens the side panel (6.4).

### 6.3 The run card

It replaces the loose controls under today's list. It shows the state of the applying and holds the three
things that steer it.

- **A ring** showing today's count against the daily limit, the count in large mono ("4 of 10 today"), and one
  line saying what is happening.
- **Apply by itself**: a switch. This is today's "Apply to new jobs automatically".
- **A day, at most**: the number. This is today's "Max per day".
- **At the last step**: a two-way choice, "Stop for me" or "Submit". This is today's "Submit at the last
  step". It lives here; Settings shows the same switch and says so.
- **One main button** whose label follows the state:

| State | Small label | Line under the count | Main button |
|---|---|---|---|
| Nothing running, jobs ready | NOT RUNNING | "2 jobs are ready to apply" | Apply to 2 ready |
| Running | APPLYING NOW | the job's title and "step 2 of 4" | Pause |
| A job stopped the run | STOPPED | "<title> needs you" | Carry on with 2 left |
| Apply by itself is on, nothing ready | WATCHING | "Applies as jobs become ready" | none |
| Daily limit reached | DONE FOR TODAY | "Starts again tomorrow" | Raise today's limit |

When "At the last step" is on Submit, the card shows a small amber chip, "Submits without asking", so the mode
is visible at a glance.

### 6.4 The side panel for one job

A panel slides in from the right over the dimmed list. Esc or a click outside closes it. It holds what a row
has no room for:

1. Title, company, place, pay, the state chip, the system, who it is for.
2. **What it needs**, when the job needs a person. If you can list the required questions that had no answer,
   show them here as fields, with "Save and continue": the answers go to that person's saved answers and the
   application carries on. This turns the commonest stop into a ten-second fix without changing tabs. If you
   cannot list them, show the reason in full and "Open its tab".
3. **What happened**, as a short timeline with times: arrived, checked, resume written, started, stopped at
   step 3.
4. **The resume written for this job**: View, Write again.
5. **From the job portal**: experience asked, arrangement, visa sponsorship, posted date, the job code.
6. At the bottom: Open the posting, and Skip this job.

### 6.5 Where today's things went

| Today, on Applications | After |
|---|---|
| The paragraph that explains the inbox | Gone from the page. The empty inbox says it once (see `shots/7-parts.jpg`), and "How the inbox works" shows it on request. |
| "Webhook address" | Settings, Connections. The Inbox only shows that the portal is connected. |
| The small scrolling box of rows | The whole Inbox page. |
| "Apply ready", "Continue remaining", "Submit at the last step", "Apply to new jobs automatically", "Max per day", "0 today", "0 of 1 done (stopped)", the line naming the current job | The run card. |
| "Clear list" | "Remove finished jobs…" in the command bar's menu, behind a question. |
| The "Applications" table with its tabs and filters, "Copy candidate link", "Apply to these", "Export CSV" | The History page. |

### 6.6 When there is nothing, or something is wrong

- **Empty:** a centred panel with one sentence on what will appear here and one button, "Show the inbox
  address". This is the only place the old explanation paragraph survives.
- **Loading:** grey placeholder rows in the shape of real rows, not a spinner on a blank page.
- **Cannot reach the account or the AI:** an amber strip above the list saying what is not working and what
  happens meanwhile ("Jobs wait until it answers again"). The list stays visible.

## 7. History

See `shots/3-history.jpg`. This is today's "Applications" table with room to be read.

- The title, then the tabs Applied, Not applied, All, with counts.
- A command bar: search, then three dropdowns (person, result, time).
- The same row as the Inbox, under **day headings** (Today, Yesterday, 8 Dec). Columns: job, for, result,
  when, buttons. The full width is used and **nothing is clipped**: long titles wrap.
- The job code ("JD 13T8NI317Q") stays, small and faint at the end of the second line, because the owner
  searches by it. Clicking it copies it.
- Buttons per row: view the resume that was sent, open the posting, and a menu. A failed row offers Try again.
- Top right: Copy share link and Export CSV. "Apply to these" becomes "Apply to these 30" on the Not applied
  tab, and asks first above ten.
- **Clean what was scraped before showing it.** Strip a leading "locations", a leading counter ("100 "), and a
  page title used as a job title ("Explore Our Open Positions | Company"). Best done once, where the job is
  read from the page. If a title cannot be trusted, show the posting's web address instead of a wrong title.

## 8. Candidates

### 8.1 The list

See `shots/4-candidates.jpg`. One card per person: a large letter tile, the name, the default resume, three
counts (needs you, in line, applied), and one chip saying what is missing ("4 things forms often ask are
empty", "No job-site password saved") or "Nothing missing". The main button of the page is New candidate.
Clicking a card opens that person.

### 8.2 One candidate

See `shots/5-one-candidate.jpg`. Today's Profile page, with a map, proper controls and a visible save.

**Top.** A back link to the list, the tile, the name as the page title (a pencil renames the profile), and
when it was last saved. Duplicate is a quiet button. Delete is inside the menu, behind a question that names
what goes and what stays (see `shots/7-parts.jpg`).

**A section index on the left** that stays in view while the page scrolls. It marks the section on screen, and
shows a small amber count beside a section with something empty or wrong. Clicking jumps there.

**Sections,** in the order forms use them, with the private ones last:

| After | Holds today's |
|---|---|
| Resume and documents | "Resume" at the top, Documents (resumes, cover letter template), career notes |
| Identity and contact | General, Identity, Contact, Address, Links |
| Work authorization | Work authorization |
| Experience | Experience |
| Education | Education |
| Skills and languages | Skills, Languages, Certifications |
| Preferences | Preferences |
| Screening answers | "Other questions" and "Common screening questions", as one list |
| Self-identification | Self-identification, closed until asked for |
| Job sites and automation | Automatic resumes, Job-site login |

**Rules for fields.**

1. **A dropdown always shows its arrow.** If a field has a fixed set of answers it is a dropdown or a two-way
   choice, never a text box: phone type, employment type, remote preference, security clearance, pronouns, the
   self-identification answers, countries, months.
2. **Yes or no is a two-way choice**, not a dropdown and not a text box.
3. **Long questions go one per line**, the question on the left and the answer on the right. Today's
   three-column grid of long questions leaves the answers at ragged heights. For the screening answers, mark
   the ones changed from the usual answer and offer "Changed from usual" as a filter.
4. **Skills are chips** with a box to add one, not a single line that runs off the edge.
5. **Dates.** Month and year as two dropdowns. A full date shown as "7 Dec 2026", never "07-12-2026", which
   reads two ways.
6. **Experience and education entries are cards** that show one summary line until opened ("Senior Software
   Engineer · Harbor Pay · Jul 2019 to now"). Move up, move down and remove sit on the card's top line, remove
   inside its menu. This alone removes most of the scrolling.
7. **Check what is typed.** A wrong value turns the field red with a sentence under it that says what is
   wrong and what to type: "This should be a country, for example Mexico." A hint that the field ignores is
   not enough.
8. **Mark what forms often ask.** An empty street address or LinkedIn gets a small "Often asked" tag and the
   section's count goes up, so gaps are found before a form stops on them.

**Saving.** Use the portal's save bar: the moment something changes, a bar appears at the bottom of the window
with "2 unsaved changes", Discard and Save changes. After saving it says so, then goes. These values go out on
real applications, so a change should be a decision, and a slip should be easy to take back. Leaving the page
with unsaved changes asks first. If you would rather keep saving on every change, then show "Saved 10:42"
beside the name at all times and offer Undo after each change.

**One place for resumes.** A list of files with the default marked, a drop area to add one, and a separate,
explicit action: "Fill this profile from a resume…". It shows what would change before replacing anything.
Today a drop at the top of the page and "Choose Files" further down do related things with no word on the
difference.

**Private things say so.** Self-identification is closed until "Show" is pressed. Beside the lock it says, in
one sentence, where the answers are kept, what they are used for, and that the AI does not see them unless a
setting allows it. The job-site password has a show button and the same kind of sentence. I wrote "kept in
this browser only" in the reference as a placeholder: write what is true.

## 9. Settings

See `shots/6-settings.jpg`.

- The same form layout: a short index on the left, sections on the right.
- **Every setting is one row:** a name, one sentence saying what it does and what "off" means, and a switch
  that plainly shows on (ember, knob right) or off (grey, knob left).
- **Settings that act without asking carry an amber chip** saying so: submitting, ticking privacy and terms
  boxes. Settings that send private data carry one too.
- **Changes apply at once** and a short message confirms it. No save bar here.
- **The AI section** shows whether the key works ("Key works · checked 2 min ago", or red "The key was
  refused"), with a Test button. The key is shown masked with "Change"; it is never displayed again in full.
- **A Connections section** holds the inbox address (masked, with Copy and "last job 12 min ago") and the
  account sync.

| After | Holds today's |
|---|---|
| Applying | Speed mode, Submit at the last step, Fill new steps automatically, Overwrite existing values, Accept privacy and terms checkboxes, Open panel on application pages |
| AI | Enabled, Tailor resume to each job, Confirm before each request, Allow self-identification and date of birth, Provider, API key |
| Memory and data | Remember answers, Collect unmatched questions, Keep form snapshots, Sync new fields and answers to account |
| Connections | the webhook address, account sync |
| Advanced | Advanced |

## 10. The pages and the panel I have not seen

I cannot plan these in detail. Apply the same parts and rules:

- **A page that lists things** (Answer bank, Questions, Problems, Sites) uses the Inbox pattern: title and one
  line, a command bar with search, filter pills with counts, rows that wrap, one main button per row, a side
  panel for detail, a real empty state.
- **A page that edits things** (Backup, parts of Sites) uses the form pattern: sections as cards, one decision
  per row, a question before anything is overwritten or deleted.
- **Problems.** I assume it lists stops and errors from runs. If so, those are the same events as "Needs you"
  and "Failed" in the Inbox: show them there, and keep Problems as the full log.
- **The panel on application pages** is where "needs you" actually gets fixed, so it matters most after the
  Inbox. Give it the same look in a narrow form: who and which job at the top, "step 3 of 5", the state chip,
  **one** main button for the moment (Fill this step, Continue, Submit), and the unanswered questions as
  fields. Put it in a shadow root so the page's styles and yours cannot touch each other.

If the owner wants these planned properly, he can send me pictures of them the same way.

## 11. Details that make it feel finished

- **Messages.** Every action answers within a moment, in a small glass message at the bottom: "Saved.",
  "Removed from the inbox. Undo". Use Undo for small things and a question only for what cannot be taken back.
- **Live.** A row changes state in place, with a brief highlight. Nobody should have to reload to see that a
  job went out. The rail's count and the tab title follow.
- **Counts agree.** The big line, the pills, the group headings and the rail all count the same rows.
- **Times** are the owner's local time. Rows show how long ago ("18m"); hovering shows the clock time.
- **Keyboard.** `/` search, `j` and `k` move between rows, Enter opens the side panel, Esc closes it. Every
  control can be reached with Tab and shows a clear ember focus ring.
- **Place is kept.** Opening and closing the side panel does not move the list. Coming back from a candidate
  returns to the same spot.
- **Icon-only buttons** have a tooltip and a label for screen readers.

## 12. In the extension

- **Fonts are files in the extension**, never loaded from the internet. On extension pages point `@font-face`
  at them with a relative path. For anything drawn inside a web page (the panel), list the font files under
  `web_accessible_resources` and build their address with `chrome.runtime.getURL`.
- **Theme before first paint.** Put `data-theme` on `<html>` from a tiny script file in the head (extension
  pages do not allow inline scripts). Keep the choice in `chrome.storage.local` and mirror it to
  `localStorage` so the first paint does not flash.
- **The stylesheet uses** `color-mix()`, `:has()` and `backdrop-filter`. Current Chrome has all three.
- **The reference page's small style block** only switches screens for the demo. Do not copy it.
- **No real person's details** in test data, pictures or commits. The reference uses invented people.

## 13. Order of work

Each step leaves the product usable.

| Step | What | Done when |
|---|---|---|
| 1. Foundation | Fonts, tokens, theme switch, the rail, the page top. Restyle every primitive. | Every page sits in the new shell. No control looks like the old kit. A switch's on and off are obvious. A dropdown shows its arrow. Nothing is clipped in a 1280px window. |
| 2. Inbox | The page, the states and words of section 5, the run card, the side panel, empty and loading states. | The owner opens Zytheq and reads how many jobs need him. Every row shows a full title, company and reason. No button reads "Resume". "Clear list" asks first. |
| 3. History | The record as a full-width list with day headings. | No column is cut off. Titles and places are clean. |
| 4. Candidates | The list, then one candidate: index, sections, proper controls, checking, the save bar, closed private sections, one resume place. | A wrong value is flagged where it is typed. He always knows whether changes are saved. Delete asks first. |
| 5. Settings | Sections, one sentence per setting, the amber chips, the key test, Connections. | He can say what every switch does without asking. |
| 6. The rest | Answer bank, Questions, Problems, Sites, Backup, and the panel on pages, by section 10. | They look and behave like the first five. |

## 14. To confirm

**With the owner:**

1. The new page names (Inbox, History, Candidates, Questions).
2. The save bar on a candidate's page, in place of saving on every change.

**With you, because I could not see them:**

1. Is "Submit at the last step" one setting or two (one for the inbox, one for speed mode and link lists)? If
   two, either make them one or name the scope in each label.
2. Can a stopped job list the questions that had no answer? Section 6.4 depends on it.
3. What exactly do Problems, Collected, Speed mode, Keep form snapshots and Copy candidate link do? I guessed
   from their names.
4. Where the job-site password and the self-identification answers are stored and whether they sync, so the
   sentence beside them is true.
