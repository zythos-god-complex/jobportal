# sp500.csv, forbes_cloud100.csv, forbes_ai50.csv, deloitte_fast500.csv

Retrieved: 2026-12-08. Groups: `sp500`, `cloud100`, `ai50`, `fast500`. All four use the same columns as the
other list files: `name,website,source_url,rank_or_note,extra`.

## Sources actually read
| File | Source | Rows | Website filled |
|---|---|---:|---:|
| `sp500.csv` | Wikipedia, "List of S&P 500 companies" (one request). Companies with two share classes (Alphabet, Fox, News Corp) are one row. | 500 | 199 |
| `forbes_cloud100.csv` | Forbes Cloud 100, **2025 edition**: the 2026 edition was not available from Forbes' public list data on this day. | 100 | 55 |
| `forbes_ai50.csv` | Forbes AI 50, 2026 edition. | 50 | 0 |
| `deloitte_fast500.csv` | Deloitte Technology Fast 500, **2025 rankings PDF** (the edition linked from Deloitte's winners page on this day). North America, so it includes Canadian companies. | 500 | 0 |

Websites for the S&P 500: only for the 199 companies that were not already in the registry by name. They come
from each company's own Wikipedia page (the "Website" row of the infobox; one page a second, 199 requests,
193 found). Six pages could not be read (two addresses with accented characters, three "too many requests"
answers, one missing page); for those the official site was typed in by hand: Brown-Forman, Corpay, Estée Lauder
Companies, Insulet, Norwegian Cruise Line Holdings, Robinhood Markets. Forbes gives a website for 55 of the
Cloud 100 and none for the AI 50; Deloitte gives none.

Eleven rows of the Deloitte PDF wrap over several lines in the text version; those names were re-joined by hand
(ranks 33, 54, 80, 88, 94, 301, 424, 431, 458, 482, 483).

## Not included
- **Inc. 5000.** inc.com answers automated requests with a CAPTCHA wall. Not worked around (the project's rule).
- **Russell 1000.** The S&P 500 was used instead. Wikipedia does not list the Russell 1000 members, and the
  fund-holdings download that would list them returned a web page instead of the file.

## How they are used
`tools/build_registry.py` merges these into the company list like the earlier lists (website domain first, then
name). A company that was already there only gains the new list tag. New companies with a website go through the
normal source detection. New companies without a website cannot be detected; they get a source only if the
public board directory has a board under the same name (see `README_boards.md`).

No test or validation of the product was run.
