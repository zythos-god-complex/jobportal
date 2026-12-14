# Job portal: read this first

A personal job portal that runs on the owner's Windows PC. Every 15 minutes it reads company career sites and
shows only new postings that pass his filters. Python, SQLite, plain HTML, CSS and JavaScript.

**Everything about the project is in `docs/HANDOFF.md`.** Read its Parts 1 to 3 before you do anything, then
the part for the subsystem you are about to touch. It replaces reading the code file by file.

## The owner's rules

He has had to repeat these. They stand until he says otherwise in the chat.

1. **No testing, no running.** Do not start the app, run the tests, import or execute project code, or run the
   tools. He tests on his own PC. Allowed: `python -m compileall -q src/jobportal tools`,
   `node --check <file>`, `ruff check --select F`, and reading. Say in every hand-over that nothing was run.
2. **No agents and no multi-agent workflows.** Do the work yourself, and be quick.
3. **Keys stay in `.env`.** Never ask for a key in chat, never log or commit one. `ZYTHEQ_INBOX_URL` counts
   as a key.
4. **Sources and manners.** Only companies' own career sites or the hiring systems behind them. No LinkedIn,
   Indeed, job boards or staffing sites. Honest User-Agent, robots.txt, a pace per site. No logins, no CAPTCHA
   solving, no proxies, no way around a block.
5. **$0, local, one user.** No hosting and no paid service.
6. **The dashboard must look designed.** Use the design system in `style.css` (tokens and components). The plan behind it is `docs/UI-UX-HANDOFF.md`.
7. **This repository is public.** Nothing personal about him or anyone else in any file or commit message.

## Delivery

His PC updates from the branch `claude/happy-euler-isokb8` when he runs `update.bat`. If your session works on
another branch, read `docs/HANDOFF.md` Part 3.2 and tell him before you push.

Write to him in plain, short sentences: what changed, what he has to do, and that nothing was run.
