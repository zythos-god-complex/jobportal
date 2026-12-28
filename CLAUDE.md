# Job portal: read this first

A personal job portal that runs on the owner's Windows PC. Every 15 minutes it reads company career sites and
shows only new postings that pass his filters. Python, SQLite, plain HTML, CSS and JavaScript.

**Everything about the project is in `docs/HANDOFF.md`.** Read its **Part 0** first (rules, state, architecture, every
file, where to go for each kind of request), then only the part it sends you to. Do not explore the code or read the
other documents: that costs the owner tokens and the handover already holds it. Keep it up to date when you change something.

## The owner's rules

He has had to repeat these. They stand until he says otherwise in the chat.

1. **No testing, no running.** Do not start the app, run the tests, import or execute project code, or run the
   tools. He tests on his own PC. Allowed: `python -m compileall -q src/jobportal tools`,
   `node --check <file>`, `ruff check --select F`, and reading. Say in every hand-over that nothing was run.
2. **No agents and no multi-agent workflows.** Do the work yourself, and be quick.
3. **Keys stay in `.env`.** Never ask for a key in chat, never log or commit one. `ZYTHEQ_INBOX_URL` and
   `LOGO_DEV_KEY` count as keys.
4. **Sources and manners.** Only companies' own career sites or the hiring systems behind them. No LinkedIn,
   Indeed, job boards or staffing sites. Honest User-Agent, robots.txt, a pace per site. No logins, no CAPTCHA
   solving, no proxies, no way around a block.
5. **$0, local, one user.** No hosting and no paid service.
6. **The dashboard must look designed.** Use the design system in `style.css` (tokens and components). It is described
   in Part 19 of the handover, his taste in Part 22.5.
7. **This repository is public.** Nothing personal about him or anyone else in any file or commit message.

## Delivery

His PC updates from the branch `claude/happy-euler-isokb8` when he runs `update.bat`. If your session works on
another branch, open a pull request into that one and **merge it yourself** when the work is done: on 2026-12-28 he said
"always merge". Then he only has to run `update.bat`. Details: `docs/HANDOFF.md` Part 3.2.

Write to him in plain, short sentences: what changed, what he has to do, and that nothing was run.
