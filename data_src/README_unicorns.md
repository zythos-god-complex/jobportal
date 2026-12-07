# Unicorns data (unicorns.csv, unicorns_excluded.csv)

Retrieved: 2026-12-07 (one HTTP GET of the page below, honest User-Agent `JobPortalLocal/1.0 (personal single-user job reader)`).

## Sources
- Used: Wikipedia, "List of unicorn startup companies" (https://en.wikipedia.org/wiki/List_of_unicorn_startup_companies), tables "List" (current) and "Former unicorns". Parsed programmatically from the page HTML; nothing was typed in by hand.
- CB Insights tracker (https://www.cbinsights.com/research-unicorn-companies): HTTP 403 for this client. Not used and not worked around.
- Crunchbase / Dealroom / Forbes / Inc: not fetched (time/politeness; no second source cross-check was done).
- Note: an early request to the raw-wikitext URL under /w/ was made once before I noticed robots.txt disallows /w/; its output was discarded and not used. All data comes from the /wiki/ page.

## Counts
- unicorns.csv: 646 companies (647 table rows; Zipline appeared twice and was merged, earlier 7.6B entry kept in extra).
  - HQ country exactly "United States": 238; any US involvement in a multi-country value: 280.
  - 2 rows with empty hq_country (source blank): Gong, Wabi.
- unicorns_excluded.csv: 210 former unicorns (211 rows minus one duplicate name). Exit reasons in extra (IPO 129, Acquired 48+, SPAC merger 12, Direct listing 4, Defunct 3, etc.). SpaceX and Anthropic are listed there as IPO exits per the source.
- Expected vs obtained: PLAN expects about 1,400 worldwide / about 800 US. The same Wikipedia page's History table says 1,334 (CB Insights, Nov 2025) and its Countries table says US 1126, but its company list only has 646 rows. So obtained is under half of the expected total; US-only is 238-280 vs about 800 expected.

## Column notes
- website: EMPTY for all rows. The source page gives no company URLs and no Wikidata/company-page lookups were done (hundreds of requests); domains were not guessed. The merge must fill websites from other sources.
- rank_or_note: "valuation $<N>B; as of <month year>". Values like 1+ or 5+ are kept as given.
- extra: hq_country (multi-country values joined with `|`, e.g. `United States|Israel`), valuation_usd_b, sector, valuation_date. Excluded file also has exit_reason, exit_date, exit_valuation_usd_b.

## Known gaps / source quirks
- Wikipedia list is far from complete vs CB Insights (see above); a CB Insights or Crunchbase export would be needed to close it.
- Valuation dates and values are as written on Wikipedia and not independently verified; some entries are stale.
- Some country strings in the source are irregular ("United States (formerly Finland)", "Lithuania, Belarus"); normalised by splitting on / , and "and".
- Some "former" rows have odd data (e.g. Nowports exit date missing, CoreWeave with blank reason, MuleSoft "IPO, Acquired"); kept as given.
- Companies may have IPO'd/been acquired after the page edit and still sit in the current list.
- No testing of the product was done, per owner's instruction.
