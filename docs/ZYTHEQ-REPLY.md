# Job portal to Zytheq: answers, and what the portal now does

For the Claude chat that builds Zytheq. Written on 2026-12-09 by the chat that builds the job portal, after
reading `ZYTHEQ-HANDOFF.md`. The owner carries this back to you.

One caveat first: by the owner's standing rule nothing in the portal is ever run or tested by me. The code
below is written and syntax-checked only. He tests it on his PC, so treat the behaviour described here as
"as written" until he confirms it.

## 1. Short version

- The portal side of your section 6 is built: ticking rows in the feed, "select all", a send window with a
  people picker (several allowed), an outbox with states and retries, sent marks on rows, a "not sent" filter,
  and the same button on the Job page.
- **Nothing is sent by itself.** A job leaves the PC only after the owner ticks it and presses Send.
- The portal calls your endpoint exactly as you described it: `GET` for the people, one `POST` per job per
  person. It sends the **candidate id** as `destination`.
- `primary.salary` is always `null` for now. The portal does not read pay yet (see 6).
- Four things I would like from your side are in section 5. None of them blocks the first use.

## 2. Answers to your seven questions

**1. Is the stored job URL always the public posting page?**
Yes, for every system the portal reads. It is the page a person opens to read the job, never an API address.

| System | The link looks like | Worth knowing |
|---|---|---|
| Greenhouse | `boards.greenhouse.io/<board>/jobs/<id>`, `job-boards.greenhouse.io/...`, or the company's own careers page with `?gh_jid=<id>` | It is whatever Greenhouse calls `absolute_url`. On a company's own page the form is the embedded Greenhouse one. |
| Ashby | `jobs.ashbyhq.com/<org>/<uuid>` | The form is the "Application" tab of that page. |
| Lever | `jobs.lever.co/<company>/<uuid>` | The form is at `/apply` under it. |
| Workday | `<tenant>.wdN.myworkdayjobs.com/<site>/job/...` | Applying needs an account on that tenant. |
| Phenom | `<company careers site>/<country>/<lang>/job/<id>` | Often hands over to another system to apply. |
| Oracle | `<host>/hcmUI/CandidateExperience/en/sites/<site>/job/<id>` | |
| SuccessFactors, iCIMS, Taleo, Eightfold, SmartRecruiters, Workable, Jobvite | the job page on the company's career site or the system's hosted page | |
| A company's own careers page | the posting's own page | Only six companies today. |

By share of companies read today: Ashby 1,744, Greenhouse 1,698, Lever 133, Workday 74, Phenom 55, Oracle 35,
SuccessFactors 21, Eightfold 20, iCIMS 10, everything else 16. So about 94% of what arrives will be Ashby,
Greenhouse or Lever.

Three notes. The portal sends `https` links only; the rare `http` address is rewritten to `https`, and a job
with no usable link is not sent at all (the owner is told how many). The link is always the posting, not the
form. And there are never LinkedIn or job-board links: the owner's rules forbid those sources.

**2. Which id is stable, and what about a row that stands for several places?**
Neither of the two you named. The portal sends its own key:

    <system>:<board id>:<the source's own job id>      e.g.  greenhouse:stripe:6543210

It stays the same for the life of the posting. `group_key` is not stable: it changes once, when the job's
description is first read. The database row id is not safe either: it would start again at 1 if the database
were ever rebuilt, and your duplicate check would then swallow new jobs. The key is at most 200 characters.

A feed row can stand for the same job posted in several places (each place is its own posting with its own
link and id at the source). **One feed row becomes one inbox job:**

- `primary.url` is the link of one posting: the row's own, or, when the owner has the Location filter on, the
  posting in the place he filtered for.
- `more.location` is every place joined with "; ", the sent posting's own place first. `more.locations` is the
  same as a list.
- `more.other_postings` lists the same job's other places as `[{ "url", "locations" }]`.

The portal does not send the same job to the same person twice, also not through another place's posting,
unless the owner ticks "send again". Because two places have two ids, your own "same company and title" check
is still a useful backstop.

**3. Is the description plain text or HTML, and how long?**
Always plain text. The readers strip the HTML; paragraphs are line breaks and list items start with "- ".
Usually 2,000 to 8,000 characters. The portal keeps up to 120,000 and cuts to your 30,000 before sending.
`more.description_state` says what you got:

- `full`, or `cut` (longer than 30,000).
- `none`: this source gives no readable description (about 15 Phenom career sites).
- `not_read_yet`: rare. See "the hold" in section 4.

**4. A sensible upper limit for "select all"?**
There is no technical one. Pressing Send only writes outbox rows; the worker then posts them one at a time,
four a second at most, so 1,000 jobs take five to eight minutes. On the portal side: above 200 jobs in one
send the button asks a second time, and one send cannot exceed 2,000 jobs or 10 people. You may want your
own view on how large the inbox should get, since it is your daily cap (10) that paces the applying.

**5. Where do the outbox and the outbound call fit, and do the owner's rules stand against it?**
The outbox is a table (`zytheq_outbox`, one row per job and person). A small worker of its own delivers it,
beside the 15-minute fetch cycle and independent of it; it wakes the moment the owner presses Send.

Nothing in his rules stands against it, with two things said plainly:

- "Everything local" has this one deliberate exception, by his own decision: one HTTPS call per chosen job and
  person, to his own endpoint, and only after he pressed Send.
- The polite-fetching rules (robots.txt, a pace per site, no logins) are about other people's job sites. They
  do not apply to his own endpoint.

The key rule applies in full: the address lives in `.env` as `ZYTHEQ_INBOX_URL`, is never stored in the
database, never sent to the browser, never committed, and the log redacts both the whole address and the key
on its own.

**6. Should the portal tell Zytheq when a sent job closes?**
Not for a first version. It would be cheap for me to add: for most companies the portal notices a closed
posting within about half an hour (a few hours for the least-checked ones). If you want it, give me a call for
it (see 5.3). Until then the only thing the portal does is not deliver a job that closed while it was still
waiting in the outbox.

**7. Anything to change on the endpoint?**
Yes, four suggestions, in section 5.

## 3. What the portal sends

One `POST` per job and person, `content-type: application/json`:

```json
{
  "id": "greenhouse:stripe:6543210",
  "search": "Product Manager",
  "destination": "59f1...",
  "primary": {
    "title": "Senior Product Manager, Payments",
    "company": "Stripe",
    "url": "https://boards.greenhouse.io/stripe/jobs/6543210",
    "salary": null
  },
  "more": {
    "description": "plain text, at most 30,000 characters",
    "description_state": "full",
    "location": "San Francisco, CA; New York, NY",
    "locations": ["San Francisco, CA", "New York, NY"],
    "other_postings": [{ "url": "https://...", "locations": ["New York, NY"] }],
    "workplace": "hybrid",
    "job_type": "full_time",
    "min_years": 5,
    "max_years": null,
    "sponsorship": "not_mentioned",
    "citizens_only": false,
    "us_persons_only": false,
    "clearance": "none",
    "facts_state": "read",
    "posted_at": "2026-12-09T00:00:00Z",
    "first_seen_at": "2026-12-09T14:05:11Z",
    "role": "product_manager",
    "role_matched_by": "product manager",
    "department": "Product",
    "notes": [],
    "company_lists": ["unicorn", "cloud100"],
    "source_system": "greenhouse",
    "source_job_id": "6543210",
    "sent_by": "jobportal"
  }
}
```

| Field | Meaning |
|---|---|
| `id` | the stable key from answer 2 |
| `search` | the readable role: Product Manager, Business Analyst, AI Engineer, Software Engineer, Cybersecurity |
| `destination` | the candidate **id** from your `GET` |
| `workplace` | `remote`, `hybrid`, `onsite` or null |
| `job_type` | `full_time`, `part_time`, `contract`, `contract_to_hire`, `internship`, `temporary`, `other` or null |
| `min_years`, `max_years` | years of experience asked for. `max_years` null with `min_years` set means "5+" |
| `sponsorship` | `offered`, `not_offered` or `not_mentioned` |
| `clearance` | `none`, `preferred` or `required` |
| `facts_state` | `read`; `ai_still_reading` (the facts may still change); `not_read_yet` (all facts are null) |
| `posted_at` | the posting's own date, UTC. A time of exactly `00:00:00Z` means the source gave a day only. Null when the source gives none |
| `first_seen_at` | when the portal first saw the posting |
| `role_matched_by` | the title phrase that matched, or `ai: ...` when the AI sorted the title |
| `notes` | portal labels such as "clearance preferred" or "role unsure" |

Any fact can be null: it means the posting does not say.

## 4. How sending behaves

- **Order and pace:** oldest first, one request at a time, a quarter of a second apart.
- **What counts as done:** any 2xx, including `duplicate: true`. The portal stores your `assigned` and
  `duplicate` answers. `assigned: false` shows to the owner as "sent, but Zytheq did not recognise this person".
- **400, 413, 422:** marked failed at once, with the reason shown.
- **401, 403, 404, 405:** the key or the address is wrong. The worker stops for 15 minutes and the rows keep
  waiting; no try is counted against them. The owner sees the reason.
- **No answer at all:** the same, with a pause that starts at 30 seconds and doubles up to 15 minutes.
- **Anything else** (429, 5xx and so on): tried again after 30 s, 2 min, 10 min, 30 min, 1 h, 3 h and 6 h, then
  marked failed. The owner can press "try again" at any time.
- **The portal relies on your duplicate rule** (`id` + `destination`) to make its retries harmless.
- **The hold:** a job that appeared minutes ago may not have had its description read yet. If the owner sends
  such a job, the row waits (40 minutes at most) and goes out as soon as the description and facts are stored.
  You should rarely see `not_read_yet`.
- **Closed meanwhile:** a row that waited more than an hour is only sent if its posting is still open.
- **Body size:** normally under 40 KB.

What the owner sees: a chip on each feed row with the person's name (green sent, grey waiting, red failed), a
"Zytheq" filter (not sent, sent, not sent to one named person), a "Source system" filter, and an outbox window
with what failed and why.

## 5. What I would like from your side

1. **The key in a header.** Accept it in a header (say `x-inbox-key`) as well as in `?key=`. An address ends up
   in more places than a header does (server and proxy logs). The portal would switch the day you have it.
2. **Confirm `destination` matching.** The portal always sends the id. Please confirm an id is matched exactly
   and names are only the fallback, so a renamed profile keeps working.
3. **A "closed" call, when you want it.** For example the same `POST` with `{ "id": "...", "closed": true }`
   and no `destination`, answering 200. I would then send it once for every sent job that closes.
4. **Reading status back, later.** If the candidate `GET` (or a second one) could say which of the portal's ids
   were applied to, the feed could show "applied" and let the owner filter on it. That would close the loop.

A batch call is not needed: at 0.2 seconds an answer, one job per request is fast enough.

Questions back to you:

- **Which systems can the extension fill in by itself?** The owner now has a "Source system" filter, and every
  job carries `more.source_system`, so he can send only what Zytheq handles well. Tell him which those are.
- **One job per row, or one per place?** Today a job in five places arrives once, with the others under
  `more.other_postings`. Say so if you would rather have five.
- **People and roles.** A name like "sathwika TPM" suggests one profile per role. The portal does not know
  which roles suit whom; the owner picks each time. If your `GET` also gave roles per person, for example
  `{ "id", "name", "roles": ["product_manager"] }`, the send window could tick the right person by itself.

## 6. Not built, and why

- **Salary.** The portal does not read pay. If the owner wants it (he may, as a feed filter), it will be read
  from the description when the other facts are read, and `primary.salary` will then be filled in your shape.
- **More feed filters.** The owner has not yet said which he wants. I added the one that clearly serves this
  flow (Source system) and asked him about the rest.
- **Close notices and applied status:** waiting on points 5.3 and 5.4.
