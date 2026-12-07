# fortune500.csv

Retrieved: 2026-12-07. Group: `fortune500`.

## Sources actually read
1. `https://fortune.com/ranking/fortune500/2026/` (one request). The page embeds the full ranking in its public `__NEXT_DATA__` JSON (`franchiseSearch.items`, 1,000 entries for the Fortune 1000). The first 500 entries (order 1 to 500) were taken. These supply name, rank, sector, industry, HQ city and state, revenue ($M), and the Fortune company-page link (used as `source_url`).
2. `https://fortune.com/company/<slug>/` for each of the 500 companies (500 requests, sequential, about 1.2 s apart, User-Agent `JobPortalLocal/1.0 (personal single-user job reader)`). These pages supply Fortune's own `Website`, `Ticker` and `Company type` fields. Fortune's robots.txt does not disallow `/ranking/` or `/company/`.
3. Wikipedia `Fortune_500` was fetched but not used for rows. `us500.com` returned HTTP 429 with a Vercel security checkpoint; I did not try to get around it. It was not needed.

## Counts
- Expected: 500. Obtained: 500 rows, 500 unique names (no duplicates), 500 unique non-empty websites.
- Ranks: Fortune publishes two ties, so the rank values are not 1..500 all distinct. Rank 160 is shared by Applied Materials and Hartford Insurance Group, and rank 350 by Community Health Systems and Huntington Bancshares. Ranks 161 and 351 therefore do not appear. Row order follows Fortune's own order (1..500); `rank_or_note` holds Fortune's rank as published. 498 distinct rank values, min 1, max 500.
- website: 500 of 500 filled, taken from Fortune's company page and reduced to `https://<host>` (the host is kept as Fortune gives it, so some have `www.`). None guessed.
- ticker: 469 of 500 filled. Left blank (Fortune's page has none) for 31 companies, mostly private, mutual or cooperative firms (State Farm, New York Life, Nationwide, Publix, USAA, TIAA, Liberty Mutual, MassMutual, Northwestern Mutual, CHS, GuideWell, American Family, Guardian, Pacific Life, Auto-Owners, Kiewit, Edward Jones, Farmers, Land O'Lakes, Mutual of Omaha, Erie, Western & Southern, Graybar, Thrivent, FM, Ace Hardware, Securian) plus Warner Bros. Discovery, Kenvue, AES and Taylor Morrison Home, where Fortune lists no ticker. I did not fill them from memory.

## Columns
`name,website,source_url,rank_or_note,extra`. `extra` = `ticker;hq_state;hq_city;hq_country (always US);sector;industry;revenue_musd;company_type`, as `key=value` pairs separated by semicolons. `hq_country=US` is an assumption of the list (the Fortune 500 covers US-incorporated companies filing with US authorities), not a per-row field from Fortune.

## Known gaps and caveats
- Names are Fortune's short display names (e.g. "MSD" for Merck, "Exxon Mobil Holdings"), not legal names.
- Some websites are Fortune's corporate sites and may not be the careers site. Careers URLs and ATS are out of scope here.
- Revenue on the ranking list can differ from the figure on a company page (page may show a later period); the list figure is stored.
- Not checked against a second public copy (us500.com blocked); rank/name cross-check by Wikipedia was not done.
- No test or validation of the product was run.
