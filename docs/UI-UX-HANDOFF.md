# Job portal: UI, UX and motion redesign. Implementation hand-off

Written 2026-12-13 against branch `claude/happy-euler-isokb8` at commit `66d4883`.
Scope: the four pages that exist today (Feed, Job, Settings, Health) and their three windows (Export, Send to
Zytheq, Outbox). No login, no new pages, no new server routes, no new data. This is a plan. Nothing in the
repository was changed and nothing was run.

Audience: the developer or coding agent who will build it. Every decision is made here. Where a value is given
(a pixel, a colour, a duration) use that value.

---

## 0. How to read this

| Part | What it gives you |
|---|---|
| 1 | The goal, the user, and the ten decisions that shape everything |
| 2 | Audit: what is wrong today, page by page |
| 3 | Rules of the codebase the redesign must keep |
| 4 | Design system: tokens (colour, type, space, shape, depth) |
| 5 | Components, each with sizes and states |
| 6 | Motion system: tokens, principles, and the full catalogue with exact values |
| 7 | App shell (header, status, theme) |
| 8 | Feed |
| 9 | Job page |
| 10 | Settings |
| 11 | Health |
| 12 | Windows: Export, Send, Outbox; toasts |
| 13 | Responsive behaviour |
| 14 | Accessibility |
| 15 | Wording changes |
| 16 | Inventory: every control that exists today and where it lives afterwards |
| 17 | Build order, file by file, and the screenshots to hand over after each phase |
| 18 | Decisions the owner may want to overrule |

---

## 1. Goal, user, and the ten decisions

### 1.1 Who this is for now

The app was built as one person's desk tool. It is now going to be sold to companies that apply to jobs on behalf
of candidates. The person in front of the screen is an operator at such a company. Their loop, many times a day:

1. See what is new since they last looked.
2. Narrow it down (role, place, eligibility, level).
3. Judge each job in a few seconds.
4. Pick the good ones and send them to the right candidate (Zytheq), or export them.
5. Occasionally: tune the rules (Settings), check the machine is healthy (Health).

A buyer judging the product sees the Feed first and for longest. The Feed must read as a calm, dense, trustworthy
work surface, closer to Linear, Attio or Stripe's dashboard than to a landing page.

### 1.2 The ten decisions

1. **Retire the "night desk" decoration.** Remove the ember glow, the dot grid, glass panels, gradient buttons,
   the serif italic headline, the cursor spotlight and the breathing icons. They read as a personal or consumer
   product and compete with the data. Keep what was good in it: Geist, Geist Mono, one ember accent with a
   strict meaning, complete light and dark themes, the careful wording.
2. **Ember means "new or live" and nothing else.** Primary buttons become ink (near-black on light, near-white
   on dark). Checked controls are ink. Green, amber and red only mean good, caution, problem. Violet only marks
   AI. Role colours shrink to a 6 px dot.
3. **Data first.** The Feed hero (about 260 px tall) is removed. Its headline becomes one line of text in the
   page header; its countdown already exists in the header status pill.
4. **Filters are organised by question, not by the order they were built.** Thirteen sections become four named
   groups with collapsible sections, a visible "what is on" chip row above the list, and one "Clear all".
5. **One idiom per kind of choice.** Many-of-many is a checkbox list with counts. One-of-few (four or fewer) is
   a segmented control. One-of-many is a radio list. Nothing else.
6. **Selection is always available.** The "Select" mode goes away. Every row has a checkbox column; the bulk bar
   appears as soon as one row is ticked.
7. **A row answers three questions in order:** what is it (title, company, place), can my candidate take it
   (eligibility, experience, workplace), has it been handled (sent, seen). Decorative chips leave the row.
8. **Clicking a job stays in the app.** The title opens the job's detail. The external posting has its own
   clearly marked button. Keyboard shortcuts keep their current meaning.
9. **Motion explains change and is otherwise absent.** Nothing loops except a live indicator. Every UI
   transition is 320 ms or shorter. Exact values are in Part 6.
10. **No new dependencies.** Still plain HTML, CSS and JavaScript, no build step, the same strict
    Content-Security-Policy, bundled fonts only.

---

## 2. Audit of what exists

Severity: **A** blocks a professional impression or slows the core loop, **B** adds friction, **C** polish.

### 2.1 Across all pages

| # | Sev | Finding | Fix |
|---|---|---|---|
| G1 | A | Decoration competes with data: glow behind every page, dot grid, glass cards, gradient primary buttons, serif italics, hover spotlight (`.spot`). | Remove. Flat surfaces, hairline borders, one shadow scale (4.5). |
| G2 | A | Too many simultaneous hues in one viewport: five role colours, ember, green, red, amber, violet, plus per-company monogram colours. Nothing stands out because everything does. | Colour budget (4.2): neutral by default; hue only for state. |
| G3 | B | Uppercase mono "eyebrow" labels are used for almost every heading and column. It flattens hierarchy and looks templated. | Sentence-case sans for headings; mono only for numbers and timestamps. |
| G4 | B | The time of the last and next check is shown three times on the Feed (header pill, hero ring, hero subline). | One place: the header status pill, with details in its popover. |
| G5 | B | Card radius 18 px and control radius 10 px read soft and consumer. | 10 px cards, 8 px controls, 6 px chips. |
| G6 | B | The floating pill-shaped header wastes 78 px and detaches navigation from the page. | Full-width 52 px app bar with a bottom hairline. |
| G7 | C | Theme switch takes three icon buttons in the header on every page. | One icon button that opens a three-item menu. |
| G8 | C | Dark is the only default. Buyers often evaluate in a bright office on a projector. | Default follows the operating system; both themes equally finished. |

### 2.2 Feed

| # | Sev | Finding | Fix |
|---|---|---|---|
| F1 | A | Thirteen filter sections in a 236 px rail whose scrollbar is hidden. Order follows build history: Location, Arrangement, Posted within, Level, Experience, Group, Company, Job type, Source system, Zytheq, Visa and flags. Role lives outside the rail, search in the toolbar. | Four groups, collapsible sections, visible thin scrollbar (8.4). |
| F2 | A | No summary of active filters. The only sign is a 6 px dot on a section title that may be scrolled out of view. Reset is the last thing in the rail. | Active-filter chip row above the list; "Clear all" in the rail header and in the chip row (8.5). |
| F3 | A | Three idioms for the same job: checkbox lists (Role, Level, Group, Source), wrapped pill groups that are really radio buttons (Arrangement, Job type, Posted, Zytheq), toggle rows (Company, Location). | Decision 5. |
| F4 | A | The toolbar holds seven controls of four kinds with no grouping: count, All/New, Mark all seen, Select, Export, Zytheq, density. | Three zones: find, view, act (8.3). |
| F5 | A | A row carries up to eleven chips or marks on two lines: NEW, AI reading, role tag, up to four group chips, up to five flag chips, the Zytheq chip, then four fact columns and a coloured visa chip. | Row anatomy in 8.6: decorative chips removed, eligibility gathered in one column. |
| F6 | A | "No sponsorship" is a filled red chip on a large share of rows. Red everywhere stops meaning anything. | Neutral text with a small red dot. Green dot for "Sponsors visas". |
| F7 | B | Clicking the title leaves the app (opens the posting); the detail page hides behind a small chevron at the far right. | Decision 8. |
| F8 | B | Selecting is a mode behind a "Select" button; the checkbox replaces the company tile. | Decision 6. |
| F9 | B | "Mark all seen" appears twice (toolbar and the "new above" rule). | Once, in the toolbar next to the New view. |
| F10 | B | Unknown facts are shown as a dash in four columns; a row with three dashes looks broken. | Empty cell with a faint centred dot; column stays aligned; screen-reader text unchanged. |
| F11 | B | Monogram tiles add a random hue per company and 44 px of width, and carry no information the company name does not. | Removed from the list. A neutral monogram stays on the Job page header. |
| F12 | C | The first-seen time sits in a left gutter in three colours (hot, warm, normal). | A right-aligned "Seen" column; accent only under 60 minutes. |
| F13 | C | Keyboard hints live at the bottom of the filter rail. | A quiet line under the list. |

### 2.3 Job

| # | Sev | Finding | Fix |
|---|---|---|---|
| J1 | A | The title is a 64 px serif that takes a third of the first screen; the facts start below the fold on a laptop. | 24 px sans title in a compact header that sticks on scroll. |
| J2 | A | "Why you are seeing this" lists eight checks, usually seven green ones in a row. The one that matters (the warning) is last. | Exceptions first; passed checks collapse into "7 checks passed". |
| J3 | B | Four separate fact cards with 24 px values, then the same facts again as evidence cards. | One summary strip; evidence below, tied to it. |
| J4 | B | Evidence quotes are 21 px serif italic with a gradient bar. Loud for supporting text. | 14 px sans in a quiet quote block. |
| J5 | B | One 960 px column; record and locations sit far below. Actions scroll away. | Two columns: content left, actions and record right (sticky). |
| J6 | C | Previous / Next give no sense of position. | "4 of 23" between the arrows. |

### 2.4 Settings

| # | Sev | Finding | Fix |
|---|---|---|---|
| S1 | A | Five roles are stacked, each with an include and an exclude field. The helper text "A title needs one of these" and "A title must have none of these" repeats ten times. The page is about 3,500 px tall. | Role tabs: one role visible at a time, include and exclude side by side, helper text once. |
| S2 | B | Each of the three experience modes carries its own row of five example chips: fifteen chips to compare by eye. | One shared preview row that updates for the selected mode. |
| S3 | B | Job types look like the filter chips on the Feed but are settings. | Checkbox tiles. |
| S4 | C | The section list on the left does not show where unsaved changes are. | A dot next to a section with unsaved changes. |

### 2.5 Health

| # | Sev | Finding | Fix |
|---|---|---|---|
| H1 | B | The verdict is a 48 px headline with a breathing glow icon; "Run a check now" is a gradient primary button floating top right. | A status row: badge, 20 px headline, sentence, secondary button. |
| H2 | B | Five tall tiles of different content heights. | One KPI strip with dividers and equal structure. |
| H3 | B | Chart bars glow; three colours plus grey; the legend is below. | Flat bars, legend in the section header, limit line labelled once. |
| H4 | C | Sources and AI models each take a full-width card with a lot of air. | Side by side on wide windows. |

---

## 3. Rules of the codebase the redesign keeps

These come from the code and from the project's own handover. Breaking one breaks the app.

1. **No build step.** A file saved is a file served. No framework, no bundler, no npm.
2. **Content-Security-Policy:** `default-src 'self'; img-src 'self' data:`. No inline `<script>`, no `style="…"`
   attributes, no `onclick="…"`. Setting `element.style.x` from a script file is allowed. `element.animate()` is
   allowed. Nothing may be loaded from another host (no web fonts, no CDN).
3. **No HTML from data.** Build nodes with `el()` and `textContent`. Never `innerHTML`. `el()` ignores `style`.
4. **Links** go through `safeUrl` / `extLink`.
5. **Scripts are IIFEs** that talk through `JobsApp`, `JobsTheme`, `JobsPlaces`, `JobsExport`, `JobsZytheq`.
6. **The API does not change.** Every filter, count and sort is computed in the browser as today. Stored filter
   keys in `/api/ui-state` keep their names and shapes.
7. **Fonts are bundled** in `static/fonts/`: Geist (variable), Geist Mono (variable), Instrument Serif. The
   serif files stay on disk but are no longer referenced.
8. **Display names** live in `Fmt` in `common.js`. Renames in Part 15 are made there.
9. **The builder does no testing.** The owner tests it himself. No test runs, no test plan, no test files.
   What the builder hands over instead is screenshots of each finished phase (17.1). So: small steps, one page
   per commit, read each code path you touch end to end.
10. **Old token names stay as aliases** (4.7) so that a page not yet rebuilt still renders during the rollout.

---

## 4. Design system: tokens

All tokens go in the `:root` blocks at the top of `style.css`, replacing the current ones. Three blocks as today:
dark, `[data-theme="light"]`, and the `prefers-color-scheme` copy for `[data-theme="system"]`.

### 4.1 Colour: neutrals

| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | `#F7F7F8` | `#0C0C0E` | page background |
| `--surface` | `#FFFFFF` | `#131316` | cards, table, app bar, dialogs |
| `--surface-2` | `#FAFAFB` | `#18181C` | table header, group header, sunken areas |
| `--surface-3` | `#F1F1F3` | `#1F1F24` | hover fill, pressed, selected row, chip fill |
| `--border` | `#E6E6EA` | `#26262C` | hairlines, card borders, row dividers |
| `--border-strong` | `#D3D3DA` | `#34343C` | input borders, dividers that must read |
| `--text` | `#16161A` | `#EDEDF0` | primary text, primary button fill |
| `--text-2` | `#4A4A55` | `#A8A8B3` | secondary text |
| `--text-3` | `#6F6F7B` | `#7E7E8A` | tertiary text, labels, column heads (passes 4.5:1 on surface) |
| `--text-4` | `#9C9CA8` | `#5A5A64` | placeholders, disabled, decorative only |
| `--on-ink` | `#FFFFFF` | `#0C0C0E` | text on a `--text` fill (primary button, checked box) |
| `--overlay` | `rgba(16,16,20,0.36)` | `rgba(0,0,0,0.56)` | dialog and drawer scrim |

### 4.2 Colour: meaning

| Token | Light | Dark | Means |
|---|---|---|---|
| `--accent` | `#C2410C` | `#FF8F45` | new, live, focus ring |
| `--accent-soft` | `rgba(194,65,12,0.08)` | `rgba(255,143,69,0.12)` | new-row tint, live badge fill |
| `--accent-line` | `rgba(194,65,12,0.40)` | `rgba(255,143,69,0.40)` | new-row edge, focus halo |
| `--good` / `--good-soft` | `#0B7A4B` / `rgba(11,122,75,0.10)` | `#3DDC97` / `rgba(61,220,151,0.12)` | working, sent, sponsors visas, passed |
| `--caution` / `--caution-soft` | `#8F5200` / `rgba(200,120,0,0.12)` | `#FFC857` / `rgba(255,200,87,0.12)` | flags, time limit hit, cooling down |
| `--problem` / `--problem-soft` | `#C62F3B` / `rgba(198,47,59,0.09)` | `#FF7272` / `rgba(255,114,114,0.13)` | failed, blocked, no sponsorship dot |
| `--ai` / `--ai-soft` | `#6A47E0` / `rgba(106,71,224,0.10)` | `#B7A1FF` / `rgba(183,161,255,0.14)` | read or sorted by AI |
| `--role-*` (five) | keep current light values | keep current dark values | a 6 px dot only |

**Colour budget.** In any one viewport, a hue may appear only where a state is true. Text is never coloured
except: accent on the NEW count and a seen-time under 60 minutes; good, caution and problem on a status word of
their own. Fills use the `-soft` variants only. No gradients anywhere.

Delete: `--grad`, `--accent-2`, `--accent-3`, `--accent-glow`, `--glow-a/b/c`, `--dots`, `--glass`, `--card`
(gradient), `--tile-*`, and the `body::before` / `body::after` layers.

### 4.3 Type

Family: `--font-sans` Geist (unchanged), `--font-mono` Geist Mono (unchanged). `--font-serif` is deleted.
Body letter-spacing `-0.006em`. Numbers in tables and counters use `font-variant-numeric: tabular-nums`.

| Token | Size / line | Weight | Tracking | Use |
|---|---|---|---|---|
| `--t-page` | 20 / 28 | 600 | -0.015em | page title (one per page) |
| `--t-section` | 15 / 22 | 600 | -0.01em | section and card titles |
| `--t-body` | 14 / 20 | 400 | -0.006em | default |
| `--t-body-strong` | 14 / 20 | 500 | -0.006em | job title in a row, labels that lead |
| `--t-small` | 13 / 18 | 400 | 0 | secondary line, helper text, table cells |
| `--t-caption` | 12 / 16 | 500 | 0 | chips, badges, column heads, counts |
| `--t-overline` | 11 / 16 | 500 | 0.04em, uppercase | filter group names only (four places) |
| `--t-kpi` | 24 / 28 | 600 | -0.02em | KPI numbers on Health |
| `--t-mono` | 12 / 16 | 450 | -0.01em | timestamps, counters, ids, paths |

Column heads are sentence case, `--t-caption`, `--text-3`. No other uppercase.

### 4.4 Space and shape

Spacing scale (4 px base): `--sp-0-5: 2px; --sp-1: 4px; --sp-2: 8px; --sp-3: 12px; --sp-4: 16px; --sp-5: 20px;
--sp-6: 24px; --sp-8: 32px; --sp-10: 40px; --sp-12: 48px; --sp-16: 64px`.

Radius: `--r-xs: 4px` (checkbox, kbd), `--r-sm: 6px` (chips, badges, small buttons), `--r-md: 8px` (buttons,
inputs, menu items), `--r-lg: 10px` (cards, popovers, toasts), `--r-xl: 12px` (dialogs), `--r-full: 999px`
(dots, counters, the status pill).

Sizes: `--appbar-h: 52px; --toolbar-h: 48px; --ctl-h: 32px; --ctl-h-sm: 28px; --ctl-h-lg: 36px;
--rail-w: 264px; --page-max: 1600px; --page-pad: 24px; --content-max: 1120px` (Job, Settings, Health).

Density (`<html data-density="compact">`, as today):

| | Comfortable | Compact |
|---|---|---|
| Feed row | two lines, 56 px | one line, 36 px |
| Table row (Health, AI titles) | 40 px | 32 px |
| Card padding | 20 px | 16 px |

### 4.5 Depth

| Token | Light | Dark | Use |
|---|---|---|---|
| `--e0` | none; 1 px `--border` | same | cards, tables |
| `--e1` | `0 1px 2px rgba(16,16,20,0.06)` | `0 1px 2px rgba(0,0,0,0.5)` | sticky bars once stuck |
| `--e2` | `0 8px 24px -6px rgba(16,16,20,0.16), 0 0 0 1px var(--border)` | `0 8px 24px -6px rgba(0,0,0,0.7), 0 0 0 1px var(--border-strong)` | menus, popovers, toasts, bulk bar |
| `--e3` | `0 24px 64px -16px rgba(16,16,20,0.28), 0 0 0 1px var(--border)` | `0 24px 64px -16px rgba(0,0,0,0.8), 0 0 0 1px var(--border-strong)` | dialogs, drawer |

No `backdrop-filter`. No inset highlights.

### 4.6 Focus

`:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }` everywhere. Inputs add
`box-shadow: 0 0 0 3px var(--accent-soft)` and `border-color: var(--accent-line)`.

### 4.7 Aliases for the rollout

Add this block after the new tokens and delete it in the last phase:

```css
:root {
  --page: var(--bg); --raised: var(--surface); --card: var(--surface); --card-shadow: none;
  --sunken: var(--surface-3); --hover: var(--surface-3); --line: var(--border); --line-strong: var(--border-strong);
  --ink: var(--text); --ink-2: var(--text-2); --ink-3: var(--text-3); --ink-4: var(--text-4);
  --on-accent: var(--on-ink); --grad: var(--text);
  --r-ctl: var(--r-md); --r-card: var(--r-lg); --r-pill: var(--r-full);
  --s-1: 4px; --s-2: 8px; --s-3: 12px; --s-4: 16px; --s-5: 24px; --s-6: 32px; --s-7: 48px;
  --t-fast: var(--dur-2); --t-med: var(--dur-3); --ease: var(--ease-out);
  --header-h: var(--appbar-h);
}
```

---

## 5. Components

Each lives in `style.css` under its existing section unless noted. Class names are kept where a component
exists so page scripts keep working; new ones are marked **new**.

### 5.1 Button (`.btn`)

| Variant | Rest | Hover | Active | Disabled |
|---|---|---|---|---|
| Primary `.btn--primary` | fill `--text`, text `--on-ink` | fill mixes 88% `--text` with `--surface` | `scale(0.98)` | opacity 0.4 |
| Secondary (default `.btn`) | `--surface`, 1 px `--border-strong`, text `--text` | fill `--surface-3` | `scale(0.98)` | opacity 0.4 |
| Quiet `.btn--quiet` | transparent, text `--text-2` | fill `--surface-3`, text `--text` | `scale(0.98)` | opacity 0.4 |
| Danger `.btn--danger` **new** | text `--problem`, 1 px `--border-strong` | fill `--problem-soft` | `scale(0.98)` | opacity 0.4 |

Height 32 (`--sm` 28, `--lg` 36). Padding 0 12 (`--sm` 0 10). Radius `--r-md`. Font 13 / 500. Icon 16 px, gap
6 px. `.btn--icon` is square. One primary button per view at most: Feed bulk bar "Send to Zytheq", dialogs'
confirm, Settings "Save changes". Everything else is secondary or quiet. "Open posting" on the Job page is
primary there.

A busy button keeps its width, swaps its icon for a 14 px spinner (5.12) and sets `aria-busy="true"`.

### 5.2 Inputs

Text, search, number: height 32, radius `--r-md`, 1 px `--border-strong`, fill `--surface`, padding 0 10, font
`--t-small` at 14 px for text inputs. Placeholder `--text-4`. Search has a 16 px leading icon at 10 px and a
clear button (`×`, 20 px hit area) that appears when it has text. Error state: border `--problem`, message below
in `--t-small` `--problem` with a 14 px alert icon.

### 5.3 Checkbox, radio, switch

- **Checkbox** 16 px, radius `--r-xs`, 1.5 px `--border-strong`. Checked: fill `--text`, tick `--on-ink`
  (2 px stroke). Indeterminate: a 8×2 bar. Hit area 28 px.
- **Radio** 16 px circle, 1.5 px `--border-strong` ring. Checked: ring `--text` with a 6 px `--text` dot.
- **Switch** 28×16 track, 12 px thumb. Off: track `--border-strong`. On: track `--text`, thumb `--on-ink`.

### 5.4 Segmented control (`.seg`)

Container: fill `--surface-3`, radius `--r-md`, padding 2. Buttons: height 28, padding 0 10, `--t-small` 500,
text `--text-2`. Selected: fill `--surface`, text `--text`, `--e1`. A **sliding thumb** (one absolutely
positioned element) moves between options (6.4 M7). Used for: All / New, Posted within, density, theme menu is
not a seg.

### 5.5 Chip and badge

- **Chip** (`.chip`): height 22, padding 0 8, radius `--r-sm`, `--t-caption`. Quiet: fill `--surface-3`, text
  `--text-2`. No border.
- **Status text** **new** (`.status`): a 6 px dot + text in `--text-2`, no fill. Dot colours: good, caution,
  problem, ai, accent, or `--text-4` for neutral. This replaces filled coloured chips in table cells.
- **Filled status chip** (`.chip--good|caution|problem|ai`): `-soft` fill and the matching text colour. Used
  only where one status is the point of the row: Health company status, AI model state, Job page banners.
- **Counter badge** (`.badge`): min-width 18, height 18, radius full, `--t-caption` tabular. Neutral: fill
  `--surface-3`, text `--text-2`. Accent (new count): fill `--accent-soft`, text `--accent`.
- **Removable chip** (`.chip--removable`): chip + a 16 px `×` button; hover on `×` fills `--border-strong`.
- **NEW mark**: not a chip. A 6 px accent dot before the title plus a 2 px accent edge on the row (8.6).

### 5.6 Tabs (`.tabs`)

Underline tabs. Height 36. Text `--t-small` 500, `--text-2`; selected `--text`. A 2 px `--text` indicator
slides under the selected tab (M7). Optional counter badge after the label. Used for: app navigation, Settings
role tabs, Health company tabs.

### 5.7 Menu and popover **new** (`.menu`, `.pop`)

A small anchored panel for: the theme menu, the status popover, the row overflow. Surface `--surface`, radius
`--r-lg`, `--e2`, padding 4. Items: height 32, padding 0 8, radius `--r-sm`, hover `--surface-3`, selected
shows a 16 px tick at the right. Opens below the anchor, 6 px gap, aligned to the anchor's right edge when the
anchor is in the right half of the window. Closes on Esc, outside click, or choosing. Focus moves to the first
item on open and back to the anchor on close. Arrow keys move, Home and End jump.

Implementation: one helper in `common.js`, `JobsApp.popover(anchor, buildContent, opts)`, which appends a
`div.pop` to `body`, positions it with `element.style.left/top` from `getBoundingClientRect()`, and handles the
keys above. No library.

### 5.8 Tooltip **new** (`[data-tip]`)

Pure CSS, from a `data-tip` attribute, via `::after`. Fill `--text`, text `--on-ink`, `--t-caption`, padding
4 8, radius `--r-sm`, max-width 240. Appears 400 ms after hover or immediately on keyboard focus. Every icon-
only button has both `aria-label` and `data-tip`. Existing `title` attributes on icon buttons move to
`data-tip`; `title` stays on truncated text.

### 5.9 Card and section

`.card`: fill `--surface`, 1 px `--border`, radius `--r-lg`, padding `--card-pad`. No shadow.
Section header **new** (`.sec-head`): title in `--t-section` left, meta text `--t-small --text-3` and actions
right, 12 px below it to the content.

### 5.10 Table (`.table`)

Header row: height 32, fill `--surface-2`, `--t-caption` `--text-3`, sentence case, sticky. Sortable heads show
a 12 px arrow only on the sorted column (and on hover for the others at 50% opacity). Rows: `--t-small`,
divider 1 px `--border`, hover fill `--surface-3`. Numbers right-aligned, tabular. The table sits in a card
with zero padding and `overflow: hidden` for the radius.

### 5.11 Banner (`.banner`)

Full-width inside its container. Radius `--r-md`, padding 10 12, 16 px icon, `--t-small`. Variants info
(`--surface-3`), caution, problem, good (`-soft` fills, matching icon colour, text stays `--text`). Optional
action link at the right.

### 5.12 Feedback

- **Spinner**: 14 px ring, 1.5 px stroke, `--text-3` track at 25% and a `--text` quarter arc, 700 ms linear.
- **Skeleton**: fill `--surface-3`, radius `--r-sm`, shimmer per M19. Shapes mirror the real layout exactly
  (same row heights and column widths) so nothing jumps when content arrives.
- **Progress** (`.progress`): track 4 px `--surface-3`, bar `--text` (or `--good` / `--caution` when the bar
  states a verdict), radius full.
- **Empty state** (`.empty`): centred, 20 px icon in `--text-3`, title `--t-section`, text `--t-small
  --text-2` max 420 px, at most one secondary button. Vertical padding 64.
- **Toast** (12.4).
- **kbd**: height 18, min-width 18, padding 0 4, radius `--r-xs`, 1 px `--border-strong`, fill `--surface-2`,
  `--t-mono` 11 px.

### 5.13 Icons

Keep `icons.svg`. All icons 16 px on a 16 grid, 1.5 px stroke, `currentColor`. Add to the sprite: `i-panel-left`
(filters toggle), `i-rows` and `i-rows-dense` (density), `i-inbox` (Outbox), `i-more` (three dots), `i-x-small`,
`i-arrow-up-right` (open posting), `i-chevron-down`. Remove none.

---

## 6. Motion system

### 6.1 Principles

1. Motion has one of four jobs: **confirm** an action (a tick, a press), **connect** two states (a panel
   opening from its trigger, a tab indicator sliding), **direct** attention to something that arrived (a new
   job), or **show the system is alive** (a check is running). If an animation does none of these it is cut.
2. The list never moves under the pointer. Arrivals are held behind the "N new jobs" pill as today.
3. Enter is slower than exit. Exit runs at 70% of the enter duration with `--ease-in`.
4. Only `transform` and `opacity` animate, plus `grid-template-rows` for accordions and `stroke-dashoffset`
   for rings. Never `height`, `width`, `top`, `left`, `box-shadow` on many elements.
5. Nothing loops except: the live dot while a check runs, spinners, skeleton shimmer.
6. Distances are small: 4 to 16 px. Scale changes are 0.96 to 1. No bounce except the two "pop" cases (M5, M13).
7. `prefers-reduced-motion: reduce` turns every transform into a plain 120 ms opacity change and stops all
   loops except spinners (6.5).

### 6.2 Tokens

```css
:root {
  --dur-1: 90ms;    /* hover colour, press */
  --dur-2: 150ms;   /* small state: tick, chip, tooltip, tab text */
  --dur-3: 220ms;   /* menus, accordions, bulk bar, toasts, sliding indicators */
  --dur-4: 320ms;   /* dialogs, drawer, peek panel, chart draw */
  --dur-5: 480ms;   /* count-up on first load only */
  --ease-out: cubic-bezier(0.16, 1, 0.3, 1);       /* enter, expand */
  --ease-in: cubic-bezier(0.4, 0, 1, 1);           /* exit, collapse */
  --ease-in-out: cubic-bezier(0.65, 0, 0.35, 1);   /* things that move from A to B */
  --ease-pop: cubic-bezier(0.34, 1.4, 0.64, 1);    /* tick and counter only */
}
```

### 6.3 How to implement without breaking the rules

- State classes toggled from script (`is-open`, `is-entering`, `is-leaving`) plus CSS transitions and
  `@keyframes`. For exit animations, add `is-leaving`, wait for `transitionend` (with a timeout of the duration
  + 50 ms as a guard), then remove the node.
- `element.animate()` for one-off effects that need measured values (FLIP of the sliding thumb, digit roll).
- `<dialog>`: use `@starting-style` and `transition-behavior: allow-discrete` for open and close; the existing
  `[open]` keyframe stays as the fallback.
- Page-to-page: cross-document view transitions, `@view-transition { navigation: auto; }` in `style.css`.
  Supported in current Chrome and Edge; other browsers simply navigate as today.
- No inline styles in HTML. `element.style.setProperty('--x', …)` from script is fine.

### 6.4 Catalogue

Every animated interaction in the product. "From → to" lists only what changes.

**Global**

| ID | Trigger | What moves | From → to | Duration, easing |
|---|---|---|---|---|
| M1 | Hover on button, row, menu item, tab | background, text colour | rest → hover | `--dur-1` linear |
| M2 | Press on any button | transform | `scale(1)` → `scale(0.98)` | `--dur-1` `--ease-out`; release returns in `--dur-2` |
| M3 | Focus ring | outline | appears instantly | none (never animate focus) |
| M4 | Tooltip | opacity, transform | `0, translateY(2px)` → `1, 0` | 400 ms delay, then `--dur-2` `--ease-out`; hide in 90 ms, no delay |
| M5 | Checkbox tick | tick path `stroke-dashoffset`; box `scale` | dash 16 → 0; `0.9` → `1` | `--dur-2` `--ease-pop`; untick: tick fades in 90 ms |
| M6 | Switch | thumb `translateX`; track colour | 0 → 12 px | `--dur-2` `--ease-in-out` |
| M7 | Segmented control / tabs change | thumb or underline `translateX` + `scaleX` (FLIP from old option's box to new) | old box → new box | `--dur-3` `--ease-in-out`; label colour `--dur-2` |
| M8 | Menu / popover open | opacity, transform, origin at the anchor corner | `0, scale(0.96) translateY(-4px)` → `1, none` | `--dur-3` `--ease-out`; close `--dur-2` `--ease-in` |
| M9 | Dialog open | scrim opacity; panel opacity + transform | scrim `0` → `1`; panel `0, scale(0.98) translateY(8px)` → `1, none` | scrim 200 ms linear; panel `--dur-4` `--ease-out`; close 180 ms `--ease-in` |
| M10 | Toast in / out | opacity, transform | in: `0, translateY(8px)` → `1, 0`; out: → `0, translateY(4px)` | in `--dur-3` `--ease-out`; out `--dur-2` `--ease-in`; when one leaves, the others slide to their new place in `--dur-3` `--ease-in-out` |
| M11 | Accordion (filter section, "checks passed", registry errors) | `grid-template-rows` on a wrapper; content opacity; chevron rotate | `0fr` → `1fr`; `0` → `1` (delayed 60 ms); `0deg` → `90deg` | `--dur-3` `--ease-out`; collapse `--dur-2` `--ease-in` |
| M12 | Sticky bar becomes stuck (Feed toolbar, Job header, table heads) | `box-shadow`, border colour | none → `--e1` | `--dur-2` linear. Driven by a 1 px sentinel and `IntersectionObserver` setting `is-stuck` |
| M13 | A counter changes (nav NEW badge, selected count, filter count) | old digits slide up and fade, new slide in from below; the badge pops once | digits `translateY(0→-8px), 1→0` and `8px→0, 0→1`; badge `scale(1→1.12→1)` | digits `--dur-2` `--ease-out`; pop `--dur-3` `--ease-pop`. Skip if the change happens while the tab is hidden |
| M14 | Theme change | whole page crossfade | old snapshot → new | `document.startViewTransition` with 200 ms linear root crossfade. Fallback: add `theme-switching` on `<html>` for 250 ms, which applies `transition: background-color, color, border-color 200ms linear` to `*` |
| M15 | Navigate between the four pages | page content crossfade; the app bar does not animate | root `opacity 1→0` / `0→1`; app bar has `view-transition-name: appbar`; nav underline is `view-transition-name: nav-ind` so it slides to the new tab | 150 ms linear root; underline `--dur-3` `--ease-in-out` |
| M16 | Status pill: a check starts / ends | dot colour; live ring | idle: solid 6 px dot. Running: dot turns accent and a ring pings `scale(1→2.2), opacity 0.5→0` | ping 1600 ms `--ease-out` infinite while running; colour change `--dur-2` |
| M17 | Status pill: countdown ring (14 px, replaces the hero ring) | `stroke-dashoffset` | follows time left | updated once a second with `transition: stroke-dashoffset 1s linear` |
| M18 | Copy to clipboard | button icon swaps to a tick, then back | icon crossfade + `scale(0.8→1)` | swap `--dur-2` `--ease-pop`; holds 1200 ms; back in `--dur-2` |
| M19 | Skeleton | background-position of a 3-stop gradient (`--surface-3`, `--border`, `--surface-3`) | 100% → -100% | 1400 ms linear infinite. Show skeleton only if loading lasts over 150 ms; once shown keep it at least 300 ms |
| M20 | Content replaces skeleton | opacity | 0 → 1 | 180 ms linear; no movement |
| M21 | Save bar / bulk bar appears | opacity, transform | `0, translateY(16px)` → `1, 0` | `--dur-3` `--ease-out`; leave `--dur-2` `--ease-in` to `translateY(8px)` |
| M22 | Progress bar value | `transform: scaleX` (origin left) | old → new | `--dur-4` `--ease-in-out` |

**Feed**

| ID | Trigger | What moves | From → to | Duration, easing |
|---|---|---|---|---|
| F-M1 | First paint of the list | rows fade in, first 12 only, staggered | `opacity 0, translateY(4px)` → `1, 0` | `--dur-3` `--ease-out`, 20 ms stagger (240 ms total). Rows 13+ appear with no animation |
| F-M2 | A filter changes | the list does not animate row by row. The list container dips | `opacity 1 → 0.5 → 1` | 60 ms out, swap, 120 ms in, linear. The count in the toolbar uses M13. An active-filter chip enters with `opacity 0, scale(0.9)` → `1, 1` in `--dur-2` `--ease-out`, leaves in 90 ms |
| F-M3 | New job arrives while at the top | the row's wrapper expands and the row fades in; then a highlight fades | wrapper `grid-template-rows 0fr → 1fr`; row `opacity 0 → 1`; background `--accent-soft` at 100% → normal new-row tint | expand `--dur-4` `--ease-out`; fade starts at 100 ms; highlight decays over 2400 ms linear. Several arrivals stagger by 40 ms, at most 5 animate; the rest appear |
| F-M4 | New jobs arrive while scrolled down | the "N new jobs" pill drops in under the toolbar | `opacity 0, translateY(-8px) scale(0.96)` → `1, none` | `--dur-3` `--ease-out`. Count changes use M13. On click: scroll to top with `behavior: smooth`, pill leaves in `--dur-2`, then F-M3 |
| F-M5 | Tick a row | M5 on the box; row background | normal → `--surface-3` | `--dur-1` linear |
| F-M6 | First row ticked / last unticked | bulk bar M21; page bottom padding grows so the last row is not covered | padding 0 → 72 px | padding change is instant (below the fold) |
| F-M7 | Shift-click range | all rows in the range tick at once | M5 with a 12 ms stagger, capped at 15 rows; the rest are instant | as M5 |
| F-M8 | "Mark all as seen" | NEW dots and row edges fade; the "new above" divider collapses; the New badge counts down to 0 | dots `opacity 1 → 0`, `scale 1 → 0.5`; divider M11 collapse; badge M13 | dots `--dur-3` `--ease-in`, top to bottom stagger 15 ms capped at 300 ms total |
| F-M9 | Keyboard cursor moves (j / k) | a 2 px `--text` bar at the row's left edge and a `--surface-3` background jump to the new row | instant on the new row; old row fades out in 90 ms | no travel animation: speed matters more than flourish. Scroll uses `scrollIntoView({block: 'nearest'})`, not smooth |
| F-M10 | Filter panel collapse / expand (`[` or the toolbar button) | panel `translateX` and opacity; the list column grows | panel `0 → -16px, 1 → 0`; grid column `264px → 0` | `--dur-3` `--ease-in-out` on `grid-template-columns` (one element, acceptable). Under 1100 px it is the drawer instead: M-drawer |
| F-M11 | Location "+N" expand in a row | the extra locations list | M11 | `--dur-3` |
| F-M12 | Row hover actions (open posting, details) | opacity | 0 → 1 | 120 ms linear after a 40 ms delay; hide instantly. Always visible on focus-within and on touch |
| F-M13 | Sent status changes on a row (waiting → sent) | the status dot and word crossfade; one soft flash of the cell | `--good-soft` background → transparent | crossfade `--dur-2`; flash 900 ms linear, once |
| F-M14 | "AI reading" finishes on a row | the spinner fades; filled-in cells fade in | opacity | `--dur-2` then 180 ms |
| F-M15 | Offline | list desaturates | `opacity 1 → 0.6` | `--dur-4` linear; banner uses M11 |
| M-drawer | Filter drawer on narrow windows; peek panel (8.9) | scrim opacity; panel `translateX` | filter drawer from the left `-24px, 0 → 0, 1`; peek from the right `24px, 0 → 0, 1` | `--dur-4` `--ease-out`; close 220 ms `--ease-in` |

**Job**

| ID | Trigger | What moves | From → to | Duration, easing |
|---|---|---|---|---|
| J-M1 | Arrive from the Feed | the job title morphs from the row to the page header (shared `view-transition-name: job-title`, set on the clicked row's title from script just before navigating and on the page's `h1`) | row position and size → header position and size | `--dur-4` `--ease-in-out`; the rest is M15. If unsupported: nothing |
| J-M2 | Previous / Next | content crossfades; a 12 px slide in the direction of travel | out `opacity 1 → 0, translateX(0 → ∓12px)`; in from `±12px` | out 120 ms `--ease-in`; in `--dur-3` `--ease-out`. Implement by swapping content in place (the page already loads by id) or via view-transition classes |
| J-M3 | Header sticks on scroll | compact header appears: title shrinks 24 → 15 px, meta line hides, actions stay | driven by `is-stuck`; `font-size` change is replaced by showing a second, compact title that fades in while the large one scrolls away | compact row `opacity 0 → 1, translateY(-4px → 0)` `--dur-2` `--ease-out` |
| J-M4 | "7 checks passed" disclosure | M11 | | |
| J-M5 | Send to Zytheq succeeds | button label becomes "Sent" with a tick for 1500 ms; the "Sent to" list in the sidebar gains a row (M11 expand) | | M18 timing |
| J-M6 | Facts fill in after AI reading | values crossfade from "Reading…" to the value | opacity | 180 ms |

**Settings**

| ID | Trigger | What moves | From → to | Duration, easing |
|---|---|---|---|---|
| S-M1 | Add a phrase | the new chip | `opacity 0, scale(0.9)` → `1, 1` | `--dur-2` `--ease-pop` |
| S-M2 | Remove a phrase | the chip collapses; neighbours close the gap | `opacity → 0, scale → 0.9` in 90 ms, then remove. Neighbours move with FLIP (`element.animate` translate from old to new box) | FLIP `--dur-3` `--ease-in-out` |
| S-M3 | Switch role tab | M7 on the underline; editor content crossfades | opacity 1 → 0 → 1 | 90 ms out, 150 ms in |
| S-M4 | Pick an experience mode | radio M5-style dot; the preview chips change state | each chip that changes crossfades its icon and colour | `--dur-2`, 30 ms stagger left to right |
| S-M5 | First unsaved change | save bar M21; the section's nav dot appears | dot `scale 0 → 1` | `--dur-2` `--ease-pop` |
| S-M6 | Save | button shows a spinner; on success it shows a tick and "Saved" for 1200 ms, then the bar leaves; nav dots fade | | M18 timing, then M21 exit |
| S-M7 | Server rejects a field | the field's error text appears (M11); the page scrolls to it; the input shakes once | `translateX(0, -4px, 4px, -2px, 0)` | 240 ms linear, once. No shake under reduced motion |
| S-M8 | Section nav scroll spy | the 2 px indicator slides between items | `translateY` | `--dur-3` `--ease-in-out` |

**Health**

| ID | Trigger | What moves | From → to | Duration, easing |
|---|---|---|---|---|
| H-M1 | First paint of KPI numbers | count up from 0 | number text | `--dur-5` `--ease-out`, first load only. Later refreshes crossfade in `--dur-2` only if the value changed |
| H-M2 | First paint of the checks chart | bars grow from the baseline | `scaleY(0 → 1)`, origin bottom | `--dur-4` `--ease-out`, stagger `min(8ms, 400ms / bars)`. The 30-second refresh never replays it; a new bar grows alone |
| H-M3 | Hover a bar | the bar goes to `--text`; a tooltip with time, duration and counts | M4 without delay | |
| H-M4 | "Run check now" | button M2, then spinner and "Starting…"; the status row's badge changes to "Checking" with the live dot (M16) | | |
| H-M5 | A check is running | the newest bar in the chart is hatched and its top edge pulses | `opacity 1 → 0.5 → 1` | 1600 ms `--ease-in-out` infinite, that one bar only |
| H-M6 | Source bars and company split bar | M22 on first paint, 30 ms stagger per row, capped at 300 ms | | |
| H-M7 | Sort a company column | arrow rotates 180°; rows crossfade | rotate `--dur-2`; body `opacity 1 → 0.5 → 1` as F-M2 | |
| H-M8 | Company tab change | M7 underline; table body as F-M2 | | |
| H-M9 | Retest an AI model | button spinner; the state chip crossfades when the answer arrives; one flash as F-M13 in the result's colour | | |

### 6.5 Reduced motion

```css
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation-duration: 0.01ms !important; animation-iteration-count: 1 !important;
    transition-duration: 120ms !important; transition-property: opacity, background-color, color, border-color !important;
    scroll-behavior: auto !important; }
  .spinner { animation-duration: 700ms !important; animation-iteration-count: infinite !important; }
  ::view-transition-group(*), ::view-transition-old(*), ::view-transition-new(*) { animation: none !important; }
}
```

Script effects (`element.animate`, count-up, FLIP, staggers) check `matchMedia('(prefers-reduced-motion:
reduce)')` and skip. The existing `reducedMotion()` helper in `feed.js` moves to `JobsApp`.

---

## 7. App shell

### 7.1 App bar

```
┌──────────────────────────────────────────────────────────────────────────────────────────────┐
│ ◉ Jobs    Feed 6   Settings   Health •                    ● Checked 4 min ago · next 11 min ◔  ◐ │  52 px
└──────────────────────────────────────────────────────────────────────────────────────────────┘
```

- Full width, `position: sticky; top: 0`, fill `--surface`, bottom border 1 px `--border`, height 52. Inner
  content max-width `--page-max`, side padding `--page-pad`.
- **Brand**: the mark becomes a solid 18 px `--text` ring with a 6 px `--accent` centre (no gradient, no glow),
  then "Jobs" in 15 / 600.
- **Nav**: underline tabs (5.6), 24 px left of the brand, items 20 px apart, the underline sits on the bar's
  bottom border. "Feed" carries the accent counter badge when there are new jobs. "Health" carries a 6 px dot:
  hidden when `ok`, caution when `attention` or `first_look`, problem when `down`. A green dot at all times is
  noise, so `ok` shows nothing.
- **Status pill** (right): height 28, radius full, fill `--surface-2`, 1 px `--border`, `--t-small`. Contents:
  dot (M16), text exactly as the poller writes it today, and a 14 px countdown ring (M17). Clicking opens the
  **status popover** (5.7) instead of jumping to Health:
  - Next check in `10:59` (mono, live)
  - Last check `4 min ago`, took `11.9 min`
  - First look `3,790 of 3,806` with a progress bar (only while unfinished)
  - Reasons, when the verdict is `attention` (one line each)
  - Link "Open Health"
  This is where the hero ring's information now lives.
- **Theme button**: one icon button showing the current theme's icon; opens a menu: System, Light, Dark, with a
  tick on the current one. Default for a new browser changes from `dark` to `system` (`theme.js`).
- Markup: the same block in all four HTML files is replaced by the new one (identical in each). Ids stay:
  `nav-feed`, `nav-new`, `nav-new-n`, `nav-settings`, `nav-health`, `nav-health-dot`, `status-pill`,
  `status-text`, `status-live`. `#theme-switch` becomes a `button#theme-btn`; `common.js` builds the menu.

### 7.2 Page frame

`main.page`: max-width `--page-max` for the Feed, `--content-max` for the others, side padding `--page-pad`,
top padding 20. Background `--bg`. No glow, no dots.

Each page starts with a **page header** row: title (`--t-page`) and a one-line summary (`--t-small --text-2`)
on the left, page actions on the right. Height about 56. On the Feed the header is:

```
Feed    6 new since 3:45 am · 23 open matches
```

"6 new" is in `--accent` when above zero. The states of the old hero map to this sentence:

| State | Sentence |
|---|---|
| new > 0 | `6 new since 3:45 am · 23 open matches` |
| none new, some open | `Nothing new since 3:45 am · 23 open matches` |
| first look running | `First look: 3,100 of 3,806 companies read. New jobs appear as they are published.` |
| nothing yet | `No matching jobs yet. New ones appear within minutes of being published.` |
| loading | skeleton line 240 px |

---

## 8. Feed

### 8.1 Layout

```
┌ app bar ─────────────────────────────────────────────────────────────────────────────────────┐
│ Feed   6 new since 3:45 am · 23 open matches                                                  │ page header
├───────────────┬───────────────────────────────────────────────────────────────────────────────┤
│ Filters  3    │ [▤] [🔍 Search titles, companies, places        /]  All | New 6   ✓ Mark all as seen     23 jobs   ⤓ Export  ✉ Outbox 2  ≡ ≣ │ toolbar (sticky)
│ Clear all     │ Product Manager 6 · Business Analyst 2 · AI Engineer 4 · Software Engineer 8 · Cybersecurity 3   │ role row
│               │ Remote ×   California ×   Senior ×                          Clear all          │ active filters (only when any)
│ JOB           ├───────────────────────────────────────────────────────────────────────────────┤
│ ▾ Location    │ ☐  Job                         Role     Workplace  Type  Experience  Eligibility   Sent to   Seen │ column heads (sticky)
│ ▾ Workplace   │ Today · 6                                                                       │
│ ▸ Job type    │ ☐ ● Senior Software Engineer…  ● Software  Remote  Full-time  5+ yrs  ● Sponsors visas   –    2m  │
│ ▾ Level       │      Stripe · San Francisco, CA +2                                              │
│ ▸ Experience  │ …                                                                               │
│ ▾ Posted      │ ── 6 new above · since 3:45 am ──────────────────────────────────────────────── │
│ ELIGIBILITY   │ …                                                                               │
│ COMPANY       │ Yesterday · 5                                                                   │
│ WORKFLOW      │ …                                                                               │
└───────────────┴───────────────────────────────────────────────────────────────────────────────┘
                              ┌ 12 selected · Select all 230 · Clear │ Export  [Send to Zytheq] ┐   bulk bar
```

Grid: `grid-template-columns: var(--rail-w) minmax(0, 1fr); gap: 24px`. With the panel collapsed:
`0 minmax(0, 1fr); gap: 0`. The toolbar, role row and active-filter row sit on `--bg`. Under them the list is one card
(`--surface`, 1 px border, radius `--r-lg`) that holds the column heads and the rows.

### 8.2 What was removed from the Feed

The hero band (date, serif headline, countdown card), the monogram tiles, the "Select" button, the rail's
"Done" button on wide windows, the second "Mark all seen", the keyboard hints in the rail.

### 8.3 Toolbar

Sticky at `top: var(--appbar-h)`, height 48, background `--bg`, gains `--e1` and a bottom border when stuck
(M12). Three zones, left to right:

1. **Find.** Filter-panel toggle (icon button `i-panel-left`, `aria-expanded`, `data-tip="Filters ["`; shows a
   neutral counter badge with the number of active facets when the panel is collapsed). Search field, 320 px
   (grows to 420 on focus is not done: fixed width, no layout shift), placeholder "Search titles, companies,
   places", `/` kbd hint at its right end which hides while typing.
2. **View.** Segmented control: `All` | `New 6`. Then the quiet button "Mark all as seen" (tick icon), shown
   only while the new count is above zero.
3. **Act** (pushed right with `margin-left: auto`). Result count as text (`23 jobs`, or `12 of 23 jobs` when
   filters hide some; `--t-small --text-2`, tabular; M13). Then `Export` (quiet, icon `i-download`), `Outbox`
   (quiet, icon `i-inbox`; counter badge in problem colour for failed sends, neutral for waiting; hidden until
   Zytheq is set up, as today), then the density control: a two-button icon segmented control (`i-rows`,
   `i-rows-dense`) with tips "Comfortable" and "Compact".

`buildBar()` in `feed.js` builds this. `ui.selectBtn` is deleted along with `togglePicking` and `feed.picking`
(see 8.7).

### 8.4 Filter panel

Width 264. Sticky at `top: calc(var(--appbar-h) + 16px)`, `max-height: calc(100vh - var(--appbar-h) - 32px)`,
`overflow-y: auto` with a **visible** thin scrollbar (`scrollbar-width: thin`; remove the rule that hides the
WebKit scrollbar). No card: it sits on `--bg`, separated from the list by the 24 px gap.

**Panel header** (sticky inside the panel, fill `--bg`): "Filters" in `--t-section`, a neutral counter badge
with the number of active facets, and at the right the link-button "Clear all" (disabled look at zero). This is
`ui.reset`; it moves here from the bottom.

**Groups and sections.** A group name is an overline (`--t-overline --text-3`, 20 px above, 8 px below). A
section is a collapsible row (M11): header height 32, title `--t-small` 500, chevron at the left, and at the
right a **summary of its current value** in `--text-3` when collapsed (for example "California, +2", "Remote",
"3 to 6 yrs"), or nothing when it is at its default. A section whose filter is on shows its title in `--text`
weight 600; there is no separate dot.

| Group | Section (was) | Control | Open by default |
|---|---|---|---|
| **Job** | Location | search field "State or city" + checkbox list with counts; chosen places first; "Show 8 more" | yes |
| | Workplace (Arrangement) | radio list: Any, Remote, Hybrid, On-site, Not stated | yes |
| | Job type | radio list: Any, Full-time, Part-time, Contract, Contract-to-hire, extras that exist, Not stated | no |
| | Level | checkbox list with counts; helper line "Read from the job title" under the list | yes |
| | Experience | two number fields "Min" and "Max" with "years" after; checkbox "Include jobs that don't state it" | no |
| | Posted within | full-width segmented control: Any, 24 h, 3 d, 7 d | yes |
| **Eligibility** | (Visa and flags) | two checkboxes: "Hide jobs with no visa sponsorship", "Show jobs for US persons only" | yes (no collapse: always shown, two lines) |
| **Company** | Company | search field + list; single choice as today (radio behaviour, click again to clear); "Show 8 more" | no |
| | Company list (Group) | checkbox list with counts | no |
| | Applicant system (Source system) | checkbox list with counts; helper "The system a company hires through. It decides how applying works."; hidden when fewer than two systems, as today | no |
| **Workflow** | Sent status (Zytheq) | radio list: Any, Not sent, Sent, "Not sent to <name>" per person when two or more; whole group hidden until Zytheq is visible, as today | no |

Rules for the lists:

- Row height 28. Checkbox or radio at the left, label, count right-aligned in `--t-caption --text-3` tabular.
  A row with count 0 is at 45% opacity but still clickable (as today).
- Location and Company become checkbox-style rows visually (Company keeps single-choice logic; render it with
  radio marks). The `.co-item` toggle-row look is retired.
- Open/closed state of each section is remembered in `localStorage` under `jobs.rail` as
  `{"place":1,"workplace":1,"jobtype":0,…}`. A section with an active filter is forced open on load.
- The Role facet is not in the panel (8.5).
- `buildRail()` appends sections in the order of this table. `section()` gains the collapsible header and the
  summary; add `summaryOf(key)` returning the text for each facet from `F`.

### 8.5 Role row and active filters

**Role row.** Directly under the toolbar. Five toggle chips in a row: role dot (6 px, role colour), name, count
(`--t-caption --text-3`). Height 28, radius full, 1 px `--border`, fill `--surface`. On: fill `--text`, text
and count `--on-ink`, dot stays. None on means all roles (as today). These are the existing `rail.roleItems`
checkboxes restyled; logic unchanged.

**Active-filter row.** Appears (M11) only when at least one facet other than Role and Search is on. One
removable chip (5.5) per active value, in panel order:

| Facet | Chip text |
|---|---|
| place | the place label, one chip each |
| workplace | `Remote` / `Hybrid` / `On-site` / `Workplace not stated` |
| jobtype | the type name |
| level | the level name, one chip each |
| exp | `3 to 6 yrs`, `3+ yrs`, `up to 6 yrs`; plus `Experience must be stated` when `expunstated` is off |
| posted | `Last 24 hours`, `Last 3 days`, `Last 7 days` |
| nosponsor | `No-sponsorship jobs hidden` |
| us | `US-persons-only jobs shown` |
| company | the company name |
| group | the list name, one chip each |
| ats | the system name, one chip each |
| zy | `Not sent`, `Sent`, `Not sent to <name>` |

Removing a chip changes `F` exactly as the panel control would and calls `onFiltersChanged()`. At the right end
of the row: "Clear all". If chips exceed one line they wrap; the row never scrolls horizontally.

New function `buildActiveRow()` and `updateActiveRow(a)` called from `updateRail(a)`.

### 8.6 The row

Column grid (set once as `--feed-cols` on the list card; heads and rows share it):

```
28px  minmax(280px, 1fr)  104px  92px  96px  88px  148px  120px  56px  32px
check Job                 Role   Workplace Type Experience Eligibility Sent to Seen actions
```

`column-gap: 12px`, row padding 0 12. "Sent to" exists only when Zytheq is visible; otherwise the column is
dropped from the template. Columns drop by container width as in Part 13.

**Comfortable row (56 px, two lines in the Job cell):**

```
☐  ● Senior Software Engineer, Payments Infrastructure   ⟳     ● Software   Remote   Full-time   5+ yrs   ● Sponsors visas      ● Sent · Maya   2m   ↗
     Stripe · San Francisco, CA +2 · Sequoia +1                                                            ● Clearance preferred
```

| Part | Spec |
|---|---|
| Checkbox | 5.3. Always in the DOM. At rest: `opacity 0`; visible on row hover, row focus-within, when the row is ticked, and on all rows while any row is ticked. On touch screens always visible. |
| NEW | 6 px `--accent` dot, 8 px before the title, plus a 2 px `--accent` left edge on the row and a `--accent-soft` row tint at 50% strength. Screen-reader text "New: " before the title. |
| Title | `--t-body-strong`, `--text`, one line, ellipsis. It is a link to `/job.html?id=` (not the posting). Visited colour is not applied. |
| AI reading | after the title: a 12 px spinner in `--ai` with `data-tip="AI is still reading this posting"` and sr text. No chip. |
| Line 2 | `--t-small`. Company in `--text-2` weight 500; `·`; first location in `--text-3`, with the existing `+N` button (now a quiet text button in `--text-3`, underlined on hover); then `·` and the first company list name in `--text-3` with `+N` (a tooltip lists them all). The label "Remote, country not stated" is folded into the location text as `Remote (country not stated)`. |
| Role | role dot + short name (`ROLE_SHORT`) in `--t-small --text-2`. If the label "role unsure" is present, a `?` in `--caution` follows with the existing tooltip text. |
| Workplace, Type, Experience | `--t-small --text`. Unknown: a centred `·` in `--text-4` with the existing sr text ("… not stated"). Experience is tabular. |
| Eligibility | up to two status lines (5.5 `.status`), `--t-small`: sponsorship first (`● Sponsors visas` good dot; `● No sponsorship` problem dot, text `--text-2`), then flags with a caution dot: `US persons only`, `Clearance preferred`. Nothing stated: centred `·`. With two lines, the second is `--t-caption`. In compact density only the most severe one shows, with `+1` and a tooltip. |
| Sent to | `.status`: waiting = neutral dot + `Waiting · Maya`; sent = good dot + `Sent · Maya`; failed = problem dot + `Failed · Maya`; several people = `Sent · 3` with a tooltip listing them. This replaces `Z.chip()` in the row; `zytheq.js` gets `Z.status(entries)` returning this node. |
| Seen | `--t-mono`, right-aligned, `J.gutterTime()`. `--accent` under 60 minutes, else `--text-3`. `title` keeps the full "First seen … · Posted …". A delayed source adds a 12 px clock icon before the time with the existing tooltip. |
| Actions | one icon button `i-arrow-up-right`, `data-tip="Open posting  Enter"`, an `extLink` to the posting. Hidden at rest, shown per F-M12. The old chevron is removed because the whole row leads to the detail. |

**Row behaviour**

- Hover: fill `--surface-3`.
- Click on the row outside any control: go to the Job page (after `persistView()`), or open the peek panel once
  phase 7 exists. Ctrl / Cmd / middle click on the title opens the Job page in a new tab as a normal link.
- Ticked: fill `--surface-3`, checkbox visible.
- Keyboard cursor (`is-cursor`): fill `--surface-3` plus a 2 px `--text` bar at the left edge (inside the NEW
  edge if both).
- Divider: 1 px `--border` between rows; none before a day header.

**Compact row (36 px, one line):** title, then `· Company` in `--text-2` on the same line; the location moves
into a tooltip on the company; the other columns are unchanged.

**Day header:** height 28, fill `--surface-2`, sticky under the column heads, text `Today · 6`
(`--t-caption --text-3`, the count is the number of rows of that day that match).

**"New above" divider:** height 28, a 1 px `--accent-line` rule with the text `6 new above · since 3:45 am` in
`--t-caption --accent` set on the rule at the left. No button.

**Column heads:** 5.10. The first head is a checkbox: unticked, indeterminate (some ticked) or ticked (all
matching rows ticked); clicking it calls `selectAllShown()` or clears.

**More rows:** the "Show 200 more" button stays as the fallback for the scroll observer, as a quiet full-width
row at the bottom of the card.

**Under the card:** one line, `--t-caption --text-3`, centred:
`/ search · j k move · Enter open posting · d details · x select · n new only · [ filters`.

### 8.7 Selecting and the bulk bar

- `sel` works as today. Ticking is always possible, so `feed.picking`, `togglePicking`, `ui.selectBtn` and the
  `.is-picking` class go. `endPicking()` becomes `clearSelection()`.
- The bulk bar (`.dock`) shows when `sel.size > 0`. Fixed, bottom 24 px, centred, height 48, fill `--text`,
  text `--on-ink` (an inverted bar: it must read as a different layer), radius `--r-lg`, `--e2`, padding 0 8 0
  16, gap 4.
  Contents: `12 selected` (M13) · quiet-on-ink button "Select all 230" (hidden when all are ticked) · "Clear"
  (`Esc`) · a 1 px divider · "Export" · **"Send to Zytheq"** (on-ink primary: fill `--on-ink`, text `--text`).
- `x` ticks the cursor row; Shift-click takes the range; `Esc` clears. Unchanged.

### 8.8 States

| State | What shows |
|---|---|
| Loading (first) | Toolbar and panel render at once with their controls disabled; the card shows 10 skeleton rows that match the row grid (M19). |
| First look in progress, no rows | Empty state: clock icon, "Taking a first look at your companies", the existing sentence, a progress bar 320 px wide with `3,100 of 3,806`, the next-check line. |
| No matching jobs yet | Empty state: "No matching jobs yet" and the existing sentence. No button. |
| New view, nothing new | "Nothing new since 3:45 am" and a secondary button "Show all jobs". |
| Filters hide everything | "No jobs match these filters", "`N` jobs are hidden by them.", secondary button "Clear all filters". The active-filter row stays visible above, so single filters can be removed. |
| Load failed | Alert icon, "The feed did not load", the error text, secondary button "Try again". |
| Offline after load | A problem banner between the role row and the card: "Can't reach the app. Showing what was loaded at 4:12 pm." The list goes to 60% opacity (F-M15) and stays usable. |
| New arrivals while scrolled | The pill "↑ 3 new jobs", fixed under the toolbar, centred over the list: height 32, radius full, fill `--text`, text `--on-ink`, `--e2`. |

### 8.9 Peek panel (last phase, optional)

A right-hand panel that shows the Job detail without leaving the Feed, so an operator can go down the list with
`j` / `k` and read each job.

- Width 520, fixed to the right edge under the app bar, full height, fill `--surface`, left border, `--e3`. No
  scrim: the list stays usable. The page gets `padding-right: 520px` at 1440 px and wider so the list is not
  covered; below that it overlays.
- Opens on row click or `d`; `Esc` or the close button closes it; `j` / `k` change the job in it (content
  crossfade 120 ms). A header button "Open full page" goes to `/job.html?id=`.
- Content is the Job page's sections in one column: header, banners, summary strip, screening, evidence,
  locations, sent, record.
- Build: move the section builders of `job.js` into a shared `window.JobsJob = { render(container, data,
  opts) }` and have both `job.js` and `feed.js` call it. Until this phase exists, row click navigates to the
  Job page.

---

## 9. Job page

### 9.1 Layout

```
← Feed                                                            ‹  4 of 23  ›
┌──────────────────────────────────────────────────────────────────────────────┐
│ [J] JPMorgan Chase · Fortune 500                                              │
│ Vice President – Core Experiences Product Manager                       ● New │
│ ● Product Manager · New York, NY, United States · Posted 8 Dec, 4:17 am · seen 23 min later │
│ [Open posting ↗]  [Send to Zytheq]  [⧉]                                       │
└──────────────────────────────────────────────────────────────────────────────┘
(banners)
┌ main, 1fr ────────────────────────────────────┐ ┌ side, 320 px, sticky ──────┐
│ Summary                                       │ │ Sent to                    │
│ Workplace │ Job type │ Experience │ Visa      │ │ ● Sent · Maya · 9 Dec      │
│ Hybrid    │ Full-time│ 7+ years   │ ● No sp…  │ │                            │
│ job board │ job board│ rules      │ rules     │ │ Locations (3)              │
│                                               │ │ New York, NY          ↗    │
│ Screening                                     │ │ Jersey City, NJ       ↗    │
│ ⚠ No visa sponsorship offered                 │ │                            │
│    you have not chosen to hide these          │ │ Record                     │
│ ▸ 7 checks passed                             │ │ First seen   8 Dec, 4:40 am│
│                                               │ │ Posted       8 Dec, 4:17 am│
│ Evidence                                      │ │ System       Greenhouse    │
│ Experience · 7+ years · Rules                 │ │ Job id       6543210       │
│ │ "7+ years of product management…"           │ │ …                          │
│ Visa sponsorship · No sponsorship · Rules     │ └────────────────────────────┘
│ │ "We are not able to provide…"               │
└───────────────────────────────────────────────┘
Esc back · ← → previous / next · Enter open posting
```

Page max-width `--content-max` (1120). Grid `minmax(0, 1fr) 320px`, gap 24.

### 9.2 Parts

- **Top row.** Left: quiet button "← Feed" (uses `goBack()` as today). Right: pager: icon buttons `‹` `›` with
  `4 of 23` between them in `--t-small --text-3` tabular (position from `jobs.feedOrder`; hidden when the page
  was not reached from the Feed).
- **Header card.** A 32 px neutral monogram (fill `--surface-3`, text `--text-2`, radius `--r-md`), company
  name `--t-body-strong`, then company lists as quiet chips. Title `h1` in 24 / 30 / 600, max three lines.
  Meta line `--t-small --text-2`: role dot + role name · first location (`+N` scrolls to Locations) · "Posted …"
  · "seen … later" (in `--accent` only when the job is new). NEW shows as an accent `.status` at the title's
  right. Actions: **Open posting** (primary, `i-arrow-up-right`), **Send to Zytheq** (secondary, `i-send`;
  becomes "Send again" when already sent), **Copy link** (icon button, M18).
  When the header scrolls out, a compact sticky bar (height 48, `--surface`, bottom border, M12 / J-M3) shows
  the title in `--t-body-strong` with ellipsis, the company in `--text-3`, and the same three actions at `--sm`.
- **Banners** (5.11), in this order when they apply: problem "This posting has closed"; caution "Flagged US
  persons only"; info "The full posting has not been read yet. Its description is fetched on the next check,
  and the facts below fill in then."
- **Summary.** One card with a four-cell strip, cells divided by 1 px `--border`. Each cell: label
  (`--t-caption --text-3`), value (`--t-section`; the visa value uses `.status` with its dot), source
  (`--t-caption --text-3`: "job board", "rules", or "AI" with a violet dot). Unknown value: "Not stated" in
  `--text-3`. Pending AI: "Reading…" with a spinner (J-M6).
- **Screening** (was "Why you are seeing this" / "Why this is not in your feed"). Title "Screening" with the
  outcome at the right as `.status`: good "Shown in your feed" or problem "Not in your feed".
  Order of lines: failed first, then waiting, then notes, then a disclosure "7 checks passed" (closed by
  default, M11) containing the passed lines. Each line: 16 px icon (tick good, alert caution, cross problem,
  clock neutral), text `--t-body`, detail `--t-small --text-3` on the same line right-aligned at 50% width
  (wraps under on narrow). If everything passed, the section shows only the disclosure.
- **Evidence** (was "What the posting says"). One card, facts separated by 1 px `--border`, 16 px padding each.
  Fact header: field name `--t-body-strong`, value chip (quiet; or `.status` with a dot for visa), and a source
  tag at the right: "Rules", "Job board", or "AI · <model>" in violet. If `unsure`, a caution `.status`
  "Unsure". Below: the sentence in a quote block: 2 px left border `--border-strong`, padding-left 12,
  `--t-body --text-2`, in typographic quotes, not italic. No evidence: "No sentence recorded" in `--text-3`.
- **Side column** (sticky at `top: calc(var(--appbar-h) + 64px)`):
  - **Sent to**: one `.status` line per person with the time; "Not sent yet" when empty. Hidden when Zytheq is
    not set up.
  - **Locations (n)**: "Judged as: United States" in `--t-caption --text-3`, then one row per posting of the
    group: location text and an `↗` link to that posting. More than six: "Show all n" (M11).
  - **Record**: a definition list, always open (the old disclosure goes): First seen, Posted, Applicant system,
    Source job id, Internal id, AI reading state. Values `--t-small`, ids in `--t-mono` with copy-on-click.
- **Key hints** under the grid as on the Feed.

### 9.3 States

Loading: skeleton of the header card, the strip and three evidence blocks. Not found: empty state "This job is
not in the app" with "Back to the feed". Load error: empty state with the message and "Try again".

---

## 10. Settings

### 10.1 Layout

```
Settings   What the feed shows. Saving re-checks stored jobs against the new rules at once.
┌ nav 200 ┐ ┌ content, max 840 ──────────────────────────────────────────────────┐
│ Roles  •│ │ Roles                                                              │
│ AI title│ │ Product Manager 6 • | Business Analyst 2 | AI Engineer 4 | …       │
│ Experien│ │ ┌ Include · 6 ───────────────┐ ┌ Exclude · 4 ──────────────────┐   │
│ Job type│ │ │ product manager ×  …       │ │ project manager ×  …          │   │
│ Visibili│ │ │ [Add a phrase…           ] │ │ [Add a phrase…              ] │   │
│ Files   │ │ └────────────────────────────┘ └───────────────────────────────┘   │
└─────────┘ └────────────────────────────────────────────────────────────────────┘
                     ┌ 3 unsaved changes            Discard   [Save changes] ┐
```

- **Section nav**: sticky, 200 px. Items height 32, `--t-small`, selected `--text` weight 500 with a 2 px
  `--text` indicator at the left that slides (S-M8). A 6 px `--accent` dot after a section name with unsaved
  changes (S-M5). Under 860 px the nav becomes a horizontal scrolling tab row, sticky under the app bar.
- Each section is a card with a `.sec-head` and a one-line description in `--t-small --text-2`.

### 10.2 Roles

- Description, once: "A job matches a role when its title contains one of the include phrases as whole words
  and none of the exclude phrases. Type a phrase and press Enter, or paste several lines."
- **Role tabs** (5.6): one per role: role dot, name, the feed count as a neutral badge; an accent dot when that
  role has unsaved changes. The selected role is kept in `sessionStorage` (`jobs.settings.role`).
- **Editor**: two columns of equal width (stacked under 720 px). Column header: "Include · 6" / "Exclude · 4"
  (`--t-body-strong`, count in `--text-3`) and a helper in `--t-caption --text-3`: "A title needs one of
  these" / "A title must have none of these".
- **Token field**: a bordered box (5.2 look, min-height 96, padding 8) holding removable chips (5.5, wrap, gap
  6) and, as the last item, a borderless input "Add a phrase…". Clicking anywhere in the box focuses the input.
  Enter or comma adds; Backspace in an empty input selects the last chip, a second Backspace removes it; paste
  with line breaks adds several (existing `addPhrases`). Duplicates flash the existing chip once
  (`--caution-soft` for 600 ms) instead of adding. Added-but-unsaved chips have a 1 px `--accent-line` border;
  removed-but-unsaved phrases are listed under the box as "Removed: x, y · Undo".
- **Conditions note** (the non-editable `include_requires` / `exclude_unless` text): an info banner under the
  columns, text unchanged.
- **Error** "No include phrases, so this role matches nothing.": caution banner at the top of that role's
  editor, and a caution dot on its tab.

### 10.3 AI titles

- `.sec-head`: title "AI titles", meta "`n` waiting" when the queue is not empty, or the info banner "AI title
  sorting is off" when not enabled.
- Controls row: search field (240 px), a role select (All, No role, each role) as a native `<select>` styled as
  5.2, and the total at the right.
- Table (5.10): Title core · Role (an inline native select per row to overrule; a user's own verdict shows a
  quiet chip "Yours") · Source (`.status`: AI violet + model, or "You") · Sample title (`--text-3`, ellipsis)
  · Decided (mono). Unsure verdicts carry a caution `.status` "Unsure" next to the role.
- Pager under the table: "1–50 of 312" and `‹` `›`.
- A changed verdict saves at once as today (`PUT /api/titles`) and confirms with a toast: "Moved to Software
  Engineer. 3 jobs changed." The row flashes once (F-M13).

### 10.4 Experience

- Line: "Show postings that ask for `[ 3 ]` to `[ 6 ]` years." Number fields 56 px wide, centred, tabular.
  Validation message below (5.2).
- "When a posting gives only a minimum, like "5+ years":" then a **radio list** of the three modes: each a row
  with radio, title (`--t-body-strong`) and one-line description (`--t-small --text-2`). The selected row has
  fill `--surface-3` and a 1 px `--border-strong` border; no accent glow.
- **One preview** under the list: label "With this choice" and five example chips `1+ yr`, `2+ yrs`, `3+ yrs`,
  `6+ yrs`, `9+ yrs`, each with a tick (good) or a strike icon (`--text-3`, chip at 60% opacity) for the
  selected mode. Then, after a divider, the always-true examples: "3 to 5 years" shown, "8 to 10 years" hidden,
  "No years stated" shown. The examples are computed by the existing `minimumShown` / `rangeShown`.

### 10.5 Job types

A grid of checkbox tiles (auto-fill, min 160 px, gap 8): each tile height 40, 1 px `--border-strong`, radius
`--r-md`, checkbox + name. Checked: fill `--surface-3`. Helper: "Jobs that do not state a type are always
shown." Caution banner when none is selected (existing text).

### 10.6 Visibility

Two rows, each: title (`--t-body-strong`), description (`--t-small --text-2`), switch at the right. A divider
between them. Below, an info banner with a lock icon: "Always hidden, and not switchable: security clearance
required; US citizens only; postings dated before the app's first look at that company."

### 10.7 Files

A definition table: name · path in `--t-mono` (ellipsis in the middle, full path in `title`) · icon button
"Copy path" (M18). Under "Company list": "`3,806` of `6,862` companies enabled · loaded 7 Dec, 11:47 pm", and,
when rows had problems, a caution `.status` "3 rows had problems" with the link "See Health".

### 10.8 Save bar

Same visual as the Feed's bulk bar (inverted, fixed bottom centre, M21). Text "3 unsaved changes" (M13),
"Discard" (quiet-on-ink), **"Save changes"** (on-ink primary; `Ctrl+S` also saves). Saving and errors per S-M6
and S-M7. Leaving with unsaved changes asks first, as today.

### 10.9 States

Loading: skeleton of the nav and two cards. Load error: empty state "Could not load settings." with the message
and "Try again".

---

## 11. Health

### 11.1 Layout

```
Health                                                                  [⟳ Run check now]
┌──────────────────────────────────────────────────────────────────────────────────────┐
│ ● Running normally     Last check finished 4:44 am and took 11.9 min. Next at 4:59 am.│  status row
└──────────────────────────────────────────────────────────────────────────────────────┘
┌ Companies ───┬ First look ──┬ Last check ──┬ In your feed ─┬ AI reading ───┐
│ 3,745 / 3,806│ 3,790 / 3,806│ 11.9 min     │ 24 jobs       │ 2 of 3 ok     │  KPI strip
│ ▬▬▬▬▬▬▬▬▬▭   │ ▬▬▬▬▬▬▬▬▬▬▭  │ ▬▬▬▬▬▬▬▭│    │ 9 new today   │ 1 job waiting │
│ 61 blocked › │              │ limit 13 min │ Open the feed›│               │
└──────────────┴──────────────┴──────────────┴───────────────┴───────────────┘
Checks, last 24 hours        ● Normal ● Hit the time limit ● Had errors      30 checks
┌ chart ───────────────────────────────────────────────────────────────────────────────┐
┌ runs table ──────────────────────────────────────────────────────────────────────────┐
┌ Sources (1fr) ───────────────────────────┐ ┌ AI models (1fr) ───────────────────────┐
Companies                                                          [🔍 Find a company]
Problems 61 | Working 3,745 | Not set up 3,056 | All 6,862
┌ table ───────────────────────────────────────────────────────────────────────────────┐
```

Page max-width `--content-max`. Section gap 32.

### 11.2 Parts

- **Page header.** Title "Health". At the right the secondary button "Run check now" (`i-refresh`); while a
  check runs it is disabled and reads "Checking…" with a spinner; the message span next to it keeps its role.
- **Status row.** One card, padding 16. A filled status chip (5.5) with the headline: good "Running normally",
  accent "First look in progress", caution "Needs attention", problem "Not running". Then the sentence in
  `--t-body --text-2`. When there are reasons, they list under it as lines with a caution icon each. No large
  icon, no glow.
- **KPI strip.** One card, five equal cells divided by 1 px `--border` (wraps to 3 + 2, then 2 per row, then 1,
  on narrower windows). Cell: label (`--t-caption --text-3`), number (`--t-kpi`, tabular; "of N" part in
  `--text-3` weight 400), one sub-line (`--t-small --text-2`), an optional 4 px bar, an optional link.
  - Companies: `working / enabled`; split bar good / problem / caution (working, blocked, needs review); link
    "61 blocked ›" switches the company tab to Problems and scrolls to it; sub-line "3,056 more not set up".
  - First look: `done / total`, progress bar; when finished: "Complete" with a good dot.
  - Last check: duration; bar of time used against the interval, with a 1 px marker at the 13-minute limit;
    bar is `--text` normally, `--caution` when the limit was hit.
  - In your feed: `24 jobs`; "9 new today"; link "Open the feed ›".
  - AI reading: `2 of 3 ok`; "1 job waiting"; or "Off" with the sub-line "Rules only".
- **Checks.** `.sec-head` with the legend inline (three `.status` dots: Normal `--text-3`, Hit the time limit
  caution, Had errors problem; plus "Running" accent only while one runs) and the count at the right.
  - Chart card, height 160. Bars: width fills the slot with a 2 px gap, max 14 px, radius 2 px at the top,
    flat fills (`--border-strong` for normal so the exceptions carry the colour, `--caution`, `--problem`,
    hatched `--accent` for running). Y axis: two grid lines (`--border`) with labels "0" and the interval; the
    limit as a dashed 1 px `--text-4` line labelled "13 min limit" at the right. X axis: first time at the left,
    "now" at the right, `--t-mono --text-3`. Hover: H-M3. The bar's `aria-label` carries the same text.
  - Runs table (5.10): Started · Took · Requests · Companies · New · Matches · Errors · Notes. A 6 px tone dot
    before the start time. Three rows, then the link "Show all 30" (M11). Notes wrap; numbers tabular.
- **Sources and AI models**, side by side at 1000 px and wider, stacked below.
  - Sources card: one row per system, height 32: name (160 px), total (tabular, right-aligned, 56 px), a
    split bar on a `--surface-3` track scaled to the largest system (`--text-3` working, `--problem` blocked,
    `--caution` needs review), and at the right, only when something is not working, "11 working · 9 blocked"
    in `--t-caption`.
  - AI models card: a table: Model (`--t-mono`) · State (filled status chip: Healthy, Cooling down until
    4:57 am, Unhealthy; the reason under it in `--t-caption --text-3`) · Calls today · Tokens today ·
    "Retest" (`.btn--sm`, H-M9). Above the table when AI is off: the info banner with the existing set-up
    text. Title note: "tried in this order".
- **Companies.** `.sec-head` with the search field at the right. Tabs (5.6) with counts: Problems, Working, Not
  set up, All. The registry warning as a caution banner with a disclosure "Show the first 20" (M11).
  Table (5.10), sticky head, sortable: Company (`--t-body-strong`) · Status (filled status chip) · Reason
  (`--text-2`, wraps to two lines) · System · Last OK (mono; "never" in `--text-3`) · Jobs · Matches. Footer:
  "Showing 100 of 3,745" and the secondary button "Show 100 more". Empty states use the existing sentences.

### 11.3 States

Loading: skeleton for the status row, five KPI cells, the chart block and eight table rows; sections fill in
independently as today. If the health request fails: a problem banner at the top with "Try again"; the last
good data stays on screen at 60% opacity.

---

## 12. Windows and toasts

All three windows are `<dialog class="dlg">`: fill `--surface`, radius `--r-xl`, `--e3`, width 560 (Export 640),
max-height `min(720px, 100vh - 48px)`. Structure: head (height 52, title `--t-section`, close icon button),
scrolling body (padding 20), foot (height 60, top border, actions right-aligned, status text left in
`--t-small --text-2`). Open and close: M9. `Esc` closes. Focus is trapped and returns to the trigger.

### 12.1 Export

- Title "Export 37 jobs" (the `ctx.what` wording stays in the sub-line: "the 37 ticked jobs" / "every job your
  filters show").
- Quick picks: two secondary buttons, "Links only" and "Everything, for Excel".
- **Fields**: checkbox tiles (as 10.5, min 150 px) in three columns. "Job description" has the helper "Fetched
  when you export; takes a moment".
- **Format**: full-width segmented control: CSV for Excel, Text, JSON.
- Foot: status text ("Fetching descriptions, 200 of 370…" with a progress bar above the foot), "Copy"
  (secondary, M18), **"Download"** (primary).

### 12.2 Send to Zytheq

- Title "Send 12 jobs to Zytheq".
- "Send to": a checkbox list of people (row height 36: checkbox, name, and at the right "has 4 of these
  already" in `--t-caption --text-3`). The link "Read the list again" in the list header. Loading: three
  skeleton rows. Empty and error texts as today, error as a problem banner.
- Checkbox "Send again the ones already sent" (shown as today).
- An info banner with the existing explanation sentences (one paragraph).
- Foot: status text, "Cancel", the primary button whose label states the action as today ("Send 12", "Choose
  who it is for", "Nothing new to send", "Too many at once"). The second confirmation above 200 jobs turns the
  button to `.btn--danger` style with "Press again to send all 230" for 5 seconds.
- Not set up: the body shows the three numbered set-up steps (existing text) in an info card; the foot has only
  "Close".

### 12.3 Outbox

- Title "Outbox". A problem banner when Zytheq is not answering (existing text).
- Three sections with counts: Failed (each row: job title, company, person, the reason in `--problem` on a
  second line), Waiting (reason or "Goes out by 4:20 pm at the latest"), Sent (latest 50: time in mono, title,
  person). Rows 40 px, dividers, section headers sticky inside the body.
- Foot: "Try the failed ones again" / "Try again now" (secondary), "Close".
- Empty: "Nothing has been sent yet. Tick jobs in the feed and press Send to Zytheq."

### 12.4 Toasts

Bottom right, 24 px from the edges, stacked upward with 8 px gaps, max three. Width 360. Fill `--text`, text
`--on-ink` (inverted like the bulk bar), radius `--r-lg`, `--e2`, padding 12 14. A 16 px icon in the kind's
colour (good, problem) on a dark-enough fill; message `--t-small`; optional action as an underlined text
button; a close `×`. Auto-dismiss 4 s (8 s with an action; problems stay until closed). Hovering pauses the
timer. Motion M10. When the bulk bar or save bar is showing, toasts sit 72 px higher.

---

## 13. Responsive behaviour

The product is a desktop tool; 1280 to 1920 px wide is the target. It must stay usable down to 360 px.

| Width | Feed | Others |
|---|---|---|
| ≥ 1440 | panel 264 open, all columns; peek panel pushes the list | two-column Job; Sources and AI side by side |
| 1100 – 1439 | panel open by default, collapsible; all columns while the list card is ≥ 1180 px wide | same |
| 860 – 1099 | panel becomes a left **drawer** (320 px, scrim, M-drawer) opened from the toolbar button, which now shows the label "Filters" and the counter | Job side column moves under the main column; Settings nav becomes a top tab row |
| < 860 | toolbar wraps to two lines (search full width first); rows become cards (below) | KPI strip 2 per row; tables scroll sideways inside their card |
| < 560 | bulk bar and save bar span the width at the bottom, 12 px margins; dialogs are full-screen sheets rising from the bottom | KPI strip 1 per row |

Feed columns drop by the **list card's own width** (`container-type: inline-size` on the card, `@container`
rules), because the panel can be open or closed:

| Card width | Change |
|---|---|
| < 1180 | drop Role; the role dot + short name move to the start of line 2 |
| < 1020 | drop Type; it joins Workplace as `Remote · Full-time` |
| < 900 | drop Sent to; a sent row shows a good dot after the title with a tooltip |
| < 760 | card rows: checkbox and title on line 1; company · location on line 2; line 3 is a wrap of Workplace · Type · Experience · eligibility statuses; Seen at the top right |

---

## 14. Accessibility

- Text contrast at least 4.5:1 (`--text-3` is the lightest text allowed for information). UI boundaries and
  icons at least 3:1 against their background where they are the only cue (`--border-strong` for inputs).
- Colour is never the only signal: every status dot sits next to a word; NEW has sr text; chart bars have
  labels.
- Every interactive target is at least 28×28 px on desktop and 40×40 px under 860 px.
- Keyboard: everything reachable by Tab in visual order; existing shortcuts kept; new: `[` toggles the filter
  panel. Popovers and dialogs trap and restore focus. Accordion headers are `<button aria-expanded>`.
- The existing live regions stay (`status-live`, result count, dock count, `settings-live`). The active-filter
  row is a `role="group"` labelled "Active filters"; removing a chip moves focus to the next chip, or to the
  panel toggle when none remain.
- Sticky headers: `scroll-padding-top` on `html` equals app bar + toolbar + column heads so focused rows are
  never hidden.
- Reduced motion: 6.5. No information is conveyed by motion alone.
- Forced colours (Windows high contrast): borders use `currentColor`-safe values; status dots get
  `forced-color-adjust: none` only with a text label next to them.

---

## 15. Wording changes

Only display strings change; keys, ids and stored values do not.

| Where | Now | Becomes |
|---|---|---|
| Feed filter, row column, Job summary, export field | Arrangement | Workplace |
| Feed filter | Group | Company list |
| Feed filter, Job record, Health table | Source system / Source | Applicant system / System |
| Feed filter | Visa and flags | Eligibility |
| Feed filter | Zytheq | Sent status |
| Feed toolbar | Zytheq (button) | Outbox |
| Feed toolbar | Mark all seen | Mark all as seen |
| Feed | Reset filters | Clear all |
| Feed row column | Visa | Eligibility |
| Feed row column | Exp | Experience |
| Level option | No level in the title | Level not stated |
| Job | Why you are seeing this / Why this is not in your feed | Screening (with the outcome status) |
| Job | What the posting says | Evidence |
| Job | caught 23 min later | seen 23 min later |
| Health | Run a check now | Run check now |
| Feed loading headline | Reading the wire | (removed with the hero) |

Tone rules for any new string: sentence case; plain verbs; say what happens, not how; numbers with thousands
separators; times as the app already formats them.

---

## 16. Inventory: nothing gets lost

Every control and piece of information on screen today, and where it is afterwards.

### Feed

| Today | After |
|---|---|
| Hero date | removed (the day headers and the system clock cover it) |
| Hero headline and subline | page header sentence (7.2) |
| Hero countdown ring, "last one … took …" | status pill ring and status popover (7.1) |
| Filters button (narrow windows) | filter-panel toggle, all widths (8.3) |
| Search | toolbar, zone 1 |
| Job count | toolbar, zone 3 |
| All / New | toolbar, zone 2 |
| Mark all seen (toolbar) | toolbar, zone 2, "Mark all as seen" |
| Mark all seen (on the rule) | removed |
| Select button | removed; checkboxes always available (8.7) |
| Export | toolbar, zone 3; also in the bulk bar |
| Zytheq button with badge | "Outbox" with badge, toolbar zone 3 |
| Density switch | toolbar, zone 3, icon segmented control |
| Role chips | role row (8.5) |
| Location (search, list, show more) | panel → Job → Location |
| Arrangement | panel → Job → Workplace |
| Posted within | panel → Job → Posted within |
| Level + hint | panel → Job → Level |
| Experience (from, to, include unstated) | panel → Job → Experience |
| Group | panel → Company → Company list |
| Company (search, list, show more) | panel → Company → Company |
| Job type (with dynamic extras) | panel → Job → Job type |
| Source system + hint | panel → Company → Applicant system |
| Zytheq filter | panel → Workflow → Sent status |
| Visa and flags (two ticks) | panel → Eligibility |
| Reset filters | "Clear all" in the panel header and the active-filter row |
| Section "filter on" dots | bold section title + summary + active-filter chips |
| Key hints | line under the list card |
| Column heads | kept, sentence case, with the select-all checkbox |
| Day headings | kept, with a count |
| Row: time gutter | Seen column |
| Row: monogram | removed |
| Row: tick box | checkbox column |
| Row: title (link to posting) | title links to the detail; posting has the `↗` action and `Enter` |
| Row: NEW chip | accent dot + row edge |
| Row: AI reading chip | violet spinner with tooltip |
| Row: role tag | Role column |
| Row: company, location, +N | line 2 |
| Row: group chips | first list name + `+N` on line 2 |
| Row: US persons only, Clearance preferred | Eligibility column |
| Row: Role unsure | `?` in the Role column |
| Row: Remote, country not stated | folded into the location text |
| Row: Delayed source | clock icon in the Seen column |
| Row: Zytheq chip | Sent to column |
| Row: arrangement, type, experience, visa cells | Workplace, Type, Experience, Eligibility columns |
| Row: chevron to details | removed (row click and `d`) |
| "N new above" rule | kept, without the button |
| Show more button | kept |
| "N new jobs" pill | kept, restyled |
| Dock: count, Select all, Clear / Done, Export, Send | bulk bar (8.7); "Done" no longer exists |
| States: first look, none yet, no new, no match, skeleton, error, offline | 8.8 |

### Job

| Today | After |
|---|---|
| Back to feed, Previous, Next | top row, with "n of N" |
| Monogram, role, company, group chip, location | header card |
| Title | header card `h1`, 24 px |
| NEW, posted, caught | header meta line |
| Open the posting, Copy link, Send to Zytheq, who it was sent for | header actions; "Sent to" in the side column |
| Banners (closed, US persons only, not read yet) | kept, under the header |
| Four fact cards | Summary strip |
| Why you are seeing this (all lines) | Screening: exceptions first, passed lines in a disclosure |
| What the posting says | Evidence |
| Locations + "Judged as" | side column |
| Record disclosure | side column, always open |
| Key hint | under the grid |

### Settings

| Today | After |
|---|---|
| Section list | sticky nav with unsaved dots |
| Roles: five stacked blocks, include and exclude chips, inputs, counts, condition notes, errors | role tabs + two-column editor (10.2) |
| AI titles: search, role filter, 50 per page, overrule control, waiting count | 10.3 |
| Experience: range, three modes with examples, "always" line | 10.4 |
| Job types chips + note + warning | checkbox tiles (10.5) |
| Visibility: two switches + always-hidden note | 10.6 |
| Files: three paths with copy, company file note, "See Health" | 10.7 |
| Save bar, leave warning, field errors | 10.8 |

### Health

| Today | After |
|---|---|
| Run a check now + message | page header button + message |
| Verdict icon, headline, sentence, reasons | status row |
| Tiles: Companies, First look, Last check, In your feed, AI reading | KPI strip |
| Checks chart, legend, limit line | kept, flat, legend in the header |
| Runs table, "Show all" | kept |
| Sources bars with "working · blocked" | kept, beside AI models |
| AI models table, Retest, AI-off note | kept |
| Companies: search, four tabs with counts, registry warning, sortable table, show 100 more, count, empty states | kept |

---

## 17. Build order

One phase per commit (or several small commits), in this order, so the app is coherent after each. No testing
is part of this work: the owner tests it himself. After every phase: read the changed code paths once more;
update `README.md` if something the owner sees or sets changed; hand over the screenshots listed in 17.1. The
"Done when" column is what the owner should be able to see in those screenshots, not a test to run.

### 17.1 Screenshots to hand over

After each phase the builder gives the owner screenshots of every page that phase changed. They are how he
reviews the work, so they come with the phase, not at the end.

- **Format.** PNG, the whole page (full height), at 1440 px wide. Add one at 390 px wide for each page.
- **Both themes.** Every shot in light and in dark.
- **Density.** The Feed in comfortable and in compact.
- **Names.** `phase-2_feed_dark_1440.png`, `phase-2_feed_light_390.png` and so on, in one folder per phase.
- **Data.** Invented people and invented candidate names only. No real candidate details, no keys, no file
  paths from the owner's computer in any shot.
- **Before and after.** For each page, put the new shot next to the matching old one from the five screenshots
  the owner already has.

| Phase | Shots |
|---|---|
| 0 Tokens | all four pages, light and dark |
| 1 Shell | app bar on each page; status popover open; theme menu open |
| 2 Feed | default; filter panel collapsed; three filters on with the chip row; two rows ticked with the bulk bar; New view; each empty state in 8.8; compact; 390 px with the filter drawer open |
| 3 Job | a shown job; a job not in the feed; "7 checks passed" open; scrolled with the compact header stuck; 390 px |
| 4 Settings | Roles with one role tab open; AI titles; Experience with each of the three modes picked; save bar showing; a field error |
| 5 Health | running normally; needs attention with reasons; a check running; Companies on the Problems tab |
| 6 Windows | Export; Send to Zytheq with people listed; Send when not set up; Outbox with failed, waiting and sent; a toast |
| 7 Peek | the Feed with the peek panel open at 1440 and at 1280 |

Motion does not show in a still. For phase 6, add a short screen recording of: a filter change, a row being
ticked and the bulk bar arriving, a window opening, and a theme change.

Taking a screenshot means opening the pages in a browser. The project's earlier rule was that the builder never
starts the app. The owner has now asked for screenshots, so the builder opens the app for that one purpose and
does nothing else with it.

| Phase | Files | Work | Done when |
|---|---|---|---|
| **0. Tokens and base** | `style.css` | Replace the token blocks (4.1 to 4.6, 6.2). Add the alias block (4.7). Delete `body::before`, `body::after`, `.spot` effects, gradients, `backdrop-filter`, serif `@font-face` use. Restyle base components per Part 5: `.btn`, inputs, `.seg`, `.switch`, checkbox, `.chip`, `.badge`, `.tabs`, `.table`, `.card`, `.banner`, `.empty`, `.progress`, skeletons, `.dlg`, toasts, `.kbd`. Add `.status`, `.sec-head`, `[data-tip]`, `.menu` / `.pop`, spinner. Add the reduced-motion block (6.5) and `@view-transition`. | All four pages render in the new look with their old layout. No gradient, glow or serif remains (`grep -n "grad\|glow\|serif\|backdrop" *.css` returns nothing in use). |
| **1. Shell** | the header block in `index.html`, `job.html`, `settings.html`, `health.html`; `common.js` (status painter, popover helper, theme menu, `JobsApp.popover`, `JobsApp.reducedMotion`, sliding indicator helper `JobsApp.slide(container)`); `theme.js` (default `system`); `icons.svg` (new icons) | 7.1, 7.2. Status popover. Theme menu. Nav underline with M7 and M15. Counter roll M13 on the NEW badge. | Header identical on four pages; status text unchanged; theme persists; Health dot hidden when `ok`. |
| **2. Feed** | `index.html` (remove the rail head "Done" button on wide; keep ids), `feed.css` (rewrite), `feed.js` (`buildBar`, `buildRail`, `section`, new `summaryOf`, new `buildActiveRow` / `updateActiveRow`, `makeRow`, `makeDay`, `makeRule`, `buildDock` / `updateDock`, remove `buildHero` / `paintHero` / `tickHero` and write the page-header sentence instead, remove `togglePicking` and `feed.picking`, add `[` key), `zytheq.js` (`Z.status`), `common.js` (`chips.flags` split into `eligibility(row)` and the rest) | 8.1 to 8.8 and Feed motion F-M1 to F-M15. | Every row of the Feed inventory (Part 16) is accounted for; stored filters load unchanged; the keyboard map works; selection, export and send work from the bulk bar. |
| **3. Job** | `job.css` (rewrite), `job.js` (`navBar`, `headBlock`, `factCards` → summary strip, `whySection` → screening, `sayingsSection` → evidence, `locationsSection`, `recordSection`, sticky compact header) | Part 9 and J-M1 to J-M6. | Job inventory accounted for; Back, Previous, Next and keys work. |
| **4. Settings** | `settings.css` (rewrite), `settings.js` (`buildRole` → tabs + editor, `buildExperience`, `buildTypes`, `buildVisibility`, `buildTitles`, `setupScrollSpy`, save bar) | Part 10 and S-M1 to S-M8. | Settings inventory accounted for; the saved payload is byte-for-byte what it was for the same choices. |
| **5. Health** | `health.html` (page head, section heads), `health.css` (rewrite), `health.js` (`renderVerdict`, `renderTiles`, `strip`, `runsTable`, `renderSources`, `renderAI`, company table) | Part 11 and H-M1 to H-M9. | Health inventory accounted for; the 30-second refresh never resets tab, search, scroll or focus, and never replays entrance animation. |
| **6. Windows and polish** | `export.js`, `zytheq.js`, `style.css` | Part 12. Remove the alias block (4.7) and any old token names left. Motion pass against the catalogue. Check both themes and both densities on each page. | No reference to an alias token remains. |
| **7. Peek panel (optional)** | `job.js` → shared `JobsJob.render`, `feed.js`, `feed.css` | 8.9. | Row click opens the panel; `j` / `k` update it; "Open full page" works. |

Things to delete along the way: `app.js` (an empty leftover loaded by nothing), `.hero*`, `.ring*`,
`.monogram` hue rules (keep a neutral monogram for the Job header), `@keyframes h-breathe`, `feed-spin`, the
`--tile-*` tokens, `docs/UI_PLAN.md`'s colour section is already out of date and should be replaced by a link
to this file.

---

## 18. Decisions the owner may want to overrule

These were judgement calls. Each has a one-line way back.

1. **The "night desk" look is retired.** The project's earlier rule said new screens must use it; this request
   asks for a professional product look for buyers, so this plan replaces it. To keep some warmth, the ember
   accent and the fonts stay.
2. **Default theme follows the operating system** instead of dark. Way back: leave `theme.js` as it is.
3. **Clicking a job title opens the detail, not the company's posting.** `Enter` and the `↗` button still open
   the posting. Way back: keep `extLink` on the title in `makeRow`.
4. **Primary buttons are ink, not ember.** Ember is kept for "new or live" only. Way back: set
   `.btn--primary` fill to `--accent`.
5. **Company monograms leave the list.** Way back: keep `J.monogram()` in `makeRow` with a neutral fill.
6. **"Zytheq" is called "Outbox" and "Sent status" in two places** so the Feed reads well to someone who has
   not met Zytheq yet; "Send to Zytheq" keeps the name.
7. **The product is still called "Jobs"** and has no logo beyond the ring mark. A name and mark for the launch
   are outside this plan.
8. **The peek panel is last and optional.** It is the one piece that restructures a script (`job.js`).
