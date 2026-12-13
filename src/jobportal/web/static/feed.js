"use strict";
// Feed page (docs/UI_PLAN.md section 6): filter rail, ledger rows, NEW marks, live updates.
//
// Data flow (unchanged from the old page): GET /api/feed once, then GET /api/changes every 20 s, merged by group_key
// (full payload replaces, incremental payload upserts rows and drops keys no longer listed). Filtering and counting
// happen here in the browser. Rows are drawn 200 at a time. A job that arrives while the owner has scrolled down is
// held back (a floating "N new jobs" pill) so the list never moves under the cursor.
//
// Stored filters (/api/ui-state last_filters) keep the old keys: role, group, company, workplace, jobtype, expmin,
// expmax, expunstated, nosponsor, us, search. role and group are now arrays; old scalar values are accepted on load.
// Newer keys: place (list of place keys from places.js), posted ("" | "1" | "3" | "7" days), level (list),
// ats (list of source systems), zy ("" | "unsent" | "sent" | "not:<person id>": what was sent to Zytheq).
//
// Ticking rows (the selection) lives in this file only and is not remembered: `sel` holds the group_keys of the
// ticked rows, always a subset of what the filters show. The bar at the bottom of the window (the dock) acts on
// it: Send to Zytheq (zytheq.js) or Export (export.js).
//
// Shared with the job page through sessionStorage (this tab only):
//   jobs.feedOrder    JSON array of job ids in the order the feed shows them (after filters), for Previous / Next
//   jobs.feedView     JSON {scrollY, shown, cursor, newOnly} written when the feed is left
//   jobs.feedRestore  "1": set by the job page before it goes back to "/" so the feed restores jobs.feedView
// All third-party text goes in through textContent / el(); links go through safeUrl (extLink).
(function () {
  const J = JobsApp;
  // places.js: states and cities read out of location text. Without it the page still works; every job is then
  // simply "state not given".
  const P = window.JobsPlaces || {
    NONE: "s:--", placesOf: () => ["s:--"], isState: () => true, stateCode: () => "", label: () => "US, state not given",
  };
  // zytheq.js: sending ticked jobs to the owner's Zytheq inbox. Without it the feed has no Send button.
  const Z = window.JobsZytheq || null;
  const { icon, chips, plural, fmtNumber } = J;

  const PAGE_SIZE = 200;
  const POLL_MS = 20000;
  const POLL_RETRY_MS = 6000;
  const TOP_PX = 120;                    // "at the top": new arrivals may slide in
  const CO_STEP = 8;                     // company list length in the rail
  const PLACE_STEP = 8;                  // place list length in the rail
  const DAY_MS = 86400000;
  const ORDER_KEY = "jobs.feedOrder";
  const VIEW_KEY = "jobs.feedView";
  const RESTORE_KEY = "jobs.feedRestore";

  const ROLES = ["product_manager", "business_analyst", "ai_engineer", "software_engineer", "cybersecurity"];
  const GROUP_ORDER = ["fortune500", "sp500", "unicorn", "cloud100", "ai50", "fast500", "vc-sequoia", "vc-a16z", "vc-accel",
    "vc-benchmark", "community"];
  const WORKPLACES = ["remote", "hybrid", "onsite"];
  const TYPE_MAIN = ["full_time", "part_time", "contract", "contract_to_hire"];
  const TYPE_EXTRA = ["internship", "temporary", "other"];
  const ROLE_SHORT = { product_manager: "Product", business_analyst: "Analyst", ai_engineer: "AI", software_engineer: "Software", cybersecurity: "Security" };
  const POSTED = [["", "Any time"], ["1", "24 hours"], ["3", "3 days"], ["7", "7 days"]];
  // Level, read from the words of the title (see levelOf). "mid" = the title carries no level word.
  const LEVELS = ["intern", "junior", "mid", "senior", "staff", "lead"];
  const LEVEL_NAMES = {
    intern: "Intern or new grad", junior: "Junior or associate", mid: "No level in the title", senior: "Senior",
    staff: "Staff or principal", lead: "Lead, manager, director",
  };

  // Failing-filter bits (see failBits): a row passes everything when its mask is 0.
  const B = { US: 1, ROLE: 2, GROUP: 4, COMPANY: 8, WORKPLACE: 16, JOBTYPE: 32, EXP: 64, SPONSOR: 128, SEARCH: 256, NEW: 512,
    PLACE: 1024, POSTED: 2048, LEVEL: 4096, ATS: 8192, ZY: 16384 };

  const feed = {
    rows: new Map(),          // group_key -> row (all rows the server sent, held ones included)
    stamp: null,              // {count, last_change}
    run: null,                // run info of the last payload (next_run_at, first_look, ...)
    visitSince: null,         // ISO: rows first seen after this carry NEW
    shown: PAGE_SIZE,
    expanded: new Set(),      // group_keys whose location list is open
    loaded: false,
    loading: false,           // a poll is in flight
    held: new Set(),          // arrivals not drawn yet because the owner is scrolled down
    fresh: new Set(),         // keys that animate in when drawn
    cursor: null,             // group_key of the keyboard-highlighted row
    newOnly: false,
    offline: "",              // message while polling fails
    loadedAt: null,           // Date of the last successful load or poll
    version: 0,
    sorted: null,
    sortedVersion: -1,
    marking: false,
    panelSig: "",
    panelShown: false,
    pollTimer: 0,
    railOpen: false,
    coLimit: CO_STEP,
    coQuery: "",
    placeLimit: PLACE_STEP,
    placeQuery: "",
    companyNames: new Map(),  // company id (string) -> name, remembered so a chosen company stays listed
    typeSig: "",
    groupSig: null,
    lastA: null,
    badge: -1,
    freshTimer: 0,
    picking: false,           // tick boxes are showing on every row
    lastPick: null,           // group_key ticked or unticked last (Shift+click takes the range from here)
    atsSig: null,
    zySig: null,
  };

  const F = {
    role: new Set(), group: new Set(), company: "", workplace: "", jobtype: "", expmin: "", expmax: "",
    expunstated: true, nosponsor: false, us: false, search: "",
    place: new Set(), posted: "", level: new Set(), ats: new Set(), zy: "",
  };

  const sel = new Set();     // group_keys of the ticked rows
  const nodes = new Map();   // list item key ("r:<group_key>", "d:<day>", "rule") -> element
  const ui = {};             // element references, filled in by buildPage
  const rail = { roleItems: new Map(), groupItems: new Map(), levelItems: new Map(), atsItems: new Map(), sections: {} };

  const $id = (id) => document.getElementById(id);
  const toNum = (v) => (v === "" || v === null || v === undefined ? null : (Number.isFinite(Number(v)) ? Number(v) : null));
  const listOf = (v) => (Array.isArray(v) ? v : (v === "" || v === null || v === undefined ? [] : [v]));
  const reducedMotion = () => window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const zyEntries = (r) => (Z ? Z.entriesFor(r) : []);

  // ================================================================================================ filters

  function resetFilterState() {
    F.role = new Set(); F.group = new Set(); F.company = ""; F.workplace = ""; F.jobtype = "";
    F.expmin = ""; F.expmax = ""; F.expunstated = true; F.nosponsor = false; F.us = false; F.search = "";
    F.place = new Set(); F.posted = ""; F.level = new Set(); F.ats = new Set(); F.zy = "";
  }

  /** What is stored in /api/ui-state (same keys as the old page; role and group are lists now). */
  function readFilters() {
    return {
      role: [...F.role], group: [...F.group], company: F.company, workplace: F.workplace, jobtype: F.jobtype,
      expmin: F.expmin, expmax: F.expmax, expunstated: F.expunstated, nosponsor: F.nosponsor, us: F.us, search: F.search,
      place: [...F.place], posted: F.posted, level: [...F.level], ats: [...F.ats], zy: F.zy,
    };
  }

  function expString(v) {
    const n = toNum(v);
    return n === null || n < 0 ? "" : String(Math.floor(n));
  }

  /** Puts saved filters into F. Needs the rows loaded: a saved group, company or type that no longer exists is dropped
   *  (the old page did the same by keeping "Any"). Old scalar role/group/company values are accepted. */
  function restoreFilters(saved) {
    const s = saved || {};
    const groups = new Set(); const companies = new Set(); const types = new Set(); const systems = new Set();
    for (const r of feed.rows.values()) {
      for (const g of r.company_groups || []) groups.add(g);
      companies.add(String(r.company_id));
      if (r.employment_type) types.add(r.employment_type);
      systems.add(r.ats_type || "");
    }
    F.role = new Set(listOf(s.role).map(String).filter((x) => ROLES.includes(x)));
    F.group = new Set(listOf(s.group).map(String).filter((g) => groups.has(g)));
    const cid = s.company === null || s.company === undefined ? "" : String(s.company);
    F.company = companies.has(cid) ? cid : "";
    const wp = s.workplace === null || s.workplace === undefined ? "" : String(s.workplace);
    F.workplace = WORKPLACES.includes(wp) || wp === "not_stated" ? wp : "";
    const jt = s.jobtype === null || s.jobtype === undefined ? "" : String(s.jobtype);
    F.jobtype = types.has(jt) || jt === "not_stated" ? jt : "";
    F.expmin = expString(s.expmin);
    F.expmax = expString(s.expmax);
    F.expunstated = "expunstated" in s ? !!s.expunstated : true;
    F.nosponsor = !!s.nosponsor;
    F.us = !!s.us;
    F.search = typeof s.search === "string" ? s.search : "";
    // A saved place stays chosen even when no job is there right now (it is listed with a count of 0).
    F.place = new Set(listOf(s.place).map(String).filter((k) => /^[sc]:[A-Z-]{2}(:|$)/.test(k)).slice(0, 40));
    const posted = s.posted === null || s.posted === undefined ? "" : String(s.posted);
    F.posted = POSTED.some(([v]) => v === posted) ? posted : "";
    F.level = new Set(listOf(s.level).map(String).filter((x) => LEVELS.includes(x)));
    F.ats = new Set(listOf(s.ats).map(String).filter((x) => systems.has(x)));
    const zy = typeof s.zy === "string" ? s.zy : "";
    F.zy = Z && /^(unsent|sent|not:.{1,120})$/.test(zy) ? zy : "";
  }

  /** The moment a job counts as posted, in ms: its own posted date, else when the app first saw it. A date
   *  without a time of day (00:00:00 UTC) counts as the end of that day, so "posted today" is inside 24 hours. */
  function postedTime(r) {
    if (r._posted === undefined) {
      const raw = r.posted_at || r.first_seen_at || "";
      const t = Date.parse(raw);
      r._posted = Number.isNaN(t) ? Infinity : (r.posted_at && /T00:00:00(\.0+)?Z$/.test(raw) ? t + DAY_MS - 1000 : t);
    }
    return r._posted;
  }

  /** Level from the words of the title. Order matters: "Senior Staff Engineer" is staff, "Associate Director" is
   *  lead, "Software Engineer Intern" is intern. "Product Manager" itself is a role, not a level. */
  function levelOf(r) {
    if (r._level !== undefined) return r._level;
    const title = String(r.title || "");
    const t = " " + title.toLowerCase().replace(/[^a-z0-9]+/g, " ").replace(/\b(member of )?technical staff\b/g, " ") + " ";
    const numeral = /(?:^|\s)(I{1,3}|IV|V|[1-5])\s*(?:$|[,(\/|:–—-])/.exec(title);
    let level = "mid";
    if (/ (intern|interns|internship|co op|coop|apprentice|apprenticeship|trainee|working student|new grad|new graduate|graduate|early career|early in career|entry level|university grad) /.test(t)) level = "intern";
    else if (/ (director|vp|svp|evp|avp|vice president|head|chief|lead|leader) /.test(t)
      || / group product manager /.test(t)
      || / (?<!product |program |project |account |community |case |category |brand )managers? /.test(t)) level = "lead";
    else if (/ (staff|principal|distinguished) /.test(t)) level = "staff";
    else if (/ (senior|sr|snr) /.test(t)) level = "senior";
    else if (/ (junior|jr|associate|assoc) /.test(t)) level = "junior";
    else if (numeral) level = { I: "junior", 1: "junior", III: "senior", 3: "senior", IV: "staff", V: "staff", 4: "staff", 5: "staff" }[numeral[1]] || "mid";
    r._level = level;
    return level;
  }

  function isNew(r) {
    return !!feed.visitSince && !!r.first_seen_at && r.first_seen_at > feed.visitSince;
  }

  function compile() {
    const allRoles = ROLES.every((x) => F.role.has(x));
    return {
      us: F.us,
      roles: F.role.size && !allRoles ? F.role : null,
      groups: F.group.size ? F.group : null,
      company: F.company, workplace: F.workplace, jobtype: F.jobtype,
      lo: toNum(F.expmin), hi: toNum(F.expmax), expunstated: F.expunstated, nosponsor: F.nosponsor,
      words: F.search.toLowerCase().split(/\s+/).filter(Boolean),
      newOnly: feed.newOnly,
      places: F.place.size ? F.place : null,
      postedAfter: F.posted ? Date.now() - Number(F.posted) * DAY_MS : null,
      levels: F.level.size && F.level.size < LEVELS.length ? F.level : null,
      ats: F.ats.size ? F.ats : null,
      zy: F.zy, zyCid: F.zy.startsWith("not:") ? F.zy.slice(4) : "",
    };
  }

  /** Bit mask of the filters a row fails (0 = shown). Same rules as the old page's matches(). */
  function failBits(r, c) {
    let m = 0;
    if (r.us_person_hidden && !c.us) m |= B.US;
    if (c.roles && !c.roles.has(r.role)) m |= B.ROLE;
    if (c.groups && !(r.company_groups || []).some((g) => c.groups.has(g))) m |= B.GROUP;
    if (c.company && String(r.company_id) !== c.company) m |= B.COMPANY;
    if (c.workplace) {
      if (c.workplace === "not_stated" ? r.workplace : r.workplace !== c.workplace) m |= B.WORKPLACE;
    }
    if (c.jobtype) {
      if (c.jobtype === "not_stated" ? r.employment_type : r.employment_type !== c.jobtype) m |= B.JOBTYPE;
    }
    if (c.lo !== null || c.hi !== null) {
      if (r.min_years === null || r.min_years === undefined) {
        if (!c.expunstated) m |= B.EXP;
      } else if ((c.lo !== null && r.min_years < c.lo) || (c.hi !== null && r.min_years > c.hi)) m |= B.EXP;
    }
    if (c.nosponsor && r.sponsorship === "not_offered") m |= B.SPONSOR;
    if (c.words.length) {
      if (r._hay === undefined) r._hay = (r.title + " " + r.company_name + " " + (r.locations || []).join(" ")).toLowerCase();
      if (!c.words.every((w) => r._hay.includes(w))) m |= B.SEARCH;
    }
    if (c.newOnly && !isNew(r)) m |= B.NEW;
    if (c.places && !P.placesOf(r).some((k) => c.places.has(k))) m |= B.PLACE;
    if (c.postedAfter !== null && postedTime(r) < c.postedAfter) m |= B.POSTED;
    if (c.levels && !c.levels.has(levelOf(r))) m |= B.LEVEL;
    if (c.ats && !c.ats.has(r.ats_type || "")) m |= B.ATS;
    if (c.zy) {
      // a send that failed did not reach Zytheq: the job still counts as not sent
      const live = zyEntries(r).filter((e) => e.status !== "failed");
      const fails = c.zy === "unsent" ? live.length > 0 : (c.zy === "sent" ? live.length === 0 : live.some((e) => e.cid === c.zyCid));
      if (fails) m |= B.ZY;
    }
    return m;
  }

  function sortedRows() {
    if (feed.sorted && feed.sortedVersion === feed.version) return feed.sorted;
    feed.sorted = [...feed.rows.values()].sort((a, b) =>
      (a.first_seen_at < b.first_seen_at ? 1 : a.first_seen_at > b.first_seen_at ? -1 : b.id - a.id));
    feed.sortedVersion = feed.version;
    return feed.sorted;
  }

  /** One pass over the rows: the matching list, and for each rail facet the count it would match with every OTHER
   *  filter applied (so counts never jump when you tick the facet itself). */
  function analyze() {
    const c = compile();
    const sorted = sortedRows();
    const base = feed.held.size ? sorted.filter((r) => !feed.held.has(r.group_key)) : sorted;
    const matched = [];
    const counts = { role: new Map(), group: new Map(), company: new Map(), place: new Map(), level: new Map(), ats: new Map() };
    const places = new Set();
    const systems = new Set();
    const companies = new Map();
    const types = new Set();
    const groups = new Set();
    let newCount = 0; let usOk = 0; let matchedAll = 0;
    for (const r of base) {
      const m = failBits(r, c);
      const cid = String(r.company_id);
      companies.set(cid, r.company_name);
      feed.companyNames.set(cid, r.company_name);
      if (r.employment_type) types.add(r.employment_type);
      for (const g of r.company_groups || []) groups.add(g);
      if ((m & B.US) === 0) usOk += 1;
      const rest = m & ~B.NEW;
      if (rest === 0) {
        matchedAll += 1;
        if (isNew(r)) newCount += 1;
      }
      if (m === 0) matched.push(r);
      if (r.role && (m & ~B.ROLE) === 0) counts.role.set(r.role, (counts.role.get(r.role) || 0) + 1);
      if ((m & ~B.GROUP) === 0) for (const g of r.company_groups || []) counts.group.set(g, (counts.group.get(g) || 0) + 1);
      if ((m & ~B.COMPANY) === 0) counts.company.set(cid, (counts.company.get(cid) || 0) + 1);
      const here = P.placesOf(r);
      for (const k of here) places.add(k);
      if ((m & ~B.PLACE) === 0) for (const k of here) counts.place.set(k, (counts.place.get(k) || 0) + 1);
      if ((m & ~B.LEVEL) === 0) {
        const lv = levelOf(r);
        counts.level.set(lv, (counts.level.get(lv) || 0) + 1);
      }
      const sys = r.ats_type || "";
      systems.add(sys);
      if ((m & ~B.ATS) === 0) counts.ats.set(sys, (counts.ats.get(sys) || 0) + 1);
    }
    let heldMatching = 0;
    for (const k of feed.held) {
      const r = feed.rows.get(k);
      if (r && failBits(r, c) === 0) heldMatching += 1;
    }
    return { c, base, matched, counts, companies, places, types, groups, systems, newCount, usOk, matchedAll, heldMatching };
  }

  function badgeNewCount() {
    let n = 0;
    for (const r of feed.rows.values()) if (!r.us_person_hidden && isNew(r)) n += 1;
    return n;
  }

  /** The header badge and tab title follow what the feed itself holds (the server count is the same number, but
   *  this one moves the moment a poll brings a job in). */
  function syncBadge() {
    if (!feed.loaded) return;
    const n = badgeNewCount();
    if (n !== feed.badge) {
      feed.badge = n;
      J.setNewCount(n);
    }
  }

  // ================================================================================================ data

  function applyFeedPayload(data, replace) {
    if (replace) feed.rows.clear();
    for (const r of data.rows) feed.rows.set(r.group_key, r);
    if (!replace && data.keys && data.keys.length) {
      const live = new Set(data.keys);
      for (const k of [...feed.rows.keys()]) if (!live.has(k)) feed.rows.delete(k);
    }
    feed.stamp = data.stamp;
    feed.version += 1;
  }

  function memberTotal() {
    let n = 0;
    for (const r of feed.rows.values()) n += r.member_count || 1;
    return n;
  }

  function atTop() {
    return window.scrollY <= TOP_PX;
  }

  /** Applies a payload and works out which rows are new arrivals (not in the list before). Arrivals draw at once
   *  with a fade when the owner is at the top, otherwise they are held behind the "N new jobs" pill. */
  function mergePayload(data, replace) {
    const before = new Set(feed.rows.keys());
    applyFeedPayload(data, replace);
    feed.run = pickRun(data);
    for (const k of [...feed.held]) if (!feed.rows.has(k)) feed.held.delete(k);
    if (!feed.loaded) return;
    const top = atTop();
    for (const k of feed.rows.keys()) {
      if (before.has(k)) continue;
      if (top) addFresh(k); else feed.held.add(k);
    }
  }

  function pickRun(data) {
    const keys = ["run_id", "running", "next_run_at", "interval_minutes", "last_started_at", "last_finished_at",
      "last_duration_s", "last_deadline_hit", "first_look"];
    if (!("next_run_at" in data) && !("first_look" in data)) return feed.run;
    const out = {};
    for (const k of keys) out[k] = data[k];
    return out;
  }

  function addFresh(k) {
    feed.fresh.add(k);
    clearTimeout(feed.freshTimer);
    feed.freshTimer = setTimeout(() => feed.fresh.clear(), 2500);
  }

  async function loadFeed() {
    const data = await J.api("/api/feed");
    if (data) mergePayload(data, true);
    feed.loadedAt = new Date();
  }

  function setOffline(e) {
    if (!e) {
      if (feed.offline) { feed.offline = ""; paintNotice(); }
      return;
    }
    feed.offline = e.network ? "Can't reach the app." : "Couldn't refresh the feed (" + J.errorText(e) + ").";
    paintNotice();
  }

  async function pollFeed() {
    clearTimeout(feed.pollTimer);
    if (feed.loading) return;
    feed.loading = true;
    let delay = POLL_MS;
    try {
      const since = feed.stamp ? feed.stamp.last_change : "";
      const seen = feed.stamp ? "&count=" + encodeURIComponent(feed.stamp.count) : "";
      const data = await J.api("/api/changes?since=" + encodeURIComponent(since) + seen);
      if (data) {
        if (data.changed) {
          mergePayload(data, data.full);
          if (!data.full && memberTotal() !== data.stamp.count) {
            // something closed or moved between groups that the incremental update cannot see
            await loadFeed();
          }
          syncBadge();
          scheduleRender();
        } else {
          feed.run = pickRun(data);
          if (feed.panelShown) scheduleRender();
        }
        feed.loadedAt = new Date();
      }
      setOffline(null);
    } catch (e) {
      setOffline(e);
      delay = POLL_RETRY_MS;
    } finally {
      feed.loading = false;
      feed.pollTimer = setTimeout(pollFeed, delay);
    }
  }

  // ================================================================================================ rendering

  let rafId = 0;
  function scheduleRender() {
    if (rafId) return;
    rafId = requestAnimationFrame(() => { rafId = 0; render(); });
  }

  function render() {
    if (!feed.loaded) return;
    syncBadge();
    const a = analyze();
    feed.lastA = a;
    pruneSelection(a);
    updateRail(a);
    updateBar(a);
    renderList(a);
    updateDock(a);
    updatePill(a.heldMatching);
    paintHero();
    persistOrderSoon();
  }

  function onFiltersChanged() {
    feed.shown = PAGE_SIZE;
    feed.held.clear();
    J.visit.queueFilters(readFilters());
    scheduleRender();
  }

  // ---------------------------------------------------------------------------------------- rows

  function visitLabel() {
    const d = J.parseTime(feed.visitSince);
    if (!d) return "";
    return J.dayKey(d) === J.dayKey(new Date()) ? J.clock(d) : J.when(d);
  }

  function gutterTitle(r) {
    let t = "First seen " + J.whenLong(r.first_seen_at);
    if (r.posted_at) t += " · Posted " + J.fmtPosted(r.posted_at);
    return t;
  }

  function toggleLocs(key) {
    if (feed.expanded.has(key)) feed.expanded.delete(key); else feed.expanded.add(key);
    render();
  }

  function locationBits(r, locs, expanded, locsId) {
    if (!locs.length) {
      const t = r.location_status ? J.locationStatusName(r.location_status) : "";
      return t ? [el("span", { class: "job-loc muted-2", text: t })] : [];
    }
    const out = [el("span", { class: "job-loc", title: locs[0], text: locs[0] })];
    if (locs.length > 1) {
      out.push(el("button", {
        type: "button", class: "loc-more", "aria-expanded": expanded ? "true" : "false",
        "aria-controls": expanded ? locsId : null,
        "aria-label": (expanded ? "Hide" : "Show") + " all " + locs.length + " locations",
        dataset: { act: "locs" }, onclick: () => toggleLocs(r.group_key),
      }, expanded ? "Hide" : "+" + (locs.length - 1)));
    }
    return out;
  }

  function factCell(cls, label, text, node) {
    const known = !!text || !!node;
    const cell = el("div", { class: ["fact", cls, !known && "fact--unknown"] });
    if (node) cell.append(node);
    else if (text) cell.append(el("span", { class: "sr-only", text: label + ": " }), text);
    else cell.append(J.dash(label + " not stated"));
    return cell;
  }

  function makeRow(r) {
    const key = r.group_key;
    const isN = isNew(r);
    const locs = r.locations || [];
    const expanded = locs.length > 1 && feed.expanded.has(key);
    const locsId = "locs-" + r.id;
    const roleLabel = r.role ? J.roleName(r.role) : "";

    const title = J.extLink(r.url, r.title, {
      class: "job-title",
      children: [icon("external", { size: 12, class: "job-title__ext" }), el("span", { class: "sr-only", text: " (opens the posting in a new tab)" })],
    });
    title.dataset.act = "title";
    const line1 = el("div", { class: "job-row__line1" }, roleLabel ? el("span", { class: "sr-only", text: roleLabel + ": " }) : null, title);
    if (isN) line1.append(chips.newMark());
    if (r.ai_state === "pending") line1.append(chips.aiChecking());

    const line2 = el("div", { class: "job-row__line2" });
    if (r.role) {
      line2.append(el("span", {
        class: "role-tag", dataset: { role: r.role }, text: ROLE_SHORT[r.role] || roleLabel,
        title: roleLabel + (r.role_keyword ? (r.role_keyword.startsWith("ai: ") ? " · sorted by the AI" : ' · matched "' + r.role_keyword + '"') : ""),
      }));
    }
    line2.append(el("span", { class: "job-company", text: r.company_name }));
    for (const n of locationBits(r, locs, expanded, locsId)) line2.append(n);
    for (const g of r.company_groups || []) line2.append(chips.group(g));
    for (const f of chips.flags(r)) line2.append(f);
    const sentChip = Z ? Z.chip(Z.entriesFor(r)) : null;
    if (sentChip) line2.append(sentChip);

    const arrangement = factCell("fact--arr", "Arrangement", r.workplace ? J.workplaceName(r.workplace) : "");
    const type = factCell("fact--type", "Job type", r.employment_type ? J.employmentName(r.employment_type) : "");
    const exp = factCell("fact--exp", "Experience", J.experienceText(r.min_years, r.max_years));
    const visa = chips.visa(r.sponsorship);
    const visaCell = factCell("fact--visa", "Visa sponsorship", "", visa);
    const lead = [arrangement, type, exp].find((f) => !f.classList.contains("fact--unknown"));
    if (lead) lead.classList.add("fact--lead");

    const seenAt = J.parseTime(r.first_seen_at);
    const ageMin = seenAt ? (Date.now() - seenAt) / 60000 : Infinity;
    const gutter = el("time", {
      class: ["job-row__gutter", ageMin < 60 && "is-hot", ageMin >= 60 && ageMin < 1440 && "is-warm"],
      datetime: r.first_seen_at, title: gutterTitle(r),
    },
      el("span", { class: "sr-only", text: "First seen " }), el("span", { text: J.gutterTime(r.first_seen_at) }));
    const go = el("a", {
      class: "btn btn--quiet btn--icon job-row__go", href: "/job.html?id=" + encodeURIComponent(r.id), title: "Details",
      "aria-label": "Details: " + r.title, dataset: { act: "details" },
    }, icon("chevron-right"));

    // the tick box takes the place of the company tile while rows are being ticked (Select in the bar, or x)
    const box = el("input", { type: "checkbox", "aria-label": "Select: " + r.title, dataset: { act: "pick" } });
    box.checked = sel.has(key);
    box.addEventListener("click", (ev) => onPickClick(key, box, ev));
    const pick = el("label", {
      class: "row-pick", title: "Select (x). Shift+click takes everything in between.",
      onmousedown: (ev) => { if (ev.shiftKey) ev.preventDefault(); },     // no text selection on Shift+click
    }, box);

    const row = el("div", {
      class: ["job-row", "spot", isN && "is-new", feed.fresh.has(key) && "is-arriving", sel.has(key) && "is-picked"],
      tabindex: "-1", dataset: { key },
    }, gutter, J.monogram(r.company_name, { companyId: r.company_id }), pick, el("div", { class: "job-row__main" }, line1, line2),
    el("div", { class: "job-row__facts" }, arrangement, type, exp, visaCell), go);
    row._pick = box;
    if (expanded) {
      const ul = el("ul", { class: "job-row__locs", id: locsId });
      for (const l of locs) ul.append(el("li", { text: l }));
      row.append(ul);
    }
    return row;
  }

  function makeDay(text) {
    return el("h2", { class: "day-head", text });
  }

  function makeRule(count) {
    const since = visitLabel();
    return el("div", { class: "new-rule" },
      el("span", { class: "new-rule__dot", "aria-hidden": "true" }),
      el("span", { class: "new-rule__text", text: fmtNumber(count) + " new above" + (since ? " · since " + since : "") }),
      el("span", { class: "new-rule__line", "aria-hidden": "true" }),
      el("button", { type: "button", class: "btn btn--sm btn--quiet", onclick: markAllSeen }, icon("check"), "Mark all seen"));
  }

  function buildItems(a, shownRows, moreHidden) {
    const items = [];
    let day = null;
    shownRows.forEach((r, i) => {
      const dk = J.dayKey(r.first_seen_at);
      if (dk !== day) {
        day = dk;
        const text = J.dayHeading(r.first_seen_at);
        items.push({ key: "d:" + dk, sig: text, make: () => makeDay(text) });
      }
      const n = isNew(r);
      const expanded = (r.locations || []).length > 1 && feed.expanded.has(r.group_key);
      items.push({
        key: "r:" + r.group_key, row: r,
        sig: (n ? "n" : "o") + (expanded ? "x" : "c") + J.gutterTime(r.first_seen_at) + "|" + (Z ? Z.sig(r) : ""),
        make: () => makeRow(r),
      });
      const next = shownRows[i + 1];
      if (n && (next ? !isNew(next) : !moreHidden)) {
        const sig = a.newCount + "|" + visitLabel();
        items.push({ key: "rule", sig, make: () => makeRule(a.newCount) });
      }
    });
    return items;
  }

  /** Keyed update of #list: reuses elements whose data did not change, so scroll position, hover and focus survive. */
  function reconcile(items) {
    const list = ui.list;
    const used = new Set();
    let ref = list.firstElementChild;
    for (const it of items) {
      let node = nodes.get(it.key);
      if (node && (node._sig !== it.sig || node._row !== it.row)) {
        if (node === ref) ref = node.nextElementSibling;
        node.remove();
        node = null;
      }
      if (!node) {
        node = it.make();
        node._sig = it.sig;
        node._row = it.row;
        nodes.set(it.key, node);
      }
      used.add(it.key);
      if (node === ref) ref = ref.nextElementSibling;
      else list.insertBefore(node, ref);
    }
    for (const [k, n] of [...nodes]) {
      if (!used.has(k)) {
        if (n === ref) ref = n.nextElementSibling;
        n.remove();
        nodes.delete(k);
      }
    }
  }

  function renderList(a) {
    const hasRows = a.matched.length > 0;
    ui.head.hidden = !hasRows;
    ui.list.hidden = !hasRows;

    // remember which control inside the list has focus: its element may be replaced below
    const ae = document.activeElement;
    let restore = null;
    if (ae && ui.list.contains(ae)) {
      const row = ae.closest(".job-row");
      if (row) restore = { key: row.dataset.key, act: ae === row ? "" : (ae.dataset.act || "") };
    }

    if (!hasRows) {
      reconcile([]);
      feed.cursor = null;
      showPanel(describeState(a));
      ui.more.hidden = true;
      return;
    }
    showPanel(null);
    const shownRows = a.matched.slice(0, feed.shown);
    reconcile(buildItems(a, shownRows, a.matched.length > shownRows.length));
    if (feed.cursor && !nodes.has("r:" + feed.cursor)) feed.cursor = null;
    if (feed.cursor) {
      const cn = nodes.get("r:" + feed.cursor);
      if (cn && !cn.classList.contains("is-cursor")) cn.classList.add("is-cursor");
    }
    for (const [k, n] of nodes) if (k.startsWith("r:") && k !== "r:" + feed.cursor) n.classList.remove("is-cursor");
    syncPicks();

    if (restore) {
      const n = nodes.get("r:" + restore.key);
      if (n) {
        const target = restore.act ? n.querySelector('[data-act="' + restore.act + '"]') : n;
        const t = target || n;
        if (document.activeElement !== t) t.focus({ preventScroll: true });
      }
    }

    const remaining = a.matched.length - shownRows.length;
    ui.more.hidden = remaining <= 0;
    if (remaining > 0) {
      ui.moreBtn.textContent = "Show " + Math.min(PAGE_SIZE, remaining) + " more (" + fmtNumber(remaining) + " not shown)";
      if (io) { io.unobserve(ui.more); io.observe(ui.more); }
    }
  }

  // ---------------------------------------------------------------------------------------- states

  function intervalText(d) {
    const n = d && Number(d.interval_minutes);
    if (!n) return "";
    return Number.isInteger(n) ? String(n) : n.toFixed(1);
  }

  /** What replaces the list when it is empty (plan 6.5). Returns a plain object; showPanel draws it. */
  function describeState(a) {
    if (a.matched.length > 0) return null;
    const snap = J.getStatus();
    const d = snap && snap.data ? snap.data : feed.run;
    if (a.base.length === 0) {
      const fl = d && d.first_look;
      if (fl && fl.total > 0 && fl.done < fl.total) {
        let next = "";
        if (d.running) next = "A check is running right now.";
        else if (d.next_run_at) next = "The next check is in " + J.untilText(d.next_run_at) + ".";
        return {
          kind: "first_look", title: "Taking a first look at your companies",
          text: fmtNumber(fl.done) + " of " + fmtNumber(fl.total) + " done. Jobs that already exist are recorded quietly and not shown. " +
            "New ones will appear here as companies publish them.",
          done: fl.done, total: fl.total, next,
        };
      }
      const total = d && d.first_look ? d.first_look.total : 0;
      const every = intervalText(d);
      let text = total > 0 ? fmtNumber(total) + " companies are being checked" : "Companies are being checked";
      text += every ? " every " + every + " minutes." : ".";
      if (d && d.running) text += " A check is running now.";
      else if (d && d.last_finished_at) text += " The last check was " + J.ago(d.last_finished_at) + ".";
      else text += " No check has finished yet.";
      return { kind: "none_yet", title: "No matching jobs yet", text };
    }
    if (feed.newOnly && a.matchedAll > 0) {
      const since = visitLabel();
      return { kind: "no_new", title: "No new jobs", text: "Nothing new has appeared since your last visit" + (since ? " at " + since : "") + "." };
    }
    const hidden = Math.max(a.usOk - a.matchedAll, 0);
    return { kind: "no_match", title: "No jobs match these filters", text: plural(hidden, "job") + (hidden === 1 ? " is" : " are") + " hidden by them." };
  }

  function buildPanel(v) {
    const root = el("div", { class: "empty feed-empty" });
    root.append(icon(v.kind === "first_look" ? "clock" : (v.kind === "no_match" ? "filter" : "info"), { size: 24 }));
    root.append(el("h2", { class: "empty__title", text: v.title }), el("p", { class: "empty__text", text: v.text }));
    if (v.kind === "first_look") {
      const wrap = el("div", { class: "feed-empty__progress" }, J.progress({ value: v.done, max: v.total, label: "First look progress" }));
      root.append(wrap);
      if (v.next) root.append(el("p", { class: "empty__text muted-2", text: v.next }));
    }
    if (v.kind === "no_match") {
      root.append(el("button", { type: "button", class: "btn", onclick: resetFilters }, icon("undo"), "Reset filters"));
    }
    if (v.kind === "no_new") {
      root.append(el("button", { type: "button", class: "btn", onclick: () => setNewOnly(false) }, "Show all jobs"));
    }
    return root;
  }

  function showPanel(view) {
    if (!view) {
      if (feed.panelSig !== "") clear(ui.state);
      ui.state.removeAttribute("aria-busy");
      feed.panelSig = "";
      feed.panelShown = false;
      return;
    }
    const sig = JSON.stringify(view);
    ui.state.removeAttribute("aria-busy");
    if (sig !== feed.panelSig) {
      clear(ui.state).append(buildPanel(view));
      feed.panelSig = sig;
    }
    feed.panelShown = true;
  }

  function showSkeleton() {
    clear(ui.state).append(J.skeletonRows(6));
    ui.state.setAttribute("aria-busy", "true");
    feed.panelSig = "skeleton";
  }

  function showBootError(e) {
    ui.head.hidden = true;
    ui.list.hidden = true;
    ui.more.hidden = true;
    ui.state.removeAttribute("aria-busy");
    const msg = J.errorText(e);
    clear(ui.state).append(el("div", { class: "empty feed-empty" },
      icon("alert", { size: 24 }),
      el("h2", { class: "empty__title", text: "The feed did not load" }),
      el("p", { class: "empty__text", text: msg }),
      el("button", { type: "button", class: "btn", onclick: () => { showSkeleton(); start(); } }, icon("refresh"), "Try again")));
    feed.panelSig = "error";
  }

  function paintNotice() {
    clear(ui.notice);
    if (!feed.offline) {
      ui.list.classList.remove("is-stale");
      return;
    }
    const at = feed.loadedAt ? J.clock(feed.loadedAt) : "";
    ui.notice.append(el("div", { class: "banner banner--problem", role: "status" }, icon("alert"),
      el("span", { text: feed.offline + (at ? " Showing what was loaded at " + at + "." : "") })));
    ui.list.classList.add("is-stale");
  }

  // ---------------------------------------------------------------------------------------- toolbar, pill

  function updateBar(a) {
    const shown = a.matched.length;
    ui.count.textContent = shown === a.usOk ? plural(shown, "job") : fmtNumber(shown) + " of " + plural(a.usOk, "job");
    ui.viewAll.setAttribute("aria-pressed", feed.newOnly ? "false" : "true");
    ui.viewNew.setAttribute("aria-pressed", feed.newOnly ? "true" : "false");
    ui.newBadge.textContent = fmtNumber(a.newCount);
    ui.seen.hidden = feed.badge <= 0;
    ui.exportBtn.disabled = shown === 0;
    const showZy = !!Z && Z.visible();
    ui.zyBtn.hidden = !showZy;
    if (showZy) {
      const zc = Z.state.counts;
      const n = zc.failed || zc.waiting;
      ui.zyBadge.hidden = !n;
      ui.zyBadge.textContent = fmtNumber(n);
      ui.zyBtn.dataset.state = zc.failed ? "failed" : (zc.waiting ? "waiting" : (Z.state.problem ? "failed" : "ok"));
      ui.zyBtn.title = zc.failed ? plural(zc.failed, "send") + " to Zytheq failed"
        : (zc.waiting ? plural(zc.waiting, "send") + " to Zytheq waiting" : (Z.state.problem || "What was sent to Zytheq"));
    }
  }

  function updatePill(n) {
    if (n <= 0) {
      if (ui.pill) { ui.pill.remove(); ui.pill = null; }
      return;
    }
    const text = plural(n, "new job");
    if (!ui.pill) {
      ui.pill = el("button", { type: "button", class: "new-pill", onclick: showHeld }, icon("arrow-up"), el("span", { class: "new-pill__text" }));
      ui.pillHost.append(ui.pill);
    }
    ui.pill.querySelector(".new-pill__text").textContent = text;
  }

  function releaseHeld(animate) {
    if (!feed.held.size) return;
    for (const k of feed.held) if (animate) addFresh(k);
    feed.held.clear();
  }

  function showHeld() {
    releaseHeld(true);
    render();
    window.scrollTo({ top: 0, behavior: reducedMotion() ? "auto" : "smooth" });
  }

  function onScroll() {
    if (feed.held.size && window.scrollY <= TOP_PX / 2) {
      releaseHeld(true);
      scheduleRender();
    }
  }

  function setNewOnly(on) {
    feed.newOnly = !!on;
    feed.shown = PAGE_SIZE;
    render();
  }

  async function markAllSeen() {
    if (feed.marking) return;
    feed.marking = true;
    try {
      feed.visitSince = await J.visit.markAllSeen();
      feed.newOnly = false;
      feed.badge = -1;
      render();
      J.toast("All jobs marked as seen.", { kind: "good" });
    } catch (e) {
      J.toast("Could not mark jobs as seen: " + J.errorText(e), { kind: "problem" });
    } finally {
      feed.marking = false;
    }
  }

  // ================================================================================================ ticking rows

  /** The selection never holds a row the filters no longer show: what is ticked is what you can see ticked. */
  function pruneSelection(a) {
    if (!sel.size) return;
    const live = new Set();
    for (const r of a.matched) if (sel.has(r.group_key)) live.add(r.group_key);
    if (live.size === sel.size) return;
    sel.clear();
    for (const k of live) sel.add(k);
  }

  function syncPicks() {
    for (const [k, n] of nodes) {
      if (!k.startsWith("r:")) continue;
      const on = sel.has(k.slice(2));
      n.classList.toggle("is-picked", on);
      if (n._pick && n._pick.checked !== on) n._pick.checked = on;
    }
  }

  function setPick(key, on) {
    if (on) sel.add(key); else sel.delete(key);
  }

  function onPickClick(key, box, ev) {
    const on = box.checked;
    if (ev.shiftKey && feed.lastPick && feed.lastPick !== key) {
      const keys = renderedKeys();
      const from = keys.indexOf(feed.lastPick);
      const to = keys.indexOf(key);
      if (from !== -1 && to !== -1) for (let i = Math.min(from, to); i <= Math.max(from, to); i += 1) setPick(keys[i], on);
    }
    setPick(key, on);
    feed.lastPick = key;
    scheduleRender();
  }

  function togglePick(key) {
    if (!key || !feed.rows.has(key)) return;
    setPick(key, !sel.has(key));
    feed.lastPick = key;
    render();
  }

  function endPicking() {
    sel.clear();
    feed.picking = false;
    feed.lastPick = null;
    render();
  }

  function togglePicking() {
    if (feed.picking || sel.size) { endPicking(); return; }
    feed.picking = true;
    render();
  }

  function selectAllShown() {
    const a = feed.lastA;
    if (!a) return;
    for (const r of a.matched) sel.add(r.group_key);
    feed.picking = true;
    render();
  }

  /** The ticked rows, in the order the feed shows them. */
  function selectedRows() {
    const a = feed.lastA;
    return a ? a.matched.filter((r) => sel.has(r.group_key)) : [];
  }

  /** Which posting of a row is sent. A row can stand for the same job in several places: with the Location filter
   *  on, the posting in a chosen place goes; otherwise the row's own (the one its title links to). */
  function postingFor(r) {
    if (!F.place.size || !Array.isArray(r.members) || r.members.length < 2 || typeof P.keysOfLocation !== "function") return r.id;
    for (const m of r.members) {
      const locs = Array.isArray(m && m[2]) ? m[2] : [];
      if (locs.some((loc) => P.keysOfLocation(loc, "").some((k) => F.place.has(k)))) return m[0];
    }
    return r.id;
  }

  function sendSelected() {
    if (!Z) return;
    const rows = selectedRows();
    if (!rows.length) return;
    Z.openSend(rows.map((r) => ({ id: postingFor(r), title: r.title, company: r.company_name, entries: Z.entriesFor(r) })),
      { onSent: endPicking });
  }

  function exportSelected() {
    const rows = selectedRows();
    if (!rows.length || !window.JobsExport) return;
    window.JobsExport.open(rows, exportContext("the jobs you ticked"));
  }

  /** The bar at the bottom of the window while rows are being ticked. */
  function buildDock() {
    ui.dockCount = el("span", { class: "dock__count", "aria-live": "polite", "aria-atomic": "true" });
    ui.dockAll = el("button", { type: "button", class: "btn btn--sm btn--quiet", onclick: selectAllShown });
    ui.dockClear = el("button", { type: "button", class: "btn btn--sm btn--quiet", title: "Esc", onclick: endPicking }, "Clear");
    ui.dockExport = el("button", { type: "button", class: "btn btn--sm btn--quiet", hidden: !window.JobsExport, onclick: exportSelected },
      icon("download"), "Export");
    ui.dockSend = el("button", { type: "button", class: "btn btn--sm btn--primary", hidden: !Z, onclick: sendSelected },
      icon("send"), "Send to Zytheq");
    ui.dock = el("div", { class: "dock", role: "region", "aria-label": "Ticked jobs", hidden: true },
      ui.dockCount, ui.dockAll, ui.dockClear, el("span", { class: "dock__rule", "aria-hidden": "true" }), ui.dockExport, ui.dockSend);
    document.body.append(ui.dock);
  }

  function updateDock(a) {
    const n = sel.size;
    const on = feed.picking || n > 0;
    ui.dock.hidden = !on;
    if (on) document.documentElement.dataset.dock = "on"; else delete document.documentElement.dataset.dock;
    ui.list.classList.toggle("is-picking", on);
    ui.selectBtn.setAttribute("aria-pressed", on ? "true" : "false");
    if (!on) return;
    const total = a.matched.length;
    ui.dockCount.textContent = n ? fmtNumber(n) + " selected" : "Tick the jobs you want";
    ui.dockAll.hidden = total === 0 || n >= total;
    ui.dockAll.textContent = "Select all " + fmtNumber(total);
    ui.dockClear.textContent = n ? "Clear" : "Done";
    ui.dockExport.disabled = n === 0;
    ui.dockSend.disabled = n === 0;
  }

  // ================================================================================================ hero

  const RING_R = 25;
  const RING_C = 2 * Math.PI * RING_R;

  function svgEl(tag, attrs) {
    const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const k of Object.keys(attrs)) n.setAttribute(k, attrs[k]);
    return n;
  }

  /** The band above the list: what is new, and a ring counting down to the next check. */
  function buildHero() {
    const ring = svgEl("svg", { class: "ring", viewBox: "0 0 60 60", width: "60", height: "60", "aria-hidden": "true", focusable: "false" });
    const grad = svgEl("linearGradient", { id: "ring-grad", x1: "0", y1: "0", x2: "1", y2: "1" });
    grad.append(svgEl("stop", { offset: "0", "stop-color": "#FFD9A0" }), svgEl("stop", { offset: "0.5", "stop-color": "#FF8F45" }),
      svgEl("stop", { offset: "1", "stop-color": "#FF5A6E" }));
    const defs = svgEl("defs", {});
    defs.append(grad);
    ui.ringBar = svgEl("circle", {
      class: "ring__bar", cx: "30", cy: "30", r: String(RING_R), fill: "none", "stroke-width": "4", "stroke-linecap": "round",
      stroke: "url(#ring-grad)", "stroke-dasharray": RING_C.toFixed(2), "stroke-dashoffset": RING_C.toFixed(2),
    });
    ring.append(defs, svgEl("circle", { class: "ring__track", cx: "30", cy: "30", r: String(RING_R), fill: "none", "stroke-width": "4" }), ui.ringBar);

    ui.heroDate = el("span", { class: "hero__date" });
    ui.heroTitle = el("h2", { class: "hero__title" });
    ui.heroSub = el("p", { class: "hero__sub" });
    ui.nextLabel = el("span", { class: "hero__next-label", text: "Next check in" });
    ui.nextValue = el("span", { class: "hero__next-value", text: "--:--" });
    ui.nextSub = el("span", { class: "hero__next-sub" });
    ui.heroSide = el("a", { class: "hero__side spot", href: "/health.html", title: "Open Health" }, ring,
      el("span", { class: "hero__next" }, ui.nextLabel, ui.nextValue, ui.nextSub));
    ui.hero = el("section", { class: "hero", "aria-label": "Summary" },
      el("div", { class: "hero__main" },
        el("p", { class: "hero__eyebrow" }, el("span", { class: "live-dot", "aria-hidden": "true" }), ui.heroDate),
        ui.heroTitle, ui.heroSub),
      ui.heroSide);
    document.querySelector(".feed-layout").before(ui.hero);
    paintHero();
    tickHero();
    setInterval(tickHero, 1000);
  }

  function heroTitle(...parts) {
    clear(ui.heroTitle);
    for (const p of parts) ui.heroTitle.append(p);
  }

  function paintHero() {
    if (!ui.hero) return;
    ui.heroDate.textContent = new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
    if (!feed.loaded) {
      heroTitle("Reading the ", el("em", { text: "wire" }));
      ui.heroSub.textContent = "";
      return;
    }
    let total = 0;
    for (const r of feed.rows.values()) if (!r.us_person_hidden) total += 1;
    const n = Math.max(feed.badge, 0);
    const since = visitLabel();
    const snap = J.getStatus();
    const d = snap && snap.data ? snap.data : feed.run;
    const fl = d && d.first_look;
    if (n > 0) {
      heroTitle(el("span", { class: "hero__num", text: fmtNumber(n) }), " ", el("em", { text: "new" }), n === 1 ? " job" : " jobs");
      ui.heroSub.textContent = "since your last visit" + (since ? " at " + since : "") + " · " + plural(total, "open match", "open matches") + " in all";
    } else if (total > 0) {
      heroTitle("All ", el("em", { text: "caught up" }));
      ui.heroSub.textContent = plural(total, "open match", "open matches") + " · nothing new" + (since ? " since " + since : "");
    } else if (fl && fl.total > 0 && fl.done < fl.total) {
      heroTitle("Taking a ", el("em", { text: "first look" }));
      ui.heroSub.textContent = fmtNumber(fl.done) + " of " + fmtNumber(fl.total) + " companies read so far. New jobs appear here as they are published.";
    } else {
      heroTitle("Nothing ", el("em", { text: "yet" }));
      ui.heroSub.textContent = "New matching jobs appear here within minutes of being published.";
    }
  }

  function tickHero() {
    if (!ui.hero) return;
    const snap = J.getStatus();
    const d = snap && snap.data ? snap.data : feed.run;
    let label = "Next check"; let value = "--:--"; let sub = ""; let progress = 0; let running = false;
    if (snap && !snap.reachable) {
      label = "Offline"; sub = "can't reach the app";
    } else if (d && d.running) {
      running = true; label = "Checking now"; value = "live"; progress = 0.28;
      sub = d.first_look && d.first_look.done < d.first_look.total ? "first look: " + fmtNumber(d.first_look.done) + " of " + fmtNumber(d.first_look.total) : "reading company sites";
    } else if (d && d.next_run_at) {
      const next = J.parseTime(d.next_run_at);
      const ms = next ? next - Date.now() : 0;
      const span = (Number(d.interval_minutes) || 15) * 60000;
      label = "Next check in";
      if (ms > 0) {
        const s = Math.round(ms / 1000);
        value = String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0");
        progress = Math.min(Math.max(1 - ms / span, 0), 1);
      } else {
        value = "due"; progress = 1;
      }
      if (d.last_finished_at) sub = "last one " + J.ago(d.last_finished_at) + (d.last_duration_s ? " · took " + J.fmtDuration(d.last_duration_s) : "");
    }
    ui.heroSide.classList.toggle("is-running", running);
    if (ui.nextLabel.textContent !== label) ui.nextLabel.textContent = label;
    if (ui.nextValue.textContent !== value) ui.nextValue.textContent = value;
    if (ui.nextSub.textContent !== sub) ui.nextSub.textContent = sub;
    ui.ringBar.setAttribute("stroke-dashoffset", (RING_C * (1 - progress)).toFixed(2));
  }

  // ================================================================================================ rail

  function tickItem(opts) {
    const input = el("input", { type: "checkbox" });
    input.addEventListener("change", () => opts.onToggle(input.checked));
    const count = el("span", { class: "tick__count", text: "0" });
    const label = el("label", { class: "tick", dataset: opts.role ? { role: opts.role } : {} }, input,
      opts.role ? el("span", { class: "role-dot", dataset: { role: opts.role }, "aria-hidden": "true" }) : null,
      el("span", { class: "tick__name", text: opts.label }), count);
    return {
      el: label,
      set(n, checked) {
        count.textContent = fmtNumber(n);
        label.classList.toggle("is-zero", n === 0);
        label.classList.toggle("is-on", checked);
        input.checked = checked;
      },
    };
  }

  function section(title, ...kids) {
    const dot = el("span", { class: "rail-sec__dot", hidden: true, "aria-hidden": "true" });
    const sr = el("span", { class: "sr-only" });
    const root = el("section", { class: "rail-sec" },
      el("h2", { class: "rail-sec__title" }, title, dot, sr),
      el("div", { role: "group", "aria-label": title }, ...kids));
    return { el: root, set(on) { dot.hidden = !on; sr.textContent = on ? " (filter on)" : ""; } };
  }

  function checkLine(id, text, checked, onChange) {
    const input = el("input", { type: "checkbox", id });
    input.checked = checked;
    input.addEventListener("change", () => onChange(input.checked));
    return { input, el: el("label", { class: "check check--block" }, input, el("span", { text })) };
  }

  function buildTypeSeg(extras) {
    const options = [{ value: "", label: "Any" },
      ...TYPE_MAIN.map((v) => ({ value: v, label: J.employmentName(v) })),
      ...extras.map((v) => ({ value: v, label: J.employmentName(v) })),
      { value: "not_stated", label: "Not stated" }];
    ui.segType = J.segmented({
      label: "Job type", options, value: F.jobtype, wrap: true, class: "seg--rail",
      onChange: (v) => { F.jobtype = v; onFiltersChanged(); },
    });
    clear(ui.typeHost).append(ui.segType.el);
  }

  function buildRail() {
    const body = $id("rail-body");

    ui.search = el("input", {
      id: "f-search", type: "search", autocomplete: "off", placeholder: "Search titles, companies, places",
      "aria-label": "Search titles, companies, places", "aria-keyshortcuts": "/",
    });
    ui.search.addEventListener("input", () => { F.search = ui.search.value; onFiltersChanged(); });
    const searchBox = el("label", { class: "search cmd-search" }, icon("search"), ui.search,
      el("span", { class: "kbd", "aria-hidden": "true", text: "/" }));

    // role
    const roleBox = el("div", { class: "tick-list" });
    for (const role of ROLES) {
      const item = tickItem({
        label: J.roleName(role), role,
        onToggle: (on) => { if (on) F.role.add(role); else F.role.delete(role); onFiltersChanged(); },
      });
      rail.roleItems.set(role, item);
      roleBox.append(item.el);
    }
    rail.sections.role = section("Role", roleBox);

    // group
    ui.groupBox = el("div", { class: "tick-list" });
    rail.sections.group = section("Group", ui.groupBox);

    // company
    ui.coSearch = el("input", { type: "search", autocomplete: "off", placeholder: "Find a company", "aria-label": "Find a company" });
    ui.coSearch.addEventListener("input", () => { feed.coQuery = ui.coSearch.value; feed.coLimit = CO_STEP; scheduleRender(); });
    ui.coList = el("div", { class: "co-list" });
    rail.sections.company = section("Company", el("label", { class: "search" }, icon("search"), ui.coSearch), ui.coList);

    // location: states with counts; typing in the box also finds cities
    ui.placeSearch = el("input", { type: "search", autocomplete: "off", placeholder: "Find a state or city", "aria-label": "Find a state or city" });
    ui.placeSearch.addEventListener("input", () => { feed.placeQuery = ui.placeSearch.value; feed.placeLimit = PLACE_STEP; scheduleRender(); });
    ui.placeList = el("div", { class: "co-list" });
    rail.sections.place = section("Location", el("label", { class: "search" }, icon("search"), ui.placeSearch), ui.placeList);

    // arrangement and job type
    ui.segWork = J.segmented({
      label: "Arrangement", wrap: true, class: "seg--rail", value: F.workplace,
      options: [{ value: "", label: "Any" }, { value: "remote", label: "Remote" }, { value: "hybrid", label: "Hybrid" },
        { value: "onsite", label: "On-site" }, { value: "not_stated", label: "Not stated" }],
      onChange: (v) => { F.workplace = v; onFiltersChanged(); },
    });
    rail.sections.workplace = section("Arrangement", ui.segWork.el);
    ui.typeHost = el("div", { class: "rail__seg" });
    rail.sections.jobtype = section("Job type", ui.typeHost);
    buildTypeSeg([]);

    // posted
    ui.segPosted = J.segmented({
      label: "Posted within", wrap: true, class: "seg--rail", value: F.posted,
      options: POSTED.map(([value, label]) => ({ value, label })),
      onChange: (v) => { F.posted = v; onFiltersChanged(); },
    });
    rail.sections.posted = section("Posted within", ui.segPosted.el);

    // level (read from the title)
    const levelBox = el("div", { class: "tick-list" });
    for (const level of LEVELS) {
      const item = tickItem({
        label: LEVEL_NAMES[level],
        onToggle: (on) => { if (on) F.level.add(level); else F.level.delete(level); onFiltersChanged(); },
      });
      rail.levelItems.set(level, item);
      levelBox.append(item.el);
    }
    rail.sections.level = section("Level", levelBox, el("p", { class: "rail__hint muted-2", text: "Read from the words of the job title." }));

    // source system (the job board a company uses) and what was sent to Zytheq: filled in by updateRail
    ui.atsBox = el("div", { class: "tick-list" });
    rail.sections.ats = section("Source system", ui.atsBox,
      el("p", { class: "rail__hint muted-2", text: "The job board a company uses. It decides how applying works." }));
    ui.zyHost = el("div", { class: "rail__seg" });
    rail.sections.zy = section("Zytheq", ui.zyHost);
    rail.sections.zy.el.hidden = true;

    // experience
    const numInput = (id, label, key) => {
      const n = el("input", { id, type: "number", min: "0", max: "40", inputmode: "numeric", "aria-label": label });
      n.addEventListener("input", () => { F[key] = n.value; onFiltersChanged(); });
      return n;
    };
    ui.expMin = numInput("f-expmin", "Years asked for, from", "expmin");
    ui.expMax = numInput("f-expmax", "Years asked for, to", "expmax");
    const unstated = checkLine("f-expunstated", "Include jobs that do not state it", true, (on) => { F.expunstated = on; onFiltersChanged(); });
    ui.expUnstated = unstated.input;
    rail.sections.exp = section("Experience",
      el("div", { class: "exp-row" }, el("span", { text: "From" }), ui.expMin, el("span", { text: "to" }), ui.expMax, el("span", { text: "years" })),
      unstated.el);

    // visa and flags
    const noSp = checkLine("f-nosponsor", "Hide jobs that offer no visa sponsorship", false, (on) => { F.nosponsor = on; onFiltersChanged(); });
    const us = checkLine("f-us", "Show jobs flagged US persons only", false, (on) => { F.us = on; onFiltersChanged(); });
    ui.noSponsor = noSp.input;
    ui.showUs = us.input;
    rail.sections.visa = section("Visa and flags", noSp.el, us.el);

    ui.reset = el("button", { type: "button", class: "btn btn--sm", id: "b-reset", onclick: resetFilters }, icon("undo"), "Reset filters");
    ui.reset.disabled = true;

    const keys = el("p", { class: "rail__keys muted-2" },
      el("span", { class: "kbd", text: "/" }), " search  ", el("span", { class: "kbd", text: "j" }), el("span", { class: "kbd", text: "k" }), " move  ",
      el("span", { class: "kbd", text: "Enter" }), " open  ", el("span", { class: "kbd", text: "d" }), " details  ", el("span", { class: "kbd", text: "n" }), " new only  ",
      el("span", { class: "kbd", text: "x" }), " select");

    const bar = $id("results-bar");
    bar.insertBefore(searchBox, ui.count);
    ui.roleBar = el("div", { class: "role-bar", role: "group", "aria-label": "Role" }, roleBox);
    bar.after(ui.roleBar);
    body.append(rail.sections.place.el, rail.sections.workplace.el, rail.sections.posted.el, rail.sections.level.el,
      rail.sections.exp.el, rail.sections.group.el, rail.sections.company.el, rail.sections.jobtype.el,
      rail.sections.ats.el, rail.sections.zy.el, rail.sections.visa.el, el("div", { class: "rail__foot" }, ui.reset), keys);

    $id("rail-done").addEventListener("click", () => setRailOpen(false, true));
  }

  /** Puts F into every rail control (after restoring saved filters or a reset). */
  function syncRailFromState() {
    ui.search.value = F.search;
    ui.expMin.value = F.expmin;
    ui.expMax.value = F.expmax;
    ui.expUnstated.checked = F.expunstated;
    ui.noSponsor.checked = F.nosponsor;
    ui.showUs.checked = F.us;
    ui.segWork.set(F.workplace);
    ui.segType.set(F.jobtype);
    ui.segPosted.set(F.posted);
    ui.coSearch.value = feed.coQuery;
    ui.placeSearch.value = feed.placeQuery;
  }

  function resetFilters() {
    resetFilterState();
    feed.coQuery = "";
    feed.coLimit = CO_STEP;
    feed.placeQuery = "";
    feed.placeLimit = PLACE_STEP;
    syncRailFromState();
    onFiltersChanged();
  }

  function activeFacets() {
    const roles = F.role.size > 0 && !ROLES.every((r) => F.role.has(r));
    return {
      search: F.search.trim() !== "",
      role: roles, group: F.group.size > 0, company: F.company !== "", workplace: F.workplace !== "",
      jobtype: F.jobtype !== "", exp: F.expmin !== "" || F.expmax !== "" || F.expunstated === false,
      visa: F.nosponsor || F.us,
      place: F.place.size > 0, posted: F.posted !== "", level: F.level.size > 0 && F.level.size < LEVELS.length,
      ats: F.ats.size > 0, zy: F.zy !== "",
    };
  }

  /** The Source system list: every job board the loaded jobs come from, by name. */
  function updateSystemList(a) {
    const present = [...new Set([...a.systems, ...F.ats])].sort((x, y) => J.atsName(x).localeCompare(J.atsName(y)));
    rail.sections.ats.el.hidden = present.length < 2 && F.ats.size === 0;
    const sig = present.join("|");
    if (sig !== feed.atsSig) {
      feed.atsSig = sig;
      rail.atsItems.clear();
      clear(ui.atsBox);
      for (const sys of present) {
        const item = tickItem({
          label: J.atsName(sys),
          onToggle: (on) => { if (on) F.ats.add(sys); else F.ats.delete(sys); onFiltersChanged(); },
        });
        rail.atsItems.set(sys, item);
        ui.atsBox.append(item.el);
      }
    }
    for (const [sys, item] of rail.atsItems) item.set(a.counts.ats.get(sys) || 0, F.ats.has(sys));
  }

  /** The Zytheq choice: any / not sent / sent, and with two or more people "not to <name>". Hidden until Zytheq
   *  is set up or something was sent. */
  function updateZyRail() {
    const on = !!Z && (Z.visible() || F.zy !== "");
    rail.sections.zy.el.hidden = !on;
    if (!on) return;
    const people = Z.people();
    const named = people.length > 1 ? people : [];          // "Not to <name>" only says something with two or more
    // a saved "not to" choice for someone who is not offered (one person only, or no longer listed) stays offered
    const extra = F.zy.startsWith("not:") && !named.some((p) => "not:" + p.id === F.zy) ? F.zy : "";
    const sig = people.map((p) => p.id + "=" + p.name).join("|") + "||" + extra;
    if (sig === feed.zySig) {
      if (ui.segZy && ui.segZy.get() !== F.zy) ui.segZy.set(F.zy);
      return;
    }
    feed.zySig = sig;
    const options = [{ value: "", label: "Any" }, { value: "unsent", label: "Not sent" }, { value: "sent", label: "Sent" }];
    for (const p of named) options.push({ value: "not:" + p.id, label: "Not to " + p.name });
    if (extra) {
      const known = people.find((p) => "not:" + p.id === extra);
      options.push({ value: extra, label: "Not to " + (known ? known.name : extra.slice(4)) });
    }
    const hadFocus = ui.zyHost.contains(document.activeElement);
    ui.segZy = J.segmented({
      label: "Sent to Zytheq", options, value: F.zy, wrap: true, class: "seg--rail",
      onChange: (v) => { F.zy = v; onFiltersChanged(); },
    });
    clear(ui.zyHost).append(ui.segZy.el);
    const stop = hadFocus ? ui.segZy.el.querySelector('[tabindex="0"]') : null;
    if (stop) stop.focus({ preventScroll: true });
  }

  function updateGroupList(a) {
    const extra = [...new Set([...a.groups, ...F.group])].filter((g) => !GROUP_ORDER.includes(g)).sort();
    const present = GROUP_ORDER.filter((g) => a.groups.has(g) || F.group.has(g)).concat(extra);
    const sig = present.join("|");
    if (sig !== feed.groupSig) {
      feed.groupSig = sig;
      rail.groupItems.clear();
      clear(ui.groupBox);
      if (!present.length) ui.groupBox.append(el("p", { class: "rail__none muted-2", text: "No groups yet." }));
      for (const g of present) {
        const item = tickItem({
          label: J.groupName(g),
          onToggle: (on) => { if (on) F.group.add(g); else F.group.delete(g); onFiltersChanged(); },
        });
        rail.groupItems.set(g, item);
        ui.groupBox.append(item.el);
      }
    }
    for (const [g, item] of rail.groupItems) item.set(a.counts.group.get(g) || 0, F.group.has(g));
  }

  function updateCompanyList(a) {
    const q = feed.coQuery.trim().toLowerCase();
    const entry = (id) => ({ id, name: a.companies.get(id) || feed.companyNames.get(id) || "Company " + id, n: a.counts.company.get(id) || 0 });
    let items = [...a.companies.keys()].map(entry);
    items.sort((x, y) => (y.n - x.n) || x.name.localeCompare(y.name));
    if (q) items = items.filter((x) => x.name.toLowerCase().includes(q));
    const others = items.filter((x) => x.id !== F.company);
    const visible = others.slice(0, feed.coLimit);
    if (F.company) visible.unshift(entry(F.company));

    const ae = document.activeElement;
    const focusId = ae && ui.coList.contains(ae) && ae.dataset ? ae.dataset.id : null;
    const list = clear(ui.coList);
    if (!visible.length) {
      list.append(el("p", { class: "rail__none muted-2", text: q ? "No company matches." : "No companies yet." }));
    }
    for (const it of visible) {
      list.append(el("button", {
        type: "button", class: ["co-item", it.n === 0 && "is-zero"], "aria-pressed": it.id === F.company ? "true" : "false",
        dataset: { id: it.id }, onclick: () => { F.company = F.company === it.id ? "" : it.id; onFiltersChanged(); },
      }, el("span", { class: "co-item__name", text: it.name }), el("span", { class: "tick__count", text: fmtNumber(it.n) })));
    }
    if (others.length > feed.coLimit) {
      list.append(el("button", {
        type: "button", class: "link-btn co-more", dataset: { id: "more" },
        text: "Show " + Math.min(CO_STEP, others.length - feed.coLimit) + " more",
        onclick: () => { feed.coLimit += CO_STEP; scheduleRender(); },
      }));
    }
    if (focusId) {
      const t = Array.from(list.children).find((n) => n.dataset && n.dataset.id === focusId);
      if (t && document.activeElement !== t) t.focus({ preventScroll: true });
    }
  }

  /** The Location list: the chosen places first, then states by number of jobs. With text in the box it lists the
   *  states and cities whose name contains it (or whose state code it is: "tx" finds Texas and its cities). */
  function updatePlaceList(a) {
    const q = feed.placeQuery.trim().toLowerCase();
    const entry = (key) => ({ key, name: P.label(key), n: a.counts.place.get(key) || 0 });
    let items = [...a.places].filter((key) => !F.place.has(key));
    items = q ? items.filter((key) => P.label(key).toLowerCase().includes(q) || P.stateCode(key).toLowerCase() === q)
      : items.filter(P.isState);
    items = items.map(entry).sort((x, y) => (y.n - x.n) || x.name.localeCompare(y.name));
    const chosen = [...F.place].map(entry).sort((x, y) => x.name.localeCompare(y.name));
    const visible = chosen.concat(items.slice(0, feed.placeLimit));

    const ae = document.activeElement;
    const focusId = ae && ui.placeList.contains(ae) && ae.dataset ? ae.dataset.id : null;
    const list = clear(ui.placeList);
    if (!visible.length) {
      list.append(el("p", { class: "rail__none muted-2", text: q ? "No state or city matches." : "No places yet." }));
    }
    for (const it of visible) {
      const on = F.place.has(it.key);
      list.append(el("button", {
        type: "button", class: ["co-item", it.n === 0 && "is-zero"], "aria-pressed": on ? "true" : "false",
        dataset: { id: it.key },
        onclick: () => { if (F.place.has(it.key)) F.place.delete(it.key); else F.place.add(it.key); onFiltersChanged(); },
      }, el("span", { class: "co-item__name", text: it.name }), el("span", { class: "tick__count", text: fmtNumber(it.n) })));
    }
    if (items.length > feed.placeLimit) {
      list.append(el("button", {
        type: "button", class: "link-btn co-more", dataset: { id: "more" },
        text: "Show " + Math.min(PLACE_STEP, items.length - feed.placeLimit) + " more",
        onclick: () => { feed.placeLimit += PLACE_STEP; scheduleRender(); },
      }));
    }
    if (focusId) {
      const t = Array.from(list.children).find((n) => n.dataset && n.dataset.id === focusId);
      if (t && document.activeElement !== t) t.focus({ preventScroll: true });
    }
  }

  function updateRail(a) {
    for (const [role, item] of rail.roleItems) item.set(a.counts.role.get(role) || 0, F.role.has(role));
    for (const [level, item] of rail.levelItems) item.set(a.counts.level.get(level) || 0, F.level.has(level));
    updateGroupList(a);
    updateCompanyList(a);
    updatePlaceList(a);
    updateSystemList(a);
    updateZyRail();

    const extras = [...TYPE_EXTRA.filter((t) => a.types.has(t)),
      ...[...a.types].filter((t) => !TYPE_MAIN.includes(t) && !TYPE_EXTRA.includes(t)).sort()];
    const sig = extras.join("|");
    if (sig !== feed.typeSig) {
      feed.typeSig = sig;
      const hadFocus = ui.typeHost.contains(document.activeElement);
      buildTypeSeg(extras);
      const stop = hadFocus ? ui.segType.el.querySelector('[tabindex="0"]') : null;
      if (stop) stop.focus({ preventScroll: true });
    }

    const act = activeFacets();
    rail.sections.role.set(act.role);
    rail.sections.group.set(act.group);
    rail.sections.company.set(act.company);
    rail.sections.workplace.set(act.workplace);
    rail.sections.jobtype.set(act.jobtype);
    rail.sections.exp.set(act.exp);
    rail.sections.visa.set(act.visa);
    rail.sections.place.set(act.place);
    rail.sections.posted.set(act.posted);
    rail.sections.level.set(act.level);
    rail.sections.ats.set(act.ats);
    rail.sections.zy.set(act.zy);
    const n = Object.values(act).filter(Boolean).length;
    ui.reset.disabled = n === 0;
    ui.filtersCount.textContent = String(n);
    ui.filtersCount.hidden = n === 0;
    ui.filtersSr.textContent = n ? " (" + n + " on)" : "";
  }

  function setRailOpen(open, returnFocus) {
    feed.railOpen = open;
    $id("rail").classList.toggle("is-open", open);
    ui.filtersBtn.setAttribute("aria-expanded", open ? "true" : "false");
    if (open) ui.search.focus();
    else if (returnFocus) ui.filtersBtn.focus();
  }

  // ================================================================================================ toolbar

  /** Opens the export window with every job that passes the filters right now, in the order the feed shows. */
  function exportContext(what) {
    return { what, level: (r) => { const lv = levelOf(r); return lv === "mid" ? "" : LEVEL_NAMES[lv]; } };
  }

  function openExport() {
    if (!window.JobsExport || !feed.loaded) return;
    const a = analyze();
    window.JobsExport.open(a.matched, exportContext(""));
  }

  function buildBar() {
    const bar = $id("results-bar");
    ui.count = el("span", { class: "results__count", "aria-live": "polite", "aria-atomic": "true", text: "" });
    ui.newBadge = el("span", { class: "badge", text: "0" });
    ui.viewAll = el("button", { type: "button", class: "seg__btn", "aria-pressed": "true", onclick: () => setNewOnly(false) }, "All");
    ui.viewNew = el("button", { type: "button", class: "seg__btn", "aria-pressed": "false", "aria-keyshortcuts": "n", onclick: () => setNewOnly(true) }, "New ", ui.newBadge);
    const view = el("div", { class: "seg", role: "group", "aria-label": "Show" }, ui.viewAll, ui.viewNew);
    ui.seen = el("button", { type: "button", class: "btn btn--sm btn--quiet", hidden: true, onclick: markAllSeen }, icon("check"), "Mark all seen");
    // Export (export.js): the jobs the filters show right now, as a file or on the clipboard.
    ui.exportBtn = el("button", {
      type: "button", class: "btn btn--sm btn--quiet results__export", title: "Export the jobs your filters show",
      hidden: !window.JobsExport, onclick: openExport,
    }, icon("download"), "Export");
    // Select: tick boxes on every row, and the bar at the bottom that sends or exports the ticked ones.
    ui.selectBtn = el("button", {
      type: "button", class: "btn btn--sm btn--quiet results__select", "aria-pressed": "false",
      title: "Tick jobs to send to Zytheq or to export (x ticks the highlighted row)", onclick: togglePicking,
    }, icon("tick-box"), "Select");
    // Zytheq: what was sent, what is waiting, what failed (the outbox window of zytheq.js).
    ui.zyBadge = el("span", { class: "badge", hidden: true, text: "0" });
    ui.zyBtn = el("button", {
      type: "button", class: "btn btn--sm btn--quiet results__zy", hidden: true, onclick: () => { if (Z) Z.openOutbox(); },
    }, icon("send"), "Zytheq", ui.zyBadge);
    ui.filtersCount = el("span", { class: "badge", hidden: true, "aria-hidden": "true", text: "0" });
    ui.filtersSr = el("span", { class: "sr-only" });
    ui.filtersBtn = el("button", {
      type: "button", class: "btn btn--sm results__filters", "aria-controls": "rail", "aria-expanded": "false",
      onclick: () => setRailOpen(!feed.railOpen, false),
    }, icon("filter"), "Filters", ui.filtersSr, ui.filtersCount);
    bar.append(ui.filtersBtn, ui.count, view, ui.seen, ui.selectBtn, ui.exportBtn, ui.zyBtn, el("span", { class: "grow" }), J.densitySwitch());
  }

  // ================================================================================================ keyboard

  function renderedKeys() {
    return Array.from(ui.list.querySelectorAll(".job-row")).map((n) => n.dataset.key);
  }

  function setCursor(key, opts) {
    const o = opts || {};
    if (feed.cursor === key && !o.focus && !o.scroll) return;
    const prev = feed.cursor && nodes.get("r:" + feed.cursor);
    if (prev) prev.classList.remove("is-cursor");
    feed.cursor = key || null;
    const node = key ? nodes.get("r:" + key) : null;
    if (!node) return;
    node.classList.add("is-cursor");
    if (o.focus && document.activeElement !== node) node.focus({ preventScroll: true });
    if (o.scroll) node.scrollIntoView({ block: "nearest" });
  }

  function moveCursor(delta) {
    let keys = renderedKeys();
    if (!keys.length) return;
    let i = feed.cursor ? keys.indexOf(feed.cursor) : -1;
    if (i === -1) i = 0;
    else if (i + delta >= keys.length) {
      const a = feed.lastA;
      if (a && a.matched.length > feed.shown) {
        feed.shown += PAGE_SIZE;
        render();
        keys = renderedKeys();
      }
      i = Math.min(i + delta, keys.length - 1);
    } else i = Math.max(0, i + delta);
    setCursor(keys[i], { focus: true, scroll: true });
  }

  function openPosting(r) {
    const u = safeUrl(r.url);
    if (u) window.open(u, "_blank", "noopener,noreferrer");
  }

  function onKeydown(ev) {
    if (ev.defaultPrevented || ev.ctrlKey || ev.metaKey || ev.altKey) return;
    if (document.querySelector("dialog[open]")) return;      // a window (export, send) is open: its keys are its own
    const t = ev.target;
    const onPick = !!(t && t.dataset && t.dataset.act === "pick");   // a row's tick box is not a text field
    if (ev.key === "Escape") {
      if (t === ui.search) {
        ev.preventDefault();
        if (ui.search.value) { ui.search.value = ""; F.search = ""; onFiltersChanged(); } else ui.search.blur();
      } else if (!onPick && t && t.tagName && ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName)) {
        t.blur();
      } else if (feed.railOpen) {
        setRailOpen(false, true);
      } else if (feed.picking || sel.size) {
        endPicking();
      } else if (F.search) {
        ui.search.value = ""; F.search = ""; onFiltersChanged();
      }
      return;
    }
    if (J.isTyping(ev) && !onPick) return;
    const k = ev.key;
    const inList = t === document.body || t === document.documentElement || (t && t.id === "page") || (t && t.closest && t.closest(".job-row"));
    if (k === "/") {
      ev.preventDefault();
      if (!feed.railOpen && window.matchMedia("(max-width: 860px)").matches) setRailOpen(true, false);
      ui.search.focus();
      ui.search.select();
    } else if (k === "n") {
      setNewOnly(!feed.newOnly);
    } else if ((k === "j" || k === "ArrowDown") && inList) {
      ev.preventDefault();
      moveCursor(1);
    } else if ((k === "k" || k === "ArrowUp") && inList) {
      ev.preventDefault();
      moveCursor(-1);
    } else if (k === "Enter" && inList && feed.cursor) {
      if (t && t.closest && t.closest("a, button")) return;
      const r = feed.rows.get(feed.cursor);
      if (r) { ev.preventDefault(); openPosting(r); }
    } else if (k === "d" && inList && feed.cursor) {
      const r = feed.rows.get(feed.cursor);
      if (r) { ev.preventDefault(); persistView(); window.location.href = "/job.html?id=" + encodeURIComponent(r.id); }
    } else if (k === "x" && inList && feed.cursor) {
      ev.preventDefault();
      togglePick(feed.cursor);
    }
  }

  // ================================================================================================ remembering the view

  function persistView() {
    try {
      window.sessionStorage.setItem(VIEW_KEY, JSON.stringify({
        scrollY: Math.round(window.scrollY), shown: feed.shown, cursor: feed.cursor, newOnly: feed.newOnly,
      }));
    } catch (e) { /* storage blocked */ }
  }

  function persistOrder() {
    const a = feed.lastA;
    if (!a) return;
    try {
      window.sessionStorage.setItem(ORDER_KEY, JSON.stringify(a.matched.slice(0, 2000).map((r) => r.id)));
    } catch (e) { /* storage blocked */ }
  }
  const persistOrderDebounced = J.debounce(persistOrder, 400);
  function persistOrderSoon() { persistOrderDebounced(); }

  function takeSavedView() {
    let flag = null;
    try { flag = window.sessionStorage.getItem(RESTORE_KEY); window.sessionStorage.removeItem(RESTORE_KEY); } catch (e) { return null; }
    const nav = window.performance && performance.getEntriesByType ? performance.getEntriesByType("navigation")[0] : null;
    if (flag !== "1" && !(nav && nav.type === "back_forward")) return null;
    try {
      const v = JSON.parse(window.sessionStorage.getItem(VIEW_KEY) || "null");
      return v && typeof v === "object" ? v : null;
    } catch (e) { return null; }
  }

  // ================================================================================================ start

  let io = null;
  let savedView = null;

  function loadMore() {
    const a = feed.lastA;
    if (!a || a.matched.length <= feed.shown) return;
    feed.shown += PAGE_SIZE;
    render();
  }

  async function start() {
    try {
      const st = await J.visit.init();
      feed.visitSince = st.visitSince;
      await Promise.all([loadFeed(), Z ? Z.init() : null, J.logos.load()]);     // Z.init and logos.load never reject
      restoreFilters(st.lastFilters);
    } catch (e) {
      showBootError(e);
      return;
    }
    if (savedView) {
      feed.newOnly = !!savedView.newOnly;
      feed.shown = Math.min(Math.max(PAGE_SIZE, Number(savedView.shown) || 0), 5000);
    }
    feed.loaded = true;
    syncRailFromState();
    render();
    if (savedView) {
      const v = savedView;
      savedView = null;
      if (v.cursor && nodes.has("r:" + v.cursor)) setCursor(v.cursor, {});
      window.scrollTo(0, Number(v.scrollY) || 0);
      requestAnimationFrame(() => window.scrollTo(0, Number(v.scrollY) || 0));
    }
    clearTimeout(feed.pollTimer);
    feed.pollTimer = setTimeout(pollFeed, POLL_MS);
  }

  function init() {
    ui.list = $id("list");
    ui.state = $id("state");
    ui.head = $id("list-head");
    ui.more = $id("more");
    ui.moreBtn = $id("b-more");
    ui.notice = $id("notice");
    ui.pillHost = $id("new-pill-host");
    ui.pill = null;
    J.setTitle("Jobs");
    buildBar();
    buildRail();
    buildDock();
    buildHero();
    showSkeleton();
    if (Z) Z.onChange(() => { if (feed.loaded) scheduleRender(); });    // marks on rows, counts, the list of people

    ui.moreBtn.addEventListener("click", loadMore);
    if ("IntersectionObserver" in window) {
      io = new IntersectionObserver((entries) => { if (entries.some((e) => e.isIntersecting)) loadMore(); }, { rootMargin: "800px 0px" });
      io.observe(ui.more);
    }
    ui.list.addEventListener("focusin", (ev) => {
      const row = ev.target.closest && ev.target.closest(".job-row");
      if (row) setCursor(row.dataset.key, {});
    });
    ui.list.addEventListener("click", (ev) => {
      const row = ev.target.closest && ev.target.closest(".job-row");
      if (row) setCursor(row.dataset.key, {});
    });
    document.addEventListener("keydown", onKeydown);
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("pagehide", () => { persistView(); persistOrder(); });
    window.addEventListener("pageshow", (ev) => { if (ev.persisted && feed.loaded) pollFeed(); });
    document.addEventListener("visibilitychange", () => { if (!document.hidden && feed.loaded) pollFeed(); });
    J.visit.endOnPageHide();       // closing the tab ends the visit: the next visit's NEW mark starts from now
    J.onMinute(scheduleRender);    // keeps "12m" and "Today" honest
    J.onStatus(() => { tickHero(); if (feed.loaded && feed.panelShown) scheduleRender(); else paintHero(); });

    savedView = takeSavedView();
    if (savedView && "scrollRestoration" in history) history.scrollRestoration = "manual";
    return start();
  }

  J.ready(init);
})();
