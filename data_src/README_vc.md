# VC portfolios: Sequoia Capital and a16z (vc_sequoia*.csv, vc_a16z*.csv)

Retrieved: 2026-12-07. Honest User-Agent `JobPortalLocal/1.0 (personal single-user job reader)`, no login, no workarounds.
robots.txt: sequoiacap.com allows all; a16z.com has an empty Disallow (all open).

## Sequoia
- Listing https://sequoiacap.com/our-companies is a Framer page that only server-renders ~21 spotlight cards. The public sitemap https://sequoiacap.com/sitemap.xml lists 439 `/companies/<slug>` pages (plus the listing itself). I fetched each one once (about 1 request/second, 439 GETs, 6 transient failures retried once) and read: name (page title), website (the company's own link shown on the page), sector tags, Founded / Partnered / IPO / Acquired / Arc years.
- Obtained: 439 company-slug pages -> 394 rows in vc_sequoia.csv, 43 rows in vc_sequoia_excluded.csv (page shows "Acquired YYYY"), 2 non-company article pages skipped (the-sequoia-fund-..., universal-laws-of-physics-...). 439 - 2 = 437 = 394 + 43.
- website: taken from the domain text printed on each company page (bare https://host only; empty if the page showed a path). All 437 rows have one.
- rank_or_note: "Partnered YYYY; IPO YYYY; Acquired YYYY; Arc YYYY" as shown (Arc = Sequoia's seed program). extra: founded=, sector= (pipe-separated), status=private|public (IPO)|acquired. 60 rows in the main file are marked IPO (public).
- No page showed "Shut down"; the excluded file therefore holds acquisitions only. 8 acquired companies also show an IPO year.
- Expected vs obtained: no published total count exists; the sitemap count (439 pages) is the reference. Gaps: companies not in the sitemap or not shown on the website (Sequoia does not list everything, e.g. undisclosed investments); the sitemap could lag the live site. Pace (pace.group) and Pace (withpace.com) are two different companies and both kept. Keen Technologies has no milestones on its page (note says no partnered year).

## a16z
- Source: https://a16z.com/investment-list/ (a16z.com/investments redirects/serves the same "Investment List" page). One GET. The page is a single alphabetical server-rendered list of names (no pagination, no links, no status or dates).
- Obtained: 1466 list items, 1 exact duplicate ("Cantina" listed twice) -> 1465 rows in vc_a16z.csv.
- website is EMPTY for every row: the source gives names only and I did not guess domains. rank_or_note is a constant "a16z investment list (status not given)"; extra is empty.
- vc_a16z_excluded.csv is header only: the list carries no Acquired/Shut down marks, so no row could be excluded from the source. Many entries are old (e.g. Aradigm, Bitcasa, Clinkle, AeroFS) and are likely acquired or defunct; downstream consumers must not assume these are active, and they are not verified.
- Not covered by the source: investments a16z has not been permitted to disclose, unannounced public digital-asset positions, and accelerator (speedrun) companies, which a16z lists on a separate page. Entries are also not guaranteed to be companies hiring; non-company items (funds, e.g. "A Capital", "AMP Fund", "BlockTower Capital") are included as listed.

## Not done
No testing performed, per owner instruction. Wikidata/Wikipedia lookups for a16z websites were not attempted.
