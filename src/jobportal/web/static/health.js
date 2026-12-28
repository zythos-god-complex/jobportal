"use strict";
// Health page (UI/UX plan, Part 11). Needs common.js (el, clear, api, JobsApp) and health.html.
//
// One loader (load) fetches /api/health for the selected companies tab, search text and sort, and keeps as many
// company rows as the owner has asked for ("Show 100 more"). It runs on page start, every 30 s, when the tab
// comes back to the front, when the header poller sees a new run state, and after every control the owner changes.
// Every part of the page is drawn by one render function that is skipped when its input did not change, so
// the auto refresh never resets the tab, the search text, the scroll position or the keyboard focus.
//
// All text that comes from the app's data or from companies (names, reasons, errors) goes in with textContent
// (el() text/children). No innerHTML anywhere. Bar widths and heights use element.style (CSSOM), never attributes.
(function () {
  const A = window.JobsApp;

  const PAGE_SIZE = 100;           // company rows per "Show more"
  const MAX_REQUEST = 1000;        // the API's limit ceiling
  const REFRESH_MS = 30000;
  const LIMIT_MIN = 13;            // the hard deadline of a check, in minutes
  const DEFAULT_INTERVAL = 15;
  const RUNS_COLLAPSED = 3;

  const TABS = [
    { id: "problems", label: "Problems" },
    { id: "working", label: "Working" },
    { id: "not_set_up", label: "Not set up" },
    { id: "all", label: "All" },
  ];
  const TAB_LABEL = { problems: "Problems", working: "Working", not_set_up: "Not set up", all: "All" };

  // sortable columns: key is the API's sort name; first is the direction of the first click
  const COLS = [
    { key: "name", label: "Company", first: "asc" },
    { key: "status", label: "Status", first: "asc" },
    { key: "reason", label: "Reason", first: "asc" },
    { key: "source", label: "System", first: "asc" },
    { key: "last_ok", label: "Last OK", first: "desc" },
    { key: "jobs", label: "Jobs", first: "desc", num: true },
    { key: "matches", label: "Matches", first: "desc", num: true },
  ];

  const S = {
    data: null,            // last good /api/health payload (first page of the selected tab)
    rows: [],              // company rows kept so far for the selected tab
    view: null,            // {tab, q, sort, desc, shown} the data above was fetched for
    tab: "problems",
    q: "",
    sort: "",
    desc: false,
    shown: PAGE_SIZE,
    tabChosen: false,      // false until the first load finished (then "Problems" may fall back to "Working")
    seq: 0,                // bumped by every load; an older answer is thrown away
    busyFor: 0,            // seq of the load in flight, 0 when none
    lastLoadAt: 0,
    loadedAt: null,
    error: null,
    runsExpanded: false,
    entered: { tiles: false, bars: false },   // the first paint counts up and grows once; refreshes never replay it
    retesting: new Set(),
    starting: false,
  };

  const R = {};            // DOM references
  const rendered = {};     // name -> key of what is on screen
  let tabs = null;
  let msgTimer = null;
  const followUps = [];

  // ================================================================================================ small helpers

  /** "9:07 am" for today, "8 Dec, 9:07 am" for another day. */
  function at(v) {
    const d = A.parseTime(v);
    if (!d) return "";
    const n = new Date();
    return d.toDateString() === n.toDateString() ? A.clock(d) : A.when(d);
  }

  const minuteBucket = () => Math.floor(Date.now() / 60000);
  const num = (v) => (typeof v === "number" && isFinite(v) ? v : 0);

  /** Runs fn; if the focused element was inside what fn replaced, focus its twin (same data-focus-key). */
  function keepFocus(fn) {
    const a = document.activeElement;
    const k = a && a.dataset ? a.dataset.focusKey : null;
    fn();
    if (k && a && !document.contains(a)) {
      const twin = document.querySelector('[data-focus-key="' + CSS.escape(k) + '"]');
      if (twin) twin.focus({ preventScroll: true });
    }
  }

  /** Draws a part only when its key changed. */
  function paint(name, key, fn) {
    const k = JSON.stringify(key);
    if (rendered[name] === k) return;
    rendered[name] = k;
    keepFocus(fn);
  }

  /** Counts a number up from 0 once (first load only). Skipped for reduced motion. */
  function countUp(node, to, fmt) {
    if (A.reducedMotion() || !(to > 0)) { node.textContent = fmt(to); return; }
    const t0 = performance.now();
    const dur = 480;
    const step = (now) => {
      const p = Math.min((now - t0) / dur, 1);
      const eased = 1 - Math.pow(1 - p, 3);
      node.textContent = fmt(Math.round(to * eased));
      if (p < 1 && node.isConnected) requestAnimationFrame(step);
      else node.textContent = fmt(to);
    };
    node.textContent = fmt(0);
    requestAnimationFrame(step);
  }

  function section(host, ...nodes) {
    clear(host);
    host.append(...nodes);
    host.removeAttribute("aria-busy");
  }

  function say(text, kind) {
    clearTimeout(msgTimer);
    R.runMsg.textContent = text || "";
    R.runMsg.classList.toggle("h-msg--problem", kind === "problem");
    if (text) msgTimer = setTimeout(() => { R.runMsg.textContent = ""; R.runMsg.classList.remove("h-msg--problem"); }, 10000);
  }

  // ================================================================================================ loading

  async function fetchPage(want, offset, limit) {
    const p = new URLSearchParams({ tab: want.tab, limit: String(limit), offset: String(offset) });
    const q = want.q.trim();
    if (q) p.set("q", q);
    if (want.sort) {
      p.set("sort", want.sort);
      if (want.desc) p.set("desc", "true");
    }
    return api("/api/health?" + p.toString());
  }

  /** opts.silent: background refresh (skipped when a load is already running). opts.skeleton: show placeholder rows. */
  async function load(opts) {
    const o = opts || {};
    if (o.silent && S.busyFor) return;
    const my = ++S.seq;
    S.busyFor = my;
    S.lastLoadAt = Date.now();
    R.companyWrap.classList.add("is-loading");
    R.companyWrap.setAttribute("aria-busy", "true");
    if (o.skeleton) {
      rendered.companies = null;
      clear(R.cbody);
      R.cbody.append(A.skeletonTableRows(6, COLS.length));
      R.more.hidden = true;
      R.count.textContent = "";
    }
    const want = { tab: S.tab, q: S.q, sort: S.sort, desc: S.desc, shown: S.shown };
    try {
      let first = await fetchPage(want, 0, Math.min(want.shown, MAX_REQUEST));
      if (my !== S.seq) return;
      if (!S.tabChosen && want.tab === "problems" && first.company_counts.problems === 0 && first.company_counts.all > 0) {
        want.tab = "working";                         // nothing wrong: open on the companies that work
        first = await fetchPage(want, 0, Math.min(want.shown, MAX_REQUEST));
        if (my !== S.seq) return;
      }
      const rows = first.companies.slice();
      while (rows.length < Math.min(want.shown, first.company_total)) {
        const more = await fetchPage(want, rows.length, Math.min(MAX_REQUEST, want.shown - rows.length));
        if (my !== S.seq) return;
        if (!more.companies.length) break;
        rows.push(...more.companies);
      }
      S.data = first;
      S.rows = rows;
      S.view = want;
      S.error = null;
      S.loadedAt = new Date();
      if (!S.tabChosen) {
        S.tabChosen = true;
        if (S.tab !== want.tab) { S.tab = want.tab; if (tabs) tabs.select(want.tab); }
      }
    } catch (e) {
      if (my !== S.seq) return;
      S.error = e;
    } finally {
      if (S.busyFor === my) {
        S.busyFor = 0;
        R.companyWrap.classList.remove("is-loading");
        R.companyWrap.removeAttribute("aria-busy");
        R.more.removeAttribute("aria-busy");
      }
    }
    if (my === S.seq) render();
  }

  // ================================================================================================ page parts

  function render() {
    R.sections.classList.toggle("is-offline", !!S.error);
    renderVerdict();
    paintRunButton();
    if (!S.data) return;
    renderTiles();
    renderChecks();
    renderSources();
    renderAI();
    renderCompanies();
  }

  // ---------------------------------------------------------------------------------------- verdict

  function runSentence(st) {
    const fin = st.last_finished_at;
    const parts = [];
    if (st.running) {
      parts.push(st.last_started_at ? "A check has been running since " + at(st.last_started_at) + "." : "A check is running now.");
      if (fin) parts.push("The one before finished " + at(fin) + (st.last_duration_s != null ? " and took " + A.fmtDuration(st.last_duration_s) : "") + ".");
      return parts.join(" ");
    }
    if (fin) {
      parts.push("Last check finished " + at(fin) + (st.last_duration_s != null ? " and took " + A.fmtDuration(st.last_duration_s) : "") + ".");
    } else {
      parts.push("No check has finished yet.");
    }
    const next = A.parseTime(st.next_run_at);
    if (next) parts.push(next.getTime() > Date.now() ? "Next check at " + at(next) + "." : "The next check is due now.");
    return parts.join(" ");
  }

  const LEVEL_TONE = { ok: "good", attention: "caution", down: "problem", first_look: "accent" };

  function renderVerdict() {
    const st = S.data && S.data.status;
    if (S.error) {
      const network = !!S.error.network;
      const headline = network ? "Can't reach the app" : "Health did not load";
      const lines = [network ? "Is it running? Use start.bat." : A.errorText(S.error)];
      if (S.loadedAt) lines.push("Showing what was loaded at " + A.clock(S.loadedAt) + ".");
      paint("verdict", ["err", headline, lines, S.loadedAt && S.loadedAt.getTime()], () => {
        const retry = el("button", { type: "button", class: "btn btn--sm", "data-focus-key": "retry",
          onclick: () => load({ skeleton: !S.data }) }, "Try again");
        section(R.verdict, el("div", { class: "banner banner--problem", role: "alert" },
          A.icon("alert"), el("div", { class: "grow" }, el("strong", { text: headline + ". " }), lines.join(" ")), retry));
      });
      return;
    }
    if (!st) return;
    const level = ["ok", "attention", "down", "first_look"].includes(st.level) ? st.level : "ok";
    const info = A.verdictInfo(level);
    const headline = st.headline || info.headline;
    const sentence = runSentence(st);
    const reasons = (st.reasons || []).map((r) => r.text);
    paint("verdict", [level, headline, sentence, reasons, !!st.running], () => {
      section(R.verdict, el("div", { class: "card h-status" },
        el("div", { class: "h-status__row" },
          el("span", { class: "chip chip--" + LEVEL_TONE[level] + " h-status__chip", text: headline }),
          st.running ? el("span", { class: "status status--accent", text: "Checking now" }) : null,
          el("span", { class: "h-status__sentence", text: sentence })),
        reasons.length ? el("ul", { class: "h-reasons" }, ...reasons.map((t) => el("li", {}, A.icon("alert", { size: 14 }), el("span", { text: t })))) : null));
    });
  }

  // ---------------------------------------------------------------------------------------- run now

  function paintRunButton() {
    const running = !!(S.data && S.data.status && S.data.status.running);
    const off = S.starting || running;
    const label = S.starting ? "Starting…" : running ? "Checking…" : "Run check now";
    const key = label + "|" + off;
    if (R.runBtn.dataset.key !== key) {
      R.runBtn.dataset.key = key;
      R.runBtn.replaceChildren(...(off ? [el("span", { class: "spinner", "aria-hidden": "true" })] : [A.icon("refresh")]), label);
    }
    R.runBtn.setAttribute("aria-disabled", off ? "true" : "false");
    if (S.starting) R.runBtn.setAttribute("aria-busy", "true"); else R.runBtn.removeAttribute("aria-busy");
  }

  async function runNow() {
    if (R.runBtn.getAttribute("aria-disabled") === "true") return;
    S.starting = true;
    paintRunButton();
    say("");
    try {
      const res = await api("/api/run-now", { method: "POST" });
      const started = !(res && res.result && res.result.started === false);
      say(started ? "Check requested at " + A.clock(new Date()) + "." : "A check is already running.");
    } catch (e) {
      say("Not started: " + A.errorText(e), "problem");
    }
    S.starting = false;
    paintRunButton();
    A.refreshStatus();
    load({ silent: true });
    // the check begins a moment after the request, so look again shortly
    for (const t of followUps.splice(0)) clearTimeout(t);
    for (const ms of [1500, 5000]) {
      followUps.push(setTimeout(() => { A.refreshStatus(); load({ silent: true }); }, ms));
    }
  }

  // ---------------------------------------------------------------------------------------- tiles

  /** A KPI number; the "of N" part is lighter. `first` counts up the first time the page is drawn. */
  function kpi(main, rest, first) {
    const v = el("div", { class: "tile__value" });
    const n = el("span", { class: "tile__num" });
    v.append(n);
    if (rest) v.append(el("span", { class: "tile__of", text: " " + rest }));
    const to = typeof main === "number" ? main : null;
    if (to !== null && first) countUp(n, to, A.fmtNumber); else n.textContent = to !== null ? A.fmtNumber(to) : String(main);
    return v;
  }
  const sub = (text, cls) => el("div", { class: ["tile__sub", cls], text });

  function renderTiles() {
    const d = S.data;
    const st = d.status || {};
    const sum = d.summary || {};
    const counts = d.company_counts || {};
    const chain = Array.isArray(d.ai_chain) ? d.ai_chain : [];
    const key = [sum.by_status, sum.companies_enabled, sum.companies_disabled, st.first_look, st.running, st.last_started_at,
      st.last_duration_s, st.last_deadline_hit, st.interval_minutes, sum.matches, d.matches_today, d.found_after, d.ai_enabled, d.ai_queue, d.title_queue,
      chain.map((r) => r.state || (r.healthy === false ? "unhealthy" : "healthy")), counts.problems, minuteBucket()];
    paint("tiles", key, () => {
      const first = !S.entered.tiles;
      S.entered.tiles = true;
      const tiles = [];
      // Companies
      const by = sum.by_status || {};
      const n = (k) => (by[k] && by[k].companies) || 0;
      const enabled = num(sum.companies_enabled);
      const working = n("working"), blocked = n("blocked"), review = n("needs_review");
      const other = Math.max(enabled - working - blocked - review, 0);
      const notes = [];
      if (blocked) notes.push(A.fmtNumber(blocked) + " blocked");
      if (review) notes.push(A.fmtNumber(review) + " need review");
      const seeProblems = counts.problems > 0
        ? el("button", { type: "button", class: "link-btn", "data-focus-key": "see-problems", onclick: () => goToProblems(), text: "See problems ›" })
        : null;
      tiles.push(el("div", { class: "tile" },
        el("div", { class: "tile__label", text: "Companies" }),
        enabled ? kpi(working, "of " + A.fmtNumber(enabled), first) : kpi(0, "", false),
        sub(enabled ? "working" : "None switched on"),
        A.splitBar([
          { value: working, tone: "good", label: "working" }, { value: review, tone: "caution", label: "need review" },
          { value: blocked, tone: "problem", label: "blocked" }, { value: other, tone: "muted", label: "other" },
        ], enabled, { label: "Companies by status" }),
        el("div", { class: "tile__sub" }, notes.length ? notes.join(" · ") : (enabled ? "None blocked" : ""), notes.length && seeProblems ? " · " : "", seeProblems),
        num(sum.companies_disabled) ? sub(A.fmtNumber(sum.companies_disabled) + " more not set up", "muted-2") : null));

      // First look (gone once every company has its baseline)
      const fl = st.first_look || { done: 0, total: 0 };
      if (fl.total > 0 && fl.done < fl.total) {
        tiles.push(el("div", { class: "tile" },
          el("div", { class: "tile__label", text: "First look" }),
          kpi(fl.done, "of " + A.fmtNumber(fl.total), first),
          sub("done"),
          A.progress({ value: fl.done, max: fl.total, label: "First look progress" }),
          sub(A.fmtNumber(fl.total - fl.done) + " to go")));
      }

      // Last check
      const interval = st.interval_minutes > 0 ? st.interval_minutes : DEFAULT_INTERVAL;
      const barMax = Math.max(interval, LIMIT_MIN + 2);
      if (st.running) {
        const started = A.parseTime(st.last_started_at);
        const mins = started ? Math.max(0, (Date.now() - started.getTime()) / 60000) : 0;
        tiles.push(el("div", { class: "tile" },
          el("div", { class: "tile__label", text: "Last check" }),
          el("div", { class: "tile__value", text: "Running" }),
          sub(started ? "since " + at(started) : "started just now"),
          A.progress({ value: mins, max: barMax, tick: LIMIT_MIN, label: "Time used by the running check" }),
          sub("limit " + LIMIT_MIN + " min")));
      } else if (st.last_duration_s !== null && st.last_duration_s !== undefined) {
        const hit = !!st.last_deadline_hit;
        tiles.push(el("div", { class: "tile" },
          el("div", { class: "tile__label", text: "Last check" }),
          el("div", { class: "tile__value", text: A.fmtDuration(st.last_duration_s) }),
          sub("of " + A.fmtNumber(interval) + " min"),
          A.progress({ value: st.last_duration_s / 60, max: barMax, tick: LIMIT_MIN, tone: hit ? "caution" : "good", label: "Duration of the last check" }),
          sub(hit ? "Hit the " + LIMIT_MIN + " min time limit" : "limit " + LIMIT_MIN + " min", hit ? "h-warn" : "")));
      } else {
        tiles.push(el("div", { class: "tile" },
          el("div", { class: "tile__label", text: "Last check" }),
          el("div", { class: "tile__value" }, A.dash("No check has finished yet")),
          sub("No check has finished yet")));
      }

      // In your feed
      tiles.push(el("div", { class: "tile" },
        el("div", { class: "tile__label", text: "In your feed" }),
        kpi(num(sum.matches), num(sum.matches) === 1 ? "job" : "jobs", first),
        sub(A.fmtNumber(num(d.matches_today)) + " new today"),
        el("div", { class: "tile__sub" }, el("a", { href: "/", text: "Open the feed ›" }))));

      // Posted to found: how long new jobs were online before they were in the feed (null until there are enough)
      const fa = d.found_after;
      if (fa) {
        tiles.push(el("div", { class: "tile", title: "From jobs whose board gives the exact time. Time the app was off counts too." },
          el("div", { class: "tile__label", text: "Posted to found" }),
          el("div", { class: "tile__value", text: A.fmtDuration(fa.half * 60) }),
          sub("for half of the new jobs"),
          sub("9 in 10 within " + A.fmtDuration(fa.most * 60)),
          sub(A.plural(fa.jobs, "job") + ", last " + fa.days + " days", "muted-2")));
      }

      // AI reading
      if (!d.ai_enabled) {
        tiles.push(el("div", { class: "tile" },
          el("div", { class: "tile__label", text: "AI reading" }),
          el("div", { class: "tile__value", text: "Off" }),
          sub("No key set. Rules only."),
          sub("To turn it on, put your key in the .env file (GROQ_API_KEY=), then run stop.bat and start.bat.", "muted-2")));
      } else {
        const okN = chain.filter((r) => (r.state || (r.healthy === false ? "unhealthy" : "healthy")) === "healthy").length;
        const value = chain.length === 0 ? "No models" : okN === chain.length ? A.plural(okN, "model") + " ok" : okN + " of " + chain.length + " ok";
        tiles.push(el("div", { class: "tile" },
          el("div", { class: "tile__label", text: "AI reading" }),
          el("div", { class: "tile__value", text: value }),
          sub(A.plural(num(d.ai_queue), "job") + " waiting"),
          num(d.title_queue) ? sub(A.plural(num(d.title_queue), "title") + " waiting to be sorted", "muted-2") : null));
      }
      section(R.tiles, ...tiles);
    });
  }

  function goToProblems() {
    S.tab = "problems";
    S.tabChosen = true;
    S.shown = PAGE_SIZE;
    tabs.select("problems");
    load({ skeleton: true });
    R.companiesHead.scrollIntoView({ block: "start" });
  }

  // ---------------------------------------------------------------------------------------- checks strip and table

  const TONE_WORDS = { running: "Running now", good: "Normal", caution: "Hit the time limit", problem: "Many errors" };

  function runSummary(r) {
    const tone = A.runTone(r);
    const bits = [A.when(r.started_at), r.finished_at ? "took " + A.fmtDuration(r.duration_s) : "still running",
      A.plural(num(r.companies_checked), "company", "companies") + " checked", num(r.new_jobs) + " new", num(r.matches) + " matches",
      A.plural(num(r.errors), "error")];
    const notes = A.runNotes(r);
    if (notes.length) bits.push(notes.join("; "));
    return TONE_WORDS[tone] + ": " + bits.join(", ") + ".";
  }

  function renderChecks() {
    const sum = S.data.summary || {};
    const st = S.data.status || {};
    const runs = (sum.runs_last_day || []).slice();                // oldest first
    const key = [runs, S.runsExpanded, st.interval_minutes, minuteBucket()];
    paint("checks", key, () => {
      R.checksMeta.textContent = runs.length ? A.plural(runs.length, "check") : "";
      clear(R.checksLegend);
      if (runs.length) R.checksLegend.append(...legendItems(runs.some((r) => A.runTone(r) === "running")));
      if (!runs.length) {
        section(R.checks, el("div", { class: "card" }, el("p", { class: "muted", text: "No checks have started in the last 24 hours." })));
        return;
      }
      section(R.checks, el("div", { class: "stack" }, strip(runs, st), runsTable(runs)));
    });
  }

  function strip(runs, st) {
    const interval = st.interval_minutes > 0 ? st.interval_minutes : DEFAULT_INTERVAL;
    const minutesOf = (r) => {
      if (r.finished_at) return num(r.duration_s) / 60;
      const s = A.parseTime(r.started_at);
      return s ? Math.max(0, (Date.now() - s.getTime()) / 60000) : 0;
    };
    const top = Math.max(15, Math.ceil(interval), Math.ceil(Math.max(...runs.map(minutesOf))));
    const counts = { good: 0, caution: 0, problem: 0, running: 0 };
    const plot = el("div", { class: "strip__plot" });
    for (const r of runs) {
      const tone = A.runTone(r);
      counts[tone] += 1;
      const bar = el("span", { class: ["strip__bar", "strip__bar--" + tone], "data-tip": runSummary(r), "data-tip-pos": "up", "aria-hidden": "true" });
      bar.style.height = Math.max(minutesOf(r) / top * 100, 2) + "%";
      plot.append(bar);
    }
    const limit = el("div", { class: "strip__limit", "aria-hidden": "true" }, el("span", { text: LIMIT_MIN + " min limit" }));
    limit.style.bottom = (LIMIT_MIN / top * 100) + "%";
    plot.append(limit);
    plot.setAttribute("role", "img");
    plot.setAttribute("aria-label", A.plural(runs.length, "check") + " in the last 24 hours: " + counts.good + " normal, " +
      counts.caution + " hit the time limit, " + counts.problem + " with many errors" + (counts.running ? ", " + counts.running + " running" : "") +
      ". The table below lists them.");
    const yAxis = el("div", { class: "strip__y", "aria-hidden": "true" }, el("span", { text: top + " min" }), el("span", { text: "0" }));
    const xAxis = el("div", { class: "strip__x", "aria-hidden": "true" },
      el("span", { text: at(runs[0].started_at) }), el("span", { text: "now" }));
    const card = el("div", { class: "card stack stack--tight" }, el("div", { class: "strip" }, yAxis, plot, el("span"), xAxis));
    if (!S.entered.bars) {
      S.entered.bars = true;
      if (!A.reducedMotion()) {
        const bars = Array.from(plot.querySelectorAll(".strip__bar"));
        const gap = Math.min(8, 400 / Math.max(bars.length, 1));
        requestAnimationFrame(() => bars.forEach((b, i) => {
          if (b.animate) b.animate([{ transform: "scaleY(0)" }, { transform: "scaleY(1)" }], { duration: 320, delay: i * gap, easing: "cubic-bezier(0.16, 1, 0.3, 1)", fill: "backwards" });
        }));
      }
    }
    return card;
  }

  function legendItems(running) {
    const item = (cls, text, title) => el("span", { class: "h-legend__item", title: title || null }, el("span", { class: "dot " + cls }), text);
    const out = [item("dot--muted h-dot-normal", "Normal"), item("dot--caution", "Hit the time limit"),
      item("dot--problem", "Had errors", "The check itself failed, or more than 2% of the companies it read did")];
    if (running) out.push(el("span", { class: "h-legend__item" }, el("span", { class: "h-hollow" }), "Running"));
    return out;
  }

  function runsTable(runs) {
    const newest = runs.slice().reverse();
    const shown = S.runsExpanded ? newest : newest.slice(0, RUNS_COLLAPSED);
    const th = (t, cls) => el("th", { scope: "col", class: cls, text: t });
    const rows = shown.map((r) => {
      const tone = A.runTone(r);
      const notes = A.runNotes(r);
      return el("tr", {},
        el("td", { class: "nowrap" }, el("span", { class: "h-runstart" },
          tone === "running" ? el("span", { class: "h-hollow", "aria-hidden": "true" }) : el("span", { class: "dot dot--" + tone, "aria-hidden": "true" }),
          el("span", { class: "sr-only", text: TONE_WORDS[tone] + ". " }), A.when(r.started_at))),
        el("td", { class: "num nowrap", text: r.finished_at ? A.fmtDuration(r.duration_s) : "running" }),
        el("td", { class: "num", title: num(r.not_modified) + " not modified", text: A.fmtNumber(r.requests) }),
        el("td", { class: "num", text: A.fmtNumber(r.companies_checked) }),
        el("td", { class: "num", text: A.fmtNumber(r.new_jobs) }),
        el("td", { class: "num", text: A.fmtNumber(r.matches) }),
        el("td", { class: ["num", num(r.errors) > 0 && "h-bad"], text: A.fmtNumber(r.errors) }),
        el("td", {}, notes.length ? notes.join("; ") : A.dash("No notes")));
    });
    const toggle = runs.length > RUNS_COLLAPSED
      ? el("button", { type: "button", class: "link-btn", "data-focus-key": "runs-toggle", "aria-expanded": S.runsExpanded ? "true" : "false",
        text: S.runsExpanded ? "Show fewer" : "Show all " + runs.length, onclick: () => {
          S.runsExpanded = !S.runsExpanded;
          renderChecks();
        } })
      : null;
    return el("div", { class: "stack stack--tight" },
      el("div", { class: "table-wrap" },
        el("table", { class: "table table--dense" },
          el("caption", { class: "sr-only", text: "Checks in the last 24 hours, newest first" }),
          el("thead", {}, el("tr", {}, th("Started"), th("Took", "num"), th("Requests", "num"), th("Companies", "num"),
            th("New", "num"), th("Matches", "num"), th("Errors", "num"), th("Notes"))),
          el("tbody", {}, ...rows))),
      toggle);
  }

  // ---------------------------------------------------------------------------------------- sources

  function renderSources() {
    const rowsIn = S.data.by_source || [];
    paint("sources", rowsIn, () => {
      const total = rowsIn.reduce((a, r) => a + num(r.total), 0);
      R.sourcesMeta.textContent = rowsIn.length ? A.plural(total, "company", "companies") + " in " + A.plural(rowsIn.length, "source") : "";
      if (!rowsIn.length) {
        section(R.sources, el("p", { class: "muted", text: "No companies are switched on yet." }));
        return;
      }
      const max = Math.max(...rowsIn.map((r) => num(r.total)), 1);
      const list = el("ul", { class: "h-sources", "aria-label": "Companies by source" });
      for (const r of rowsIn) {
        const name = A.atsName(r.family);
        const bad = num(r.blocked), review = num(r.needs_review);
        const bar = A.splitBar([
          { value: num(r.working), tone: "muted", label: "working" },
          { value: num(r.unsupported) + num(r.other), tone: "muted", label: "other" },
          { value: review, tone: "caution", label: "need review" },
          { value: bad, tone: "problem", label: "blocked" },
        ], num(r.total), { label: name });
        bar.style.width = (num(r.total) / max * 100) + "%";
        let note = null;
        if (bad || review) {
          const bits = [A.fmtNumber(r.working) + " working"];
          if (review) bits.push(A.fmtNumber(review) + " need review");
          if (bad) bits.push(el("span", { class: "h-bad", text: A.fmtNumber(bad) + " blocked" }));
          note = el("span", { class: "h-source__note" });
          bits.forEach((b, i) => { if (i) note.append(" · "); note.append(b); });
        }
        list.append(el("li", { class: "h-source" },
          el("span", { class: "h-source__name", text: name }),
          el("span", { class: "h-source__n num", text: A.fmtNumber(r.total) }),
          el("span", { class: "h-source__bar" }, bar),
          note || el("span", { class: "h-source__note" })));
      }
      section(R.sources, list);
    });
  }

  // ---------------------------------------------------------------------------------------- AI models

  async function retest(key, label) {
    if (S.retesting.has(key)) return;
    S.retesting.add(key);
    renderAI();
    try {
      await api("/api/health/retest-ai/" + key.split("/").map(encodeURIComponent).join("/"), { method: "POST" });
      A.toast("Retested " + label + ".", { kind: "good" });
    } catch (e) {
      A.toast("Retest failed for " + label + ": " + A.errorText(e), { kind: "problem" });
    }
    S.retesting.delete(key);
    await load({ silent: true });
    renderAI();
  }

  function renderAI() {
    if (!S.data) return;
    const d = S.data;
    const chain = Array.isArray(d.ai_chain) ? d.ai_chain : [];
    paint("ai", [d.ai_enabled, chain, d.ai_queue, Array.from(S.retesting), minuteBucket()], () => {
      if (!d.ai_enabled) {
        R.aiMeta.textContent = "";
        section(R.ai, el("div", { class: "banner banner--info" }, A.icon("info"),
          el("div", { class: "stack stack--tight" },
            el("span", { class: "t-body", text: "AI reading is off, so the app reads postings with its fixed rules only." }),
            el("span", { class: "t-meta", text: "No key is set. To turn it on, open the .env file in the app folder in Notepad, write GROQ_API_KEY= followed by your key, save, then run stop.bat and start.bat. (If a key is set and this still says off, config\\ai_chain.yaml could not be read; the log says why.)" }))));
        return;
      }
      R.aiMeta.textContent = "tried in this order · " + A.plural(num(d.ai_queue), "job") + " waiting";
      if (!chain.length) {
        section(R.ai, el("div", { class: "card" }, el("p", { class: "muted", text: "No AI models are listed in config\\ai_chain.yaml." })));
        return;
      }
      const rows = chain.map((r) => {
        const key = String(r.entry_key || r.key || r.entry || "");
        const label = r.provider && r.model ? r.provider + " / " + r.model : (r.label || key);
        const busy = S.retesting.has(key);
        const state = r.state || (r.healthy === false ? "unhealthy" : "healthy");
        const btn = key ? el("button", { type: "button", class: "btn btn--sm", "data-focus-key": "retest:" + key,
          "aria-label": "Retest " + label, "aria-disabled": busy ? "true" : "false", "aria-busy": busy ? "true" : null,
          onclick: () => { if (!busy) retest(key, label); }, text: busy ? "Testing…" : "Retest" }) : null;
        return el("tr", {},
          el("td", {}, el("span", { class: "mono", text: label })),
          el("td", {}, A.chips.chainState(r),
            state !== "healthy" && r.reason ? el("div", { class: "t-meta muted h-reason", text: r.reason }) : null),
          el("td", { class: "num", text: A.fmtNumber(r.calls_today) }),
          el("td", { class: "num", text: A.fmtNumber(r.tokens_today) }),
          el("td", { class: "num" }, btn));
      });
      section(R.ai, el("div", { class: "table-wrap" },
        el("table", { class: "table h-aitable" },
          el("caption", { class: "sr-only", text: "AI models, tried in this order" }),
          el("thead", {}, el("tr", {},
            el("th", { scope: "col", text: "Model" }), el("th", { scope: "col", text: "State" }),
            el("th", { scope: "col", class: "num", text: "Calls today" }), el("th", { scope: "col", class: "num", text: "Tokens today" }),
            el("th", { scope: "col", class: "num" }, el("span", { class: "sr-only", text: "Actions" })))),
          el("tbody", {}, ...rows))));
    });
  }

  // ---------------------------------------------------------------------------------------- companies

  function reasonText(c) {
    let t = c.status_reason || c.last_error || "";
    if (!t && c.enabled && c.consecutive_failures > 0) t = A.plural(c.consecutive_failures, "failed check") + " in a row";
    const cool = A.parseTime(c.cooloff_until);
    if (c.enabled && cool && cool.getTime() > Date.now()) t = (t ? t + " " : "") + "Waiting until " + at(cool) + " before trying again.";
    return t;
  }

  function companyRow(c) {
    const baselining = c.enabled && c.status === "working" && c.state !== "live";
    const statusCell = !c.enabled ? A.chip("quiet", "Not set up", { title: "Switched off in the company file" }) : A.chips.companyStatus(c.status);
    const reason = reasonText(c);
    const last = c.last_success_at
      ? el("span", { title: A.whenLong(c.last_success_at), text: A.ago(c.last_success_at) })
      : (c.enabled ? el("span", { class: "muted-2", text: "never" }) : A.dash("Not checked"));
    return el("tr", {},
      el("td", {}, el("div", { class: "cluster cluster--tight" },
        el("span", { class: "h-co", text: c.name }),
        baselining ? A.chip("quiet", "First look", { title: "Still recording the jobs that already exist; they are not shown in your feed." }) : null)),
      el("td", {}, statusCell),
      el("td", { class: "h-reasoncell" }, reason ? el("span", { class: "h-clamp", title: reason, text: reason }) : A.dash("No reason given")),
      el("td", { class: "nowrap" }, c.ats_type ? A.atsName(c.ats_type) : el("span", { class: "muted-2", text: "Not detected" })),
      el("td", { class: "nowrap" }, last),
      el("td", { class: "num" }, c.open_jobs_seen === null || c.open_jobs_seen === undefined ? A.dash("Not counted yet") : A.fmtNumber(c.open_jobs_seen)),
      el("td", { class: "num", text: A.fmtNumber(c.matches) }));
  }

  function emptyCompanies(view, total) {
    const q = view.q.trim();
    if (q) return el("div", { class: "empty" }, el("div", { class: "empty__title", text: "No match" }),
      el("p", { class: "empty__text", text: "No company in " + TAB_LABEL[view.tab] + " has “" + q + "” in its name." }));
    if (view.tab === "problems") return el("div", { class: "empty" }, el("div", { class: "empty__title", text: "No problems" }),
      el("p", { class: "empty__text", text: "Every company that is switched on is working." }));
    return el("div", { class: "empty" }, el("div", { class: "empty__title", text: "Nothing here" }),
      el("p", { class: "empty__text", text: "No companies in this list." }));
  }

  function renderCompanies() {
    const d = S.data;
    const view = S.view;
    const counts = d.company_counts || {};
    const total = num(d.company_total);
    const reg = d.registry || {};
    const key = [view, counts, total, S.rows, reg.row_problems, minuteBucket()];
    // headings: sort state follows the controls even when the rows are unchanged
    paintHead();
    paint("companies", key, () => {
      tabs.setCounts({ problems: counts.problems, working: counts.working, not_set_up: counts.not_set_up, all: counts.all });
      R.panel.setAttribute("aria-labelledby", "h-tab-" + view.tab);

      // notes above the table
      const notes = [];
      if (view.tab === "not_set_up") {
        notes.push(el("div", { class: "banner banner--info" }, A.icon("info"),
          el("div", {}, "These companies are in your company file but switched off, usually because no careers page has been found for them yet. To switch one on, fill in its ",
            el("span", { class: "mono", text: "website" }), " or ", el("span", { class: "mono", text: "careers_url" }),
            " in the company file. Its location is under Files in ", el("a", { href: "/settings.html", text: "Settings" }), ".")));
      }
      if (num(reg.row_problems) > 0) {
        const errs = (reg.errors || []).map((t) => el("li", { text: t }));
        notes.push(el("div", { class: "banner banner--caution" }, A.icon("alert"),
          el("div", { class: "stack stack--tight" },
            el("span", { text: "The last load of the company file had " + A.plural(reg.row_problems, "row with a problem", "rows with problems") + ". Those rows were skipped." }),
            errs.length ? el("details", { class: "h-details" }, el("summary", { text: "Show the first " + errs.length }), el("ul", { class: "h-errs" }, ...errs)) : null)));
      }
      clear(R.note);
      R.note.append(...notes);

      // rows
      clear(R.cbody);
      if (!S.rows.length) {
        R.cbody.append(el("tr", {}, el("td", { colspan: COLS.length }, emptyCompanies(view, total))));
      } else {
        const frag = document.createDocumentFragment();
        for (const c of S.rows) frag.append(companyRow(c));
        R.cbody.append(frag);
      }

      // footer
      const q = view.q.trim();
      R.count.textContent = S.rows.length
        ? "Showing " + A.fmtNumber(S.rows.length) + " of " + A.fmtNumber(total) + (q ? " matching “" + q + "”" : "")
        : "";
      const left = total - S.rows.length;
      const wasFocused = document.activeElement === R.more;
      R.more.hidden = left <= 0;
      if (left > 0) R.more.textContent = "Show " + Math.min(PAGE_SIZE, left) + " more";
      R.more.removeAttribute("aria-busy");
      if (wasFocused && left <= 0) { R.count.tabIndex = -1; R.count.focus(); }
    });
  }

  function paintHead() {
    for (const c of COLS) {
      const th = R.heads[c.key];
      const state = S.sort === c.key ? (S.desc ? "descending" : "ascending") : "none";
      if (th.getAttribute("aria-sort") !== state) {
        th.setAttribute("aria-sort", state);
        const ind = th.querySelector(".sort-ind");
        clear(ind);
        if (state !== "none") ind.append(A.icon(state === "ascending" ? "chevron-up" : "chevron-down", { size: 12 }));
      }
    }
  }

  function buildHead() {
    R.heads = {};
    const tr = el("tr");
    for (const c of COLS) {
      const ind = el("span", { class: "sort-ind", "aria-hidden": "true" });
      const btn = el("button", { type: "button", class: "th-sort", "data-focus-key": "sort:" + c.key,
        onclick: () => sortBy(c) }, el("span", { text: c.label }), ind);
      const th = el("th", { scope: "col", class: c.num ? "num" : null, "aria-sort": "none" }, btn);
      R.heads[c.key] = th;
      tr.append(th);
    }
    R.chead.append(tr);
  }

  function sortBy(c) {
    const firstDesc = c.first === "desc";
    if (S.sort !== c.key) { S.sort = c.key; S.desc = firstDesc; }
    else if (S.desc === firstDesc) { S.desc = !firstDesc; }
    else { S.sort = ""; S.desc = false; }
    S.shown = PAGE_SIZE;
    paintHead();
    load({});
  }

  // ================================================================================================ start

  function bind() {
    const $ = (id) => document.getElementById(id);
    Object.assign(R, {
      runBtn: $("h-run-btn"), runMsg: $("h-run-msg"), verdict: $("h-verdict"), sections: $("h-sections"),
      tiles: $("h-tiles"), checks: $("h-checks"), checksMeta: $("h-checks-meta"), checksLegend: $("h-checks-legend"), sources: $("h-sources"),
      sourcesMeta: $("h-sources-meta"), ai: $("h-ai"), aiMeta: $("h-ai-meta"), companiesHead: $("h-companies-title"),
      q: $("h-q"), tabsHost: $("h-tabs"), panel: $("h-company-panel"), note: $("h-company-note"),
      companyWrap: $("h-company-wrap"), chead: $("h-chead"), cbody: $("h-cbody"), count: $("h-ccount"), more: $("h-more"),
    });
  }

  function showPlaceholders() {
    R.verdict.append(A.skeletonBlock(56));
    R.tiles.append(A.skeletonTiles(5));
    R.checks.append(A.skeletonBlock(220));
    R.sources.append(A.skeletonBlock(120));
    R.ai.append(A.skeletonBlock(96));
    R.cbody.append(A.skeletonTableRows(6, COLS.length));
  }

  A.ready(async () => {
    bind();
    buildHead();
    showPlaceholders();

    tabs = A.tabList({
      label: "Companies", tabs: TABS.map((t) => ({ id: t.id, label: t.label })), selected: S.tab, idPrefix: "h-tab", panelId: "h-company-panel",
      onSelect: (id) => {
        S.tab = id;
        S.tabChosen = true;
        S.shown = PAGE_SIZE;
        load({ skeleton: true });
      },
    });
    R.tabsHost.append(tabs.el);
    R.panel.setAttribute("aria-labelledby", "h-tab-" + S.tab);

    const search = A.debounce(() => {
      const v = R.q.value;
      if (v === S.q) return;
      S.q = v;
      S.shown = PAGE_SIZE;
      load({});
    }, 250);
    R.q.addEventListener("input", search);
    R.q.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape" && R.q.value) { R.q.value = ""; search(); search.flush(); }
    });

    R.more.addEventListener("click", () => {
      R.more.setAttribute("aria-busy", "true");
      S.shown += PAGE_SIZE;
      load({});
    });
    R.runBtn.addEventListener("click", runNow);
    R.runBtn.setAttribute("aria-disabled", "false");

    // refresh: every 30 s while the tab is visible, and when it comes back after a while
    setInterval(() => { if (!document.hidden) load({ silent: true }); }, REFRESH_MS);
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && Date.now() - S.lastLoadAt > REFRESH_MS) load({ silent: true });
    });
    // the header poller sees a check start or finish before the 30 s refresh does
    A.onStatus((snap) => {
      const mine = S.data && S.data.status;
      const theirs = snap && snap.data;
      if (!mine || !theirs || S.error) return;
      if ((!!mine.running !== !!theirs.running || mine.last_finished_at !== theirs.last_finished_at) && Date.now() - S.lastLoadAt > 4000) {
        load({ silent: true });
      }
    });

    await load({});
  });
})();
