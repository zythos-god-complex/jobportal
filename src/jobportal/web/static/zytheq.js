"use strict";
// Zytheq: sending chosen jobs to the owner's Zytheq inbox (his job-application helper). Shared by the feed and
// the job page; loaded after common.js.
//
// The browser never talks to Zytheq and never sees its address or key. It tells the app which jobs and which
// people (POST /api/zytheq/send); the app's own worker does the sending, and this file shows how far that got:
//   GET  /api/zytheq/state       set up or not, what is wrong, how much is in the outbox
//   GET  /api/zytheq/sent        the marks on feed rows: who a job was sent for, and how far that got
//   GET  /api/zytheq/candidates  the people a job can be sent for (the app reads them from Zytheq)
//   GET  /api/zytheq/outbox      what failed, what is waiting, the latest that went through
//   POST /api/zytheq/retry       try the failed and the waiting ones again now
// Names of people, job titles and error texts only ever go in through textContent / el().
(function () {
  const J = JobsApp;
  const PEOPLE_KEY = "jobs.zytheq.people";     // localStorage: the list of people last read from Zytheq
  const CHOSEN_KEY = "jobs.zytheq.chosen";     // localStorage: the people ticked last time
  const SEND_CHUNK = 500;                      // jobs per request
  const FAST_MS = 3000;                        // while a send is draining
  const BUSY_MS = 10000;                       // something is still waiting
  const SLOW_MS = 30000;
  const FAST_FOR_MS = 120000;
  const STATUS = { w: "waiting", s: "sent", f: "failed" };
  const RANK = { sent: 3, waiting: 2, failed: 1 };
  const NONE = Object.freeze([]);

  const state = {
    loaded: false, enabled: false, problem: "", paused: false, confirmAbove: 200, maxJobs: 2000, envName: "ZYTHEQ_INBOX_URL",
    counts: { waiting: 0, sent: 0, failed: 0 },
  };
  const marks = { byPk: new Map(), byGroup: new Map(), names: new Map(), version: 0, total: 0, etag: "" };
  const subs = new Set();
  let started = false;
  let scopeJob = null;        // the job page asks for one job's marks only
  let timer = 0;
  let fastUntil = 0;
  let pending = null;
  let listed = [];            // people read from Zytheq (this visit, or remembered from an earlier one)

  // ---------------------------------------------------------------------------------------- state and marks

  /** Takes over whatever an answer carries (answers to a send or a retry only carry the counts). */
  function applyState(d) {
    if (!d || typeof d !== "object") return;
    if ("enabled" in d) state.enabled = !!d.enabled;
    if ("problem" in d) state.problem = typeof d.problem === "string" ? d.problem : "";
    if ("paused" in d) state.paused = !!d.paused;
    if (d.counts && typeof d.counts === "object") {
      const c = d.counts;
      state.counts = { waiting: Number(c.waiting) || 0, sent: Number(c.sent) || 0, failed: Number(c.failed) || 0 };
    }
    if (d.limits && Number(d.limits.confirm_above) > 0) state.confirmAbove = Number(d.limits.confirm_above);
    if (d.limits && Number(d.limits.jobs) > 0) state.maxJobs = Number(d.limits.jobs);
    if (typeof d.env_name === "string" && d.env_name) state.envName = d.env_name;
  }

  function applyMarks(d) {
    const byPk = new Map();
    const byGroup = new Map();
    const names = new Map();
    for (const [id, name] of Object.entries((d && d.candidates) || {})) names.set(String(id), String(name || id));
    const push = (map, key, entry) => {
      const list = map.get(key);
      if (list) list.push(entry); else map.set(key, [entry]);
    };
    let total = 0;
    for (const row of Array.isArray(d && d.rows) ? d.rows : []) {
      if (!Array.isArray(row)) continue;
      const cid = String(row[2]);
      const entry = {
        cid, name: names.get(cid) || cid, status: STATUS[row[3]] || "waiting", held: row[4] === "h",
        unassigned: row[4] === "u", sentAt: row[5] || null,
      };
      push(byPk, Number(row[0]), entry);
      if (row[1]) push(byGroup, String(row[1]), entry);
      total += 1;
    }
    marks.byPk = byPk;
    marks.byGroup = byGroup;
    marks.names = names;
    marks.total = total;
    marks.version += 1;
  }

  function notify() {
    for (const cb of Array.from(subs)) {
      try { cb(); } catch (e) { console.error(e); }
    }
  }

  /** Reads the marks again. Resolves true when something changed. Never rejects. */
  function refresh() {
    if (pending) return pending;
    pending = (async () => {
      try {
        const url = "/api/zytheq/sent" + (scopeJob ? "?job=" + encodeURIComponent(scopeJob) : "");
        const r = await fetch(url, { headers: marks.etag ? { "If-None-Match": marks.etag } : {} });
        if (r.status === 304 || !r.ok) return false;
        const data = await r.json();
        marks.etag = r.headers.get("ETag") || "";
        applyState(data);
        applyMarks(data);
        notify();
        return true;
      } catch (e) {
        return false;
      } finally {
        pending = null;
      }
    })();
    return pending;
  }

  /** True once there is anything to show: Zytheq is set up, or something was sent at some point. */
  function visible() {
    return state.enabled || marks.total > 0 || state.counts.waiting + state.counts.sent + state.counts.failed > 0;
  }

  function schedule() {
    clearTimeout(timer);
    if (!visible()) return;
    const busy = state.counts.waiting > 0;
    const ms = busy ? (Date.now() < fastUntil ? FAST_MS : BUSY_MS) : SLOW_MS;
    timer = setTimeout(async () => {
      if (!document.hidden) await refresh();
      schedule();
    }, ms);
  }

  /** init({job}): call once per page. With job, only that job's marks are read. Never rejects: the page must
   *  work the same when Zytheq is not set up or the app cannot answer. */
  async function init(opts) {
    if (started) return;
    started = true;
    scopeJob = opts && opts.job ? Number(opts.job) : null;
    listed = storedPeople();
    try {
      applyState(await J.api("/api/zytheq/state"));
    } catch (e) { /* stays "not set up" */ }
    await refresh();
    state.loaded = true;
    document.addEventListener("visibilitychange", () => { if (!document.hidden && visible()) refresh(); });
    schedule();
  }

  function onChange(cb) {
    subs.add(cb);
    return () => subs.delete(cb);
  }

  /** Who a feed row (or a job from /api/job) was sent for: [{cid, name, status, held, unassigned, sentAt}], one
   *  entry per person, by name. A row carries the marks of every posting grouped under it. */
  function entriesFor(r) {
    if (!r || !marks.total) return NONE;
    if (r._zyV === marks.version) return r._zy;
    const best = new Map();
    const take = (list) => {
      if (!list) return;
      for (const e of list) {
        const had = best.get(e.cid);
        if (!had || RANK[e.status] > RANK[had.status]) best.set(e.cid, e);
      }
    };
    take(marks.byGroup.get(r.group_key));
    take(marks.byPk.get(r.id));
    for (const m of Array.isArray(r.members) ? r.members : []) take(marks.byPk.get(Array.isArray(m) ? m[0] : (m && m.id)));
    const out = best.size ? [...best.values()].sort((a, b) => a.name.localeCompare(b.name)) : NONE;
    r._zy = out;
    r._zyV = marks.version;
    return out;
  }

  /** A short text that changes when a row's marks change (the feed redraws a row when it does). */
  function sig(r) {
    const list = entriesFor(r);
    if (!list.length) return "";
    return list.map((e) => e.cid + ":" + e.status[0] + (e.held ? "h" : "") + (e.unassigned ? "u" : "")).join(",");
  }

  function describe(e) {
    if (e.status === "sent") {
      if (e.unassigned) return "sent, but Zytheq did not recognise this person";
      return "sent" + (e.sentAt ? " " + J.when(e.sentAt) : "");
    }
    if (e.status === "failed") return "not delivered";
    return e.held ? "waiting for the description to be read" : "on its way";
  }

  /** The chip a row shows: the first name (+N), coloured by how far the sends got. null when never sent. */
  function chip(entries) {
    if (!entries || !entries.length) return null;
    const label = entries[0].name + (entries.length > 1 ? " +" + (entries.length - 1) : "");
    const title = "Zytheq: " + entries.map((e) => e.name + " (" + describe(e) + ")").join(", ");
    if (entries.some((e) => e.status === "failed")) return J.chip("meaning", label, { tone: "problem", icon: "send", title, class: "zy-chip" });
    if (entries.some((e) => e.status === "waiting")) return J.chip("quiet", label, { icon: "clock", title, class: "zy-chip zy-chip--waiting" });
    const odd = entries.some((e) => e.unassigned);
    return J.chip("meaning", label, { tone: odd ? "caution" : "good", icon: "send", title, class: "zy-chip" });
  }

  /** The "Sent to" cell of a feed row: a dot and a word. Waiting, Sent or Failed with the first name, or the number of
   *  people when there are several (the tooltip lists them). null when never sent. */
  function status(entries) {
    if (!entries || !entries.length) return null;
    const failed = entries.some((e) => e.status === "failed");
    const waiting = !failed && entries.some((e) => e.status === "waiting");
    const word = failed ? "Failed" : (waiting ? "Waiting" : "Sent");
    const tone = failed ? "problem" : (waiting ? "" : (entries.some((e) => e.unassigned) ? "caution" : "good"));
    const who = entries.length > 1 ? String(entries.length) : entries[0].name;
    return el("span", {
      class: ["status", tone && "status--" + tone, "zy-status"],
      title: "Zytheq: " + entries.map((e) => e.name + " (" + describe(e) + ")").join(", "),
    }, el("span", { class: "truncate", text: word + " · " + who }));
  }

  // ---------------------------------------------------------------------------------------- people

  function storedPeople() {
    try {
      const v = JSON.parse(window.localStorage.getItem(PEOPLE_KEY) || "[]");
      return (Array.isArray(v) ? v : []).filter((p) => p && typeof p.id === "string" && p.id)
        .map((p) => ({ id: p.id, name: typeof p.name === "string" && p.name ? p.name : p.id })).slice(0, 200);
    } catch (e) {
      return [];
    }
  }

  function storeJson(key, value) {
    try { window.localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* storage blocked */ }
  }

  function storedChoice() {
    try {
      const v = JSON.parse(window.localStorage.getItem(CHOSEN_KEY) || "[]");
      return Array.isArray(v) ? v.map(String) : [];
    } catch (e) {
      return [];
    }
  }

  /** Everyone known here: the list last read from Zytheq plus anyone a job was ever sent for. By name. */
  function people() {
    const out = new Map();
    for (const p of listed) out.set(p.id, p.name);
    for (const [id, name] of marks.names) if (!out.has(id)) out.set(id, name || id);
    return [...out].map(([id, name]) => ({ id, name })).sort((a, b) => a.name.localeCompare(b.name));
  }

  // ---------------------------------------------------------------------------------------- windows (shared)

  function show(d) {
    if (typeof d.showModal === "function") {
      if (!d.open) d.showModal();
    } else {
      d.setAttribute("open", "");
    }
  }

  function hide(d) {
    if (!d) return;
    if (typeof d.close === "function" && d.open) d.close();
    else d.removeAttribute("open");
  }

  function windowHead(id, title, onClose) {
    return el("div", { class: "dlg__head" },
      el("h2", { class: "dlg__title", id, text: title }),
      el("button", { type: "button", class: "btn btn--sm btn--quiet dlg__close", "aria-label": "Close", onclick: onClose }, J.icon("close")));
  }

  function problemBanner() {
    const text = el("span", {});
    const node = el("div", { class: "banner banner--problem", role: "status", hidden: true }, J.icon("alert"), text);
    return { el: node, set(msg) { node.hidden = !msg; text.textContent = msg || ""; } };
  }

  // ---------------------------------------------------------------------------------------- the send window

  const send = {
    dlg: null, ui: {}, jobs: [], opts: {}, list: [], rows: [], chosen: new Set(), busy: false, loading: false,
    error: "", stale: false, force: false, armed: false,
  };

  function alreadyFor(cid) {
    let n = 0;
    for (const j of send.jobs) if ((j.entries || NONE).some((e) => e.cid === cid && e.status !== "failed")) n += 1;
    return n;
  }

  function setSendStatus(text) {
    if (send.ui.status) send.ui.status.textContent = text || "";
  }

  /** Draws the list of people once per (re)load; paintSend only updates ticks and notes, so focus stays put. */
  function renderPeople() {
    const host = clear(send.ui.people);
    send.rows = [];
    for (const p of send.list) {
      const box = el("input", { type: "checkbox" });
      box.addEventListener("change", () => {
        if (box.checked) send.chosen.add(p.id); else send.chosen.delete(p.id);
        send.armed = false;
        setSendStatus("");
        paintSend();
      });
      const note = el("span", { class: "zy-person__note" });
      host.append(el("label", { class: "check zy-person" }, box, el("span", { class: "zy-person__name", text: p.name }), note));
      send.rows.push({ p, box, note });
    }
  }

  function paintSend() {
    const u = send.ui;
    if (!send.dlg) return;
    const n = send.jobs.length;
    const first = send.jobs[0];
    u.lead.textContent = n === 1 ? first.title + (first.company ? " · " + first.company : "") : J.plural(n, "job") + " selected.";
    u.setup.hidden = state.enabled;
    u.pick.hidden = !state.enabled;
    send.dlg.classList.toggle("is-busy", send.busy);
    if (!state.enabled) {
      u.setupWhy.textContent = state.problem || "Zytheq is not connected to this app yet.";
      u.forceLine.hidden = true;
      u.hint.textContent = "";
      u.send.disabled = true;
      u.sendLabel.textContent = "Send";
      return;
    }

    const anySkippable = send.rows.some((row) => send.chosen.has(row.p.id) && alreadyFor(row.p.id) > 0);
    if (!anySkippable && send.force) {
      send.force = false;
      u.forceBox.checked = false;
    }
    u.forceLine.hidden = !anySkippable;
    u.forceBox.disabled = send.busy;

    let sends = 0;
    let skipped = 0;
    let who = 0;
    for (const row of send.rows) {
      const had = alreadyFor(row.p.id);
      const on = send.chosen.has(row.p.id);
      row.box.checked = on;
      row.box.disabled = send.busy;
      row.note.textContent = !had ? "" : (had >= n ? (n === 1 ? "already sent" : "all already sent") : J.fmtNumber(had) + " of these already sent");
      if (on) {
        who += 1;
        const fresh = send.force ? n : n - had;
        sends += fresh;
        skipped += n - fresh;
      }
    }
    u.empty.hidden = send.rows.length > 0;
    u.empty.textContent = send.loading ? "Reading the list from Zytheq…" : (send.error ? "" : "Zytheq has no people yet. Add one there first.");
    u.problem.set(send.error ? send.error + (send.stale && send.rows.length ? " Showing the list from the last time it was read." : "") : "");
    u.reload.disabled = send.loading || send.busy;

    const big = n > state.confirmAbove;
    const tooMany = n > state.maxJobs;
    u.send.disabled = send.busy || who === 0 || sends === 0 || tooMany;
    if (tooMany) u.sendLabel.textContent = "Too many at once";
    else if (who === 0) u.sendLabel.textContent = "Choose who it is for";
    else if (sends === 0) u.sendLabel.textContent = "Nothing new to send";
    else if (big && send.armed) u.sendLabel.textContent = "Press again to send all " + J.fmtNumber(n);
    else u.sendLabel.textContent = n === 1 ? "Send" : "Send " + J.plural(n, "job");
    const danger = big && send.armed && !tooMany;
    u.send.classList.toggle("btn--danger", danger);
    u.send.classList.toggle("btn--primary", !danger);

    const parts = ["Nothing is applied to from here: the jobs land in Zytheq's Job inbox for the people you tick."];
    if (who > 1 && sends > 0) parts.push("Each person gets their own copy.");
    if (skipped > 0) parts.push(J.fmtNumber(skipped) + " already sent " + (skipped === 1 ? "is" : "are") + " left out.");
    if (tooMany) parts.push("At most " + J.fmtNumber(state.maxJobs) + " jobs go in one send. Narrow the filters, or tick fewer.");
    else if (big) parts.push("That is a lot of jobs at once, so the button asks a second time.");
    if (state.problem) parts.push("Zytheq is not answering right now. What you send waits on this PC and goes out when it works again.");
    u.hint.textContent = parts.join(" ");
  }

  async function loadPeople(again) {
    if (send.loading) return;
    send.loading = true;
    send.error = "";
    paintSend();
    try {
      const data = await J.api("/api/zytheq/candidates" + (again ? "?refresh=1" : ""));
      const got = (Array.isArray(data && data.candidates) ? data.candidates : [])
        .filter((p) => p && typeof p.id === "string" && p.id)
        .map((p) => ({ id: p.id, name: typeof p.name === "string" && p.name ? p.name : p.id }));
      listed = got;
      storeJson(PEOPLE_KEY, got);
      send.list = got;
      send.stale = false;
      for (const id of [...send.chosen]) if (!got.some((p) => p.id === id)) send.chosen.delete(id);
      if (!send.chosen.size) {
        const remembered = storedChoice();
        for (const p of got) if (remembered.includes(p.id)) send.chosen.add(p.id);
      }
      if (!send.chosen.size && got.length === 1) send.chosen.add(got[0].id);
      renderPeople();
      notify();                   // the feed's "Not to <name>" choices follow the list
    } catch (e) {
      send.error = J.errorText(e);
      send.stale = true;
    } finally {
      send.loading = false;
      paintSend();
    }
  }

  function sendSummary(t) {
    const n = t.queued + t.requeued;
    const parts = [n ? "Queued " + J.plural(n, "send") + " for Zytheq." : "Nothing new was queued."];
    if (t.already) parts.push(J.fmtNumber(t.already) + " already sent.");
    if (t.held) parts.push(J.fmtNumber(t.held) + (t.held === 1 ? " waits" : " wait") + " a few minutes for the description to be read.");
    if (t.missing) parts.push(J.fmtNumber(t.missing) + " no longer open.");
    if (t.no_link) parts.push(J.fmtNumber(t.no_link) + " without a usable link.");
    return parts.join(" ");
  }

  async function doSend() {
    if (send.busy || !state.enabled) return;
    const targets = send.list.filter((p) => send.chosen.has(p.id));
    const n = send.jobs.length;
    if (!targets.length || !n || n > state.maxJobs) return;
    if (n > state.confirmAbove && !send.armed) {
      send.armed = true;
      setSendStatus("Press again to send all " + J.fmtNumber(n) + ".");
      paintSend();
      clearTimeout(send.armTimer);
      send.armTimer = setTimeout(() => { send.armed = false; setSendStatus(""); paintSend(); }, 5000);   // the second press must come soon
      return;
    }
    send.busy = true;
    paintSend();
    const total = { queued: 0, requeued: 0, already: 0, missing: 0, no_link: 0, held: 0 };
    try {
      const ids = send.jobs.map((j) => j.id);
      for (let i = 0; i < ids.length; i += SEND_CHUNK) {
        if (ids.length > SEND_CHUNK) setSendStatus("Queueing " + J.fmtNumber(Math.min(i + SEND_CHUNK, ids.length)) + " of " + J.fmtNumber(ids.length) + "…");
        const res = await J.api("/api/zytheq/send", {
          method: "POST", body: { job_ids: ids.slice(i, i + SEND_CHUNK), candidates: targets, force: send.force },
        });
        for (const k of Object.keys(total)) total[k] += Number(res && res[k]) || 0;
        if (res) applyState(res);
      }
      storeJson(CHOSEN_KEY, [...send.chosen]);
      fastUntil = Date.now() + FAST_FOR_MS;
      await refresh();
      schedule();
      J.toast(sendSummary(total), { kind: total.queued + total.requeued ? "good" : "info", ms: 6000 });
      const done = send.opts.onSent;
      hide(send.dlg);
      if (typeof done === "function") done(total);
    } catch (e) {
      // what was queued before the failure stays queued; the marks show it
      refresh();
      setSendStatus("");
      J.toast("Could not send: " + J.errorText(e), { kind: "problem" });
    } finally {
      send.busy = false;
      send.armed = false;
      paintSend();
    }
  }

  function buildSend() {
    if (send.dlg) return;
    const u = send.ui;
    const close = () => { if (!send.busy) hide(send.dlg); };
    u.lead = el("p", { class: "dlg__lead zy-lead" });

    u.setupWhy = el("p", { class: "zy-setup__why" });
    u.setup = el("div", { class: "zy-setup", hidden: true }, u.setupWhy,
      el("ol", { class: "zy-setup__steps" },
        el("li", { text: "Open the file named .env in the app's folder (the folder with start.bat)." }),
        el("li", {}, "Add a line that starts with ", el("code", { class: "mono", text: state.envName + "=" }),
          " followed by your Zytheq inbox address, key included."),
        el("li", { text: "Stop the app and start it again, then reload this page." })),
      el("p", { class: "zy-note", text: "The address is a password: it belongs in that file only." }));

    u.people = el("div", { class: "zy-people", role: "group", "aria-label": "Send to" });
    u.empty = el("p", { class: "zy-note" });
    u.problem = problemBanner();
    u.reload = el("button", { type: "button", class: "link-btn zy-reload", onclick: () => loadPeople(true) }, "Read the list again");
    u.pick = el("div", { class: "zy-pick" },
      el("div", { class: "zy-pick__head" }, el("p", { class: "dlg__label", text: "Send to" }), u.reload),
      u.problem.el, u.people, u.empty);

    u.forceBox = el("input", { type: "checkbox" });
    u.forceBox.addEventListener("change", () => { send.force = u.forceBox.checked; send.armed = false; setSendStatus(""); paintSend(); });
    u.forceLine = el("label", { class: "check zy-force", hidden: true }, u.forceBox, el("span", { text: "Send again the ones already sent" }));
    u.hint = el("p", { class: "dlg__hint" });
    u.status = el("span", { class: "dlg__status", role: "status", "aria-live": "polite" });
    u.cancel = el("button", { type: "button", class: "btn", onclick: close }, "Cancel");
    u.sendLabel = el("span", { text: "Send" });
    u.send = el("button", { type: "button", class: "btn btn--primary", onclick: doSend }, u.sendLabel);

    send.dlg = el("dialog", { class: "dlg dlg--zy", "aria-labelledby": "zy-send-title" },
      windowHead("zy-send-title", "Send to Zytheq", close),
      el("div", { class: "dlg__body" }, u.lead, u.setup, u.pick, u.forceLine, u.hint),
      el("div", { class: "dlg__foot" }, u.status, u.cancel, u.send));
    send.dlg.addEventListener("click", (ev) => { if (ev.target === send.dlg) close(); });
    send.dlg.addEventListener("cancel", (ev) => { if (send.busy) ev.preventDefault(); });
    document.body.append(send.dlg);
  }

  /** openSend(jobs, opts). jobs: [{id (jobs.id of the posting to send), title, company, entries (entriesFor of its
   *  row)}]. opts.onSent(totals) runs after the jobs were queued. */
  function openSend(jobs, opts) {
    buildSend();
    send.jobs = (Array.isArray(jobs) ? jobs : []).filter((j) => j && Number.isInteger(j.id));
    if (!send.jobs.length) return;
    send.opts = opts || {};
    const title = send.dlg.querySelector("#zy-send-title");
    if (title) title.textContent = send.jobs.length === 1 ? "Send 1 job to Zytheq" : "Send " + J.fmtNumber(send.jobs.length) + " jobs to Zytheq";
    send.force = false;
    send.armed = false;
    send.error = "";
    send.ui.forceBox.checked = false;
    setSendStatus("");
    if (!send.list.length && listed.length) {
      send.list = listed.slice();
      send.stale = true;
    }
    if (!send.chosen.size) {
      const remembered = storedChoice();
      for (const p of send.list) if (remembered.includes(p.id)) send.chosen.add(p.id);
    }
    renderPeople();
    paintSend();
    show(send.dlg);
    if (state.enabled) loadPeople(false);
  }

  // ---------------------------------------------------------------------------------------- the outbox window

  const box = { dlg: null, ui: {}, data: null, error: "", busy: false, loading: false };

  function outboxLine(r, note, tone) {
    const title = r.job_pk
      ? el("a", { class: "zy-line__title", href: "/job.html?id=" + encodeURIComponent(r.job_pk), text: r.title || "Job" })
      : el("span", { class: "zy-line__title", text: r.title || "Job" });
    return el("li", { class: ["zy-line", tone && "zy-line--" + tone] },
      el("div", { class: "zy-line__main" }, title,
        el("span", { class: "zy-line__meta", text: (r.company_name ? r.company_name + " · " : "") + "for " + (r.candidate_name || r.candidate_id)
          + (r.preset_id ? " · automatic" : "") })),
      el("div", { class: "zy-line__note", text: note }));
  }

  function outboxSection(label, rows, total, makeNote, tone) {
    if (!rows.length) return null;
    const list = el("ul", { class: "zy-list" });
    for (const r of rows) list.append(outboxLine(r, makeNote(r), tone));
    const more = total > rows.length ? " (the latest " + J.fmtNumber(rows.length) + " of " + J.fmtNumber(total) + ")" : "";
    return el("div", {}, el("p", { class: "dlg__label", text: label + more }), list);
  }

  function waitingNote(r) {
    if (r.hold_until) return "Waiting for the description to be read. Goes out by " + J.clock(r.hold_until) + " at the latest.";
    if (r.last_error) return r.last_error + " Next try " + (r.next_try_at ? "at " + J.clock(r.next_try_at) : "soon") + ".";
    return "In line.";
  }

  function sentNote(r) {
    let t = "Sent " + (r.sent_at ? J.when(r.sent_at) : "");
    if (r.duplicate) t += " · Zytheq already had it";
    if (r.assigned === false) t += " · Zytheq did not recognise this person";
    return t.trim();
  }

  function paintOutbox() {
    const u = box.ui;
    if (!box.dlg) return;
    const c = state.counts;
    u.lead.textContent = J.fmtNumber(c.waiting) + " waiting · " + J.fmtNumber(c.sent) + " sent · " + J.fmtNumber(c.failed) + " failed";
    u.problem.set(box.error || (state.enabled ? state.problem : (state.problem || "Zytheq is not connected to this app. Nothing can be sent until it is.")));
    const body = clear(u.lists);
    const d = box.data;
    if (!d) {
      body.append(el("p", { class: "zy-note", text: box.loading ? "Reading the outbox…" : "" }));
    } else {
      const sections = [
        outboxSection("Failed", d.failed || [], c.failed, (r) => r.last_error || "Not delivered.", "problem"),
        outboxSection("Waiting", d.waiting || [], c.waiting, waitingNote, ""),
        outboxSection("Latest sent", d.sent || [], c.sent, sentNote, "good"),
      ].filter(Boolean);
      if (!sections.length) body.append(el("p", { class: "zy-note", text: "Nothing has been sent yet. Tick jobs in the feed and press Send to Zytheq." }));
      for (const s of sections) body.append(s);
    }
    u.retry.disabled = box.busy || !state.enabled || c.failed + c.waiting === 0;
    u.retryLabel.textContent = c.failed ? "Try the failed ones again" : "Try again now";
    box.dlg.classList.toggle("is-busy", box.busy);
  }

  async function loadOutbox() {
    box.loading = true;
    paintOutbox();
    try {
      box.data = await J.api("/api/zytheq/outbox");
      applyState(box.data);
      box.error = "";
    } catch (e) {
      box.error = "Could not read the outbox: " + J.errorText(e);
    } finally {
      box.loading = false;
      paintOutbox();
    }
  }

  async function retryOutbox() {
    if (box.busy) return;
    box.busy = true;
    paintOutbox();
    try {
      const res = await J.api("/api/zytheq/retry", { method: "POST", body: {} });
      if (res) applyState(res);
      fastUntil = Date.now() + FAST_FOR_MS;
      schedule();
      box.ui.status.textContent = "Trying again…";
      setTimeout(() => { if (box.dlg && box.dlg.open) { box.ui.status.textContent = ""; loadOutbox(); refresh(); } }, 2500);
    } catch (e) {
      J.toast("Could not start another try: " + J.errorText(e), { kind: "problem" });
    } finally {
      box.busy = false;
      paintOutbox();
    }
  }

  function buildOutbox() {
    if (box.dlg) return;
    const u = box.ui;
    const close = () => hide(box.dlg);
    u.lead = el("p", { class: "dlg__lead zy-counts" });
    u.problem = problemBanner();
    u.lists = el("div", { class: "zy-lists" });
    u.status = el("span", { class: "dlg__status", role: "status", "aria-live": "polite" });
    u.retryLabel = el("span", { text: "Try again now" });
    u.retry = el("button", { type: "button", class: "btn", onclick: retryOutbox }, J.icon("refresh"), u.retryLabel);
    u.close = el("button", { type: "button", class: "btn", onclick: close }, "Close");
    box.dlg = el("dialog", { class: "dlg dlg--zy", "aria-labelledby": "zy-outbox-title" },
      windowHead("zy-outbox-title", "Outbox", close),
      el("div", { class: "dlg__body" }, u.lead, u.problem.el, u.lists),
      el("div", { class: "dlg__foot" }, u.status, u.retry, u.close));
    box.dlg.addEventListener("click", (ev) => { if (ev.target === box.dlg) close(); });
    document.body.append(box.dlg);
  }

  function openOutbox() {
    buildOutbox();
    box.ui.status.textContent = "";
    paintOutbox();
    show(box.dlg);
    loadOutbox();
  }

  window.JobsZytheq = { init, refresh, onChange, state, visible, entriesFor, sig, describe, chip, status, people, openSend, openOutbox };
})();
