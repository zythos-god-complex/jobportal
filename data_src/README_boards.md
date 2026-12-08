# boards_community.csv, boards_excluded.csv

Job boards on Greenhouse, Ashby and Lever whose identifier is known directly, so no detection is needed.
Group: `community` (shown as "Board directory" in the dashboard).

## Where they come from
- **StoreSignal, "ATS job boards directory"**, https://github.com/storesignalhq/ats-job-boards
  (`boards.csv`, verified by its authors on 2026-12-04). Licence: **CC BY 4.0**. This file is derived from it;
  the credit above is the attribution the licence asks for.
- **gilmetdinov/ats-job-boards**, https://github.com/gilmetdinov/ats-job-boards (`data/all.csv`). Licence: MIT.

Only the Greenhouse, Ashby and Lever rows were used (the directories also list nine other systems).

## What was checked (once, on 2026-12-08)
Every listed board that was not already in `config/companies.csv` and had at least 3 listed jobs was read once
through its public job-board endpoint, at the pace the app itself uses (Greenhouse 3 a second at most, Ashby 2,
Lever 1) with the app's honest User-Agent. Recorded per board: is it alive, how many open jobs, how many in the
US, how many with a title near the five roles (software, AI/ML, product, business analyst, security).

## What was kept
A board is in `boards_community.csv` when it had at least one US job with a matching title, or at least three
matching titles anywhere plus at least one US job. One board per company name (the one with the most matching
US jobs). The file is sorted with the most matching US jobs first.

Columns: `name, ats_type, ats_id, board_url, open_jobs, us_jobs, matching_us_jobs, enabled, attach_by_name, note`.
The three job counts are a snapshot from the check, not live numbers. `attach_by_name` = `no` marks a board
whose id does not look like its name (a Greenhouse board called "Maven" with the id `mavensecuritiesholdingltd`):
such a board is never attached to a same-named company of the lists, it gets a row of its own.

Numbers from the check: 7,893 boards read (Greenhouse 4,648, Ashby 2,912, Lever 333), 7,691 alive, none refused.
Kept: 3,453 (Greenhouse 1,660, Ashby 1,676, Lever 117), together about 19,000 US jobs with a matching title on
that day. Applied to `config/companies.csv`: 2,813 new companies, 364 list companies that had no source got
their board, 268 boards were already there, 8 skipped because the company is already watched elsewhere.

## What was left out, and why
`boards_excluded.csv` lists boards that had US jobs but are not a company's own career site, with the reason:
job aggregators, staffing and recruiting firms, freelance and talent marketplaces, investor talent boards that
list portfolio companies' jobs, and demo, test or internal-only boards. (The project's rule: jobs come only from
a company's own career site, never from a job board or staffing site.) The name-based part of this filter is
simple; if you spot a staffing firm that slipped through, set its `enabled` to `no` in `config/companies.csv`.

## Names
Greenhouse reports the company name. Ashby and Lever do not, so those names are built from the board id
(`hinge-health` becomes "Hinge Health"). Where the id matches a company already in the lists, that company's
spelling is used. Some names will look a little off ("Lyrahealth"); rename them in `config/companies.csv` if
it bothers you, the id is what matters.

## How they get into config/companies.csv
`tools/add_boards.py` (also run at the end of `tools/build_registry.py`): a board already in the file is left
alone; a company of the same name that had no source gets the board and keeps its list tags; a company already
watched through another source is left alone; everything else becomes a new row in the group `community`.

No test or validation of the product was run.
