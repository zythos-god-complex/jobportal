"use strict";
// One small script for all four pages. All dynamic text goes through textContent / createTextNode:
// job titles and locations come from third parties and are never parsed as HTML.

const POLL_MS = 20000;
const PAGE_SIZE = 1000;

// ---------- helpers ----------

function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k === "onclick") node.addEventListener("click", v);
    else node.setAttribute(k, v === true ? "" : String(v));
  }
  for (const c of children) {
    if (c === null || c === undefined || c === false) continue;
    node.append(c.nodeType ? c : document.createTextNode(String(c)));
  }
  return node;
}

function clear(node) {
  node.replaceChildren();
  return node;
}

// Only http(s) links are ever made clickable (blocks javascript: URLs from a hostile feed).
function safeUrl(u) {
  try {
    const p = new URL(u);
    return p.protocol === "http:" || p.protocol === "https:" ? p.href : null;
  } catch (e) {
    return null;
  }
}

function extLink(url, text) {
  const href = safeUrl(url);
  if (!href) return el("span", { text });
  return el("a", { href, target: "_blank", rel: "noopener noreferrer", text });
}

async function api(path, opts) {
  const o = Object.assign({ headers: {} }, opts || {});
  if (o.body !== undefined && typeof o.body !== "string") {
    o.body = JSON.stringify(o.body);
    o.headers["Content-Type"] = "application/json";
  }
  const r = await fetch(path, o);
  if (r.status === 304) return null;
  let data = null;
  try { data = await r.json(); } catch (e) { /* no body */ }
  if (!r.ok) {
    const d = data && data.detail;
    throw new Error(typeof d === "string" ? d : (d ? JSON.stringify(d) : "HTTP " + r.status));
  }
  return data;
}

function pretty(s) {
  if (!s) return "";
  const t = String(s).replace(/_/g, " ");
  return t.charAt(0).toUpperCase() + t.slice(1);
}

function ago(iso) {
  const t = Date.parse(iso);
  if (isNaN(t)) return "";
  const s = Math.max(0, Math.round((Date.now() - t) / 1000));
  if (s < 60) return "just now";
  const m = Math.floor(s / 60);
  if (m < 60) return m + " min ago";
  const h = Math.floor(m / 60);
  if (h < 48) return h + " h ago";
  return Math.floor(h / 24) + " d ago";
}

function when(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return isNaN(d) ? String(iso) : d.toLocaleString();
}

function fmtDuration(sec) {
  if (sec === null || sec === undefined) return "";
  if (sec < 90) return Math.round(sec) + " s";
  return (sec / 60).toFixed(1) + " min";
}

function clock(d) {
  return d.toLocaleTimeString();
}

function highlightNav(page) {
  const a = document.getElementById("nav-" + page);
  if (a) a.setAttribute("aria-current", "page");
}

// ---------- feed ----------

const feed = {
  rows: new Map(),        // group_key -> row
  stamp: null,            // {count, last_change}
  visitSince: null,       // ISO: rows first seen after this carry NEW
  lastCheck: null,
  nextAt: 0,
  shown: PAGE_SIZE,
  expanded: new Set(),
  saveTimer: null,
  loading: false,
};

const FILTER_IDS = {
  role: "f-role", group: "f-group", company: "f-company", workplace: "f-workplace", jobtype: "f-jobtype",
  expmin: "f-expmin", expmax: "f-expmax", expunstated: "f-expunstated", nosponsor: "f-nosponsor",
  us: "f-us", search: "f-search",
};

function readFilters() {
  const f = {};
  for (const [k, id] of Object.entries(FILTER_IDS)) {
    const n = document.getElementById(id);
    f[k] = n.type === "checkbox" ? n.checked : n.value;
  }
  return f;
}

function writeFilters(f) {
  for (const [k, id] of Object.entries(FILTER_IDS)) {
    if (!(k in f)) continue;
    const n = document.getElementById(id);
    if (n.type === "checkbox") n.checked = !!f[k];
    else if (n.tagName === "SELECT") {
      // a saved option may no longer exist (company left the feed); keep "any"
      if ([...n.options].some((o) => o.value === String(f[k]))) n.value = String(f[k]);
    } else n.value = f[k] === null || f[k] === undefined ? "" : String(f[k]);
  }
}

function experienceLabel(r) {
  if (r.min_years === null || r.min_years === undefined) return "not stated";
  if (r.max_years === null || r.max_years === undefined) return r.min_years + "+ yrs";
  if (r.max_years === r.min_years) return r.min_years + " yrs";
  return r.min_years + "-" + r.max_years + " yrs";
}

function sponsorshipLabel(r) {
  if (r.sponsorship === "offered") return "sponsorship offered";
  if (r.sponsorship === "not_offered") return "no sponsorship";
  return "";
}

function typeLabel(r) {
  return r.employment_type ? pretty(r.employment_type) : "type not stated";
}

function isNew(r) {
  return !!feed.visitSince && r.first_seen_at > feed.visitSince;
}

function matches(r, f, words) {
  if (r.us_person_hidden && !f.us) return false;
  if (f.role && r.role !== f.role) return false;
  if (f.group && !(r.company_groups || []).includes(f.group)) return false;
  if (f.company && String(r.company_id) !== f.company) return false;
  if (f.workplace) {
    if (f.workplace === "not_stated" ? r.workplace : r.workplace !== f.workplace) return false;
  }
  if (f.jobtype) {
    if (f.jobtype === "not_stated" ? r.employment_type : r.employment_type !== f.jobtype) return false;
  }
  const lo = f.expmin === "" ? null : Number(f.expmin);
  const hi = f.expmax === "" ? null : Number(f.expmax);
  if (lo !== null || hi !== null) {
    if (r.min_years === null || r.min_years === undefined) {
      if (!f.expunstated) return false;
    } else if ((lo !== null && r.min_years < lo) || (hi !== null && r.min_years > hi)) return false;
  }
  if (f.nosponsor && r.sponsorship === "not_offered") return false;
  if (words.length) {
    const hay = (r.title + " " + r.company_name + " " + (r.locations || []).join(" ")).toLowerCase();
    if (!words.every((w) => hay.includes(w))) return false;
  }
  return true;
}

function locationCell(r) {
  const locs = r.locations && r.locations.length ? r.locations : [];
  const td = el("td");
  if (!locs.length) {
    td.textContent = r.location_status ? pretty(r.location_status) : "";
    return td;
  }
  if (locs.length === 1) {
    td.textContent = locs[0];
    return td;
  }
  const open = feed.expanded.has(r.group_key);
  const btn = el("button", {
    type: "button", class: "link", "aria-expanded": open ? "true" : "false",
    text: open ? locs[0] + " (hide)" : locs[0] + " +" + (locs.length - 1),
    onclick: () => {
      if (feed.expanded.has(r.group_key)) feed.expanded.delete(r.group_key);
      else feed.expanded.add(r.group_key);
      renderFeed();
    },
  });
  td.append(btn);
  if (open) {
    const ul = el("ul", { class: "locs" });
    for (const l of locs) ul.append(el("li", { text: l }));
    td.append(ul);
  }
  return td;
}

function feedRow(r) {
  const title = el("td");
  title.append(extLink(r.url, r.title));
  if (isNew(r)) title.append(el("span", { class: "tag new", text: "NEW" }));
  if (r.ai_state === "pending") title.append(el("span", { class: "tag checking", text: "checking" }));
  if (r.is_delayed_source) {
    title.append(el("span", { class: "tag delayed", text: "delayed source",
      title: "This source lists jobs late; the posting may be older than it looks here." }));
  }
  const sub = [];
  if (r.role) sub.push(pretty(r.role));
  for (const l of r.labels || []) sub.push(l);
  if (r.us_person_hidden) sub.push("US persons only");
  title.append(" ", el("a", { href: "/job.html?id=" + encodeURIComponent(r.id), class: "sub", text: "details" }));
  if (sub.length) title.append(el("div", { class: "sub", text: sub.join(" · ") }));

  return el("tr", { class: isNew(r) ? "is-new" : "" },
    title,
    el("td", { text: r.company_name }),
    el("td", { text: (r.company_groups || []).join(", ") }),
    locationCell(r),
    el("td", { text: r.workplace ? pretty(r.workplace) : "not stated" }),
    el("td", { text: typeLabel(r) }),
    el("td", { text: experienceLabel(r) }),
    el("td", { text: sponsorshipLabel(r) }),
    el("td", { text: ago(r.first_seen_at), title: when(r.first_seen_at) }),
  );
}

function sortedRows() {
  return [...feed.rows.values()].sort((a, b) =>
    a.first_seen_at < b.first_seen_at ? 1 : a.first_seen_at > b.first_seen_at ? -1 : b.id - a.id);
}

function renderFeed() {
  const f = readFilters();
  const words = f.search.toLowerCase().split(/\s+/).filter(Boolean);
  const all = sortedRows().filter((r) => matches(r, f, words));
  const body = clear(document.querySelector("#feed tbody"));
  const frag = document.createDocumentFragment();
  for (const r of all.slice(0, feed.shown)) frag.append(feedRow(r));
  body.append(frag);
  const newCount = all.filter(isNew).length;
  document.getElementById("count").textContent =
    all.length + " of " + feed.rows.size + " jobs" + (newCount ? ", " + newCount + " new" : "");
  document.getElementById("empty").hidden = all.length > 0;
  document.getElementById("b-more").hidden = all.length <= feed.shown;
}

function fillSelect(id, options, anyLabel) {
  const sel = document.getElementById(id);
  const keep = sel.value;
  clear(sel);
  sel.append(el("option", { value: "", text: anyLabel }));
  for (const [v, t] of options) sel.append(el("option", { value: v, text: t }));
  if ([...sel.options].some((o) => o.value === keep)) sel.value = keep;
}

function refreshFilterOptions() {
  const rows = [...feed.rows.values()];
  const uniq = (xs) => [...new Set(xs.filter(Boolean))].sort();
  fillSelect("f-role", uniq(rows.map((r) => r.role)).map((v) => [v, pretty(v)]), "Any");
  fillSelect("f-group", uniq(rows.flatMap((r) => r.company_groups || [])).map((v) => [v, v]), "Any");
  const companies = new Map(rows.map((r) => [String(r.company_id), r.company_name]));
  fillSelect("f-company", [...companies.entries()].sort((a, b) => a[1].localeCompare(b[1])), "Any");
  fillSelect("f-workplace", [...uniq(rows.map((r) => r.workplace)).map((v) => [v, pretty(v)]),
    ["not_stated", "Not stated"]], "Any");
  fillSelect("f-jobtype", [...uniq(rows.map((r) => r.employment_type)).map((v) => [v, pretty(v)]),
    ["not_stated", "Not stated"]], "Any");
}

function applyFeedPayload(data, replace) {
  if (replace) feed.rows.clear();
  for (const r of data.rows) feed.rows.set(r.group_key, r);
  if (!replace && data.keys && data.keys.length) {
    const live = new Set(data.keys);
    for (const k of [...feed.rows.keys()]) if (!live.has(k)) feed.rows.delete(k);
  }
  feed.stamp = data.stamp;
}

function memberTotal() {
  let n = 0;
  for (const r of feed.rows.values()) n += r.member_count || 1;
  return n;
}

async function loadFeed() {
  const data = await api("/api/feed");
  if (data) {
    applyFeedPayload(data, true);
    refreshFilterOptions();
    if (!feed.filtersRestored) {
      writeFilters(feed.savedFilters || {});
      feed.filtersRestored = true;
    }
  }
  feed.lastCheck = new Date();
  renderFeed();
}

async function pollFeed() {
  if (feed.loading) return;
  feed.loading = true;
  try {
    const since = feed.stamp ? feed.stamp.last_change : "";
    const seen = feed.stamp ? "&count=" + encodeURIComponent(feed.stamp.count) : "";
    const data = await api("/api/changes?since=" + encodeURIComponent(since) + seen);
    if (data.changed) {
      applyFeedPayload(data, data.full);
      if (!data.full && memberTotal() !== data.stamp.count) {
        // something closed or moved between groups that the incremental update cannot see
        await loadFeed();
      } else {
        refreshFilterOptions();
        renderFeed();
      }
    }
    feed.lastCheck = new Date();
    setStatus("");
  } catch (e) {
    setStatus("check failed: " + e.message);
  } finally {
    feed.loading = false;
    feed.nextAt = Date.now() + POLL_MS;
  }
}

let statusError = "";
function setStatus(err) {
  statusError = err;
  updateStatus();
}

function updateStatus() {
  const s = document.getElementById("status");
  if (!s) return;
  const last = feed.lastCheck ? "last check " + clock(feed.lastCheck) : "not checked yet";
  const next = Math.max(0, Math.round((feed.nextAt - Date.now()) / 1000));
  s.textContent = (statusError ? statusError + " · " : "") + last + " · next in " + next + " s";
}

function saveFiltersSoon() {
  clearTimeout(feed.saveTimer);
  feed.saveTimer = setTimeout(() => {
    api("/api/ui-state", { method: "PUT", body: { last_filters: readFilters() } }).catch(() => {});
  }, 800);
}

async function markAllSeen() {
  const st = await api("/api/ui-state", { method: "PUT", body: { mark_all_seen: true } });
  feed.visitSince = st.last_visit_at || st.server_now;
  sessionStorage.setItem("visitSince", feed.visitSince);
  renderFeed();
}

async function initFeed() {
  highlightNav("feed");
  const st = await api("/api/ui-state");
  feed.savedFilters = st.last_filters || {};
  // A reload inside the same tab keeps the marks; a new tab starts from the stored last visit.
  feed.visitSince = sessionStorage.getItem("visitSince") || st.last_visit_at || st.server_now;
  sessionStorage.setItem("visitSince", feed.visitSince);

  for (const id of Object.values(FILTER_IDS)) {
    const n = document.getElementById(id);
    const handler = () => { feed.shown = PAGE_SIZE; renderFeed(); saveFiltersSoon(); };
    n.addEventListener(n.type === "search" || n.type === "number" ? "input" : "change", handler);
  }
  document.getElementById("b-reset").addEventListener("click", () => {
    writeFilters({ role: "", group: "", company: "", workplace: "", jobtype: "", expmin: "", expmax: "",
      expunstated: true, nosponsor: false, us: false, search: "" });
    feed.shown = PAGE_SIZE; renderFeed(); saveFiltersSoon();
  });
  document.getElementById("b-seen").addEventListener("click", () => markAllSeen().catch((e) => setStatus(e.message)));
  document.getElementById("b-more").addEventListener("click", () => { feed.shown += PAGE_SIZE; renderFeed(); });
  // Closing the tab ends the visit: the next visit's NEW mark starts from now.
  window.addEventListener("pagehide", () => {
    fetch("/api/ui-state", { method: "PUT", keepalive: true,
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ mark_all_seen: true }) })
      .catch(() => {});
  });

  await loadFeed();
  feed.nextAt = Date.now() + POLL_MS;
  setInterval(updateStatus, 1000);
  setInterval(pollFeed, POLL_MS);
  setInterval(renderFeed, 60000);  // keeps "12 min ago" fresh
}

// ---------- job detail ----------

function factValue(name, v) {
  if (v === null || v === undefined || v === "") return "not stated";
  if (typeof v === "boolean") return v ? "yes" : "no";
  return String(v).replace(/_/g, " ");
}

async function initJob() {
  highlightNav("feed");
  const id = new URLSearchParams(location.search).get("id");
  const msg = document.getElementById("msg");
  if (!id || !/^\d+$/.test(id)) { msg.textContent = "No job id given."; return; }
  let j;
  try { j = await api("/api/job/" + id); } catch (e) { msg.textContent = "Could not load job: " + e.message; return; }
  document.title = j.title;
  document.getElementById("j-title").textContent = j.title;
  const link = document.getElementById("j-link");
  link.append(extLink(j.url, "Open the company's posting"));
  if (j.state !== "open") link.append(el("span", { class: "tag", text: "closed" }));

  const ai = j.ai_model ? j.ai_state + " (" + j.ai_model + ")" : j.ai_state;
  const info = [
    ["Company", j.company_name + (j.company_groups.length ? " (" + j.company_groups.join(", ") + ")" : "")],
    ["Source", j.company_ats_type + (j.source_family ? " / " + j.source_family : "") + (j.company_is_delayed ? " (delayed source)" : "")],
    ["Role", j.role ? pretty(j.role) : "none"],
    ["Matched keyword", j.role_keyword || ""],
    ["Location judgement", j.location_status ? pretty(j.location_status) : ""],
    ["Arrangement", j.workplace ? pretty(j.workplace) : "not stated"],
    ["Job type", j.employment_type ? pretty(j.employment_type) : "not stated"],
    ["Department", j.department || ""],
    ["Posted", j.posted_at ? when(j.posted_at) : "not stated"],
    ["First seen", when(j.first_seen_at) + " (" + ago(j.first_seen_at) + ")"],
    ["Last seen", when(j.last_seen_at)],
    ["Details fetched", j.details_fetched ? "yes" : "no"],
    ["AI reading", ai],
    ["Shown in feed", j.shown ? "yes" : "no" + (j.hidden_reasons.length ? " (" + j.hidden_reasons.join(", ") + ")" : "")],
    ["Labels", (j.labels || []).join(", ")],
  ];
  const tb = document.querySelector("#j-info tbody");
  for (const [k, v] of info) tb.append(el("tr", {}, el("th", { text: k }), el("td", { text: v })));

  const ul = document.getElementById("j-locs");
  const locs = j.all_locations.length ? j.all_locations : ["(none listed)"];
  for (const l of locs) ul.append(el("li", { text: l }));
  if (j.members.length > 1) {
    const li = el("li", { class: "sub", text: j.members.length + " postings for this job: " });
    j.members.forEach((m, i) => {
      li.append(extLink(m.url, "#" + (i + 1)), " ");
    });
    ul.append(li);
  }

  const fb = document.querySelector("#j-facts tbody");
  if (!j.fact_rows.length) {
    fb.append(el("tr", {}, el("td", { colspan: 4, text: "Details have not been fetched for this job yet." })));
  }
  for (const f of j.fact_rows) {
    const by = f.source ? (f.source === "ai" && f.model ? "ai (" + f.model + ")" : f.source) : "";
    fb.append(el("tr", {},
      el("td", { text: pretty(f.field) }),
      el("td", { text: factValue(f.field, f.value) + (f.unsure ? " (unsure)" : "") }),
      el("td", { text: by }),
      el("td", { text: f.evidence || "" })));
  }
  document.getElementById("msg").hidden = true;
  document.getElementById("job").hidden = false;
}

// ---------- settings ----------

let settingsState = null;

function lines(text) {
  return text.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
}

function buildRoleBlocks(payload) {
  const host = clear(document.getElementById("roles"));
  for (const role of payload.role_order) {
    const rule = payload.settings.roles[role];
    const inc = el("textarea", { id: "inc-" + role, "aria-label": pretty(role) + " include" });
    const exc = el("textarea", { id: "exc-" + role, "aria-label": pretty(role) + " exclude" });
    inc.value = rule.include.join("\n");
    exc.value = rule.exclude.join("\n");
    host.append(el("div", { class: "role" }, el("h3", { text: pretty(role) }),
      el("div", { class: "role-cols" },
        el("label", {}, "Include", inc), el("label", {}, "Exclude", exc))));
  }
}

const MODE_TEXT = {
  open_ended_show_all: "show them, whatever the number",
  open_ended_2_to_6: "show only 2+ through 6+",
  min_in_range: "show only when the minimum is within the range",
};

function fillSettings(payload) {
  settingsState = payload;
  const s = payload.settings;
  buildRoleBlocks(payload);
  document.getElementById("s-expmin").value = s.experience_min;
  document.getElementById("s-expmax").value = s.experience_max;
  const mode = clear(document.getElementById("s-expmode"));
  for (const m of payload.experience_modes) mode.append(el("option", { value: m, text: MODE_TEXT[m] || m }));
  mode.value = s.experience_mode;
  const types = clear(document.getElementById("s-types"));
  for (const t of payload.employment_types) {
    types.append(el("label", {}, el("input", { type: "checkbox", value: t, checked: s.job_types_shown.includes(t) }),
      " " + pretty(t) + "  "));
  }
  document.getElementById("s-nosponsor").checked = s.hide_no_sponsorship;
  document.getElementById("s-us").checked = s.show_us_person_only;

  const tb = clear(document.querySelector("#info tbody"));
  const i = payload.info;
  for (const [k, v] of [["Company list", i.companies_csv], ["AI chain", i.ai_chain_yaml],
    ["App config", i.app_yaml], ["Companies loaded", i.companies_loaded]]) {
    tb.append(el("tr", {}, el("th", { text: k }), el("td", { text: v })));
  }
}

function collectSettings() {
  const roles = {};
  for (const role of settingsState.role_order) {
    const base = settingsState.settings.roles[role];
    roles[role] = {
      include: lines(document.getElementById("inc-" + role).value),
      exclude: lines(document.getElementById("exc-" + role).value),
      include_requires: base.include_requires || {},
      exclude_unless: base.exclude_unless || {},
    };
  }
  return {
    roles,
    experience_min: parseInt(document.getElementById("s-expmin").value, 10),
    experience_max: parseInt(document.getElementById("s-expmax").value, 10),
    experience_mode: document.getElementById("s-expmode").value,
    job_types_shown: [...document.querySelectorAll("#s-types input:checked")].map((n) => n.value),
    hide_no_sponsorship: document.getElementById("s-nosponsor").checked,
    show_us_person_only: document.getElementById("s-us").checked,
  };
}

async function initSettings() {
  highlightNav("settings");
  const msg = document.getElementById("msg");
  try {
    fillSettings(await api("/api/settings"));
  } catch (e) {
    msg.textContent = "Could not load settings: " + e.message;
    return;
  }
  msg.hidden = true;
  const form = document.getElementById("form");
  form.hidden = false;
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const out = document.getElementById("save-msg");
    out.className = "";
    out.textContent = "Saving...";
    try {
      fillSettings(await api("/api/settings", { method: "PUT", body: collectSettings() }));
      out.className = "ok";
      out.textContent = "Saved " + clock(new Date()) + ". Stored jobs are being re-checked.";
    } catch (e) {
      out.className = "bad";
      out.textContent = "Not saved: " + e.message;
    }
  });
}

// ---------- health ----------

const healthState = { problemsOnly: false };

function kvRows(tbody, pairs) {
  clear(tbody);
  for (const [k, v] of pairs) tbody.append(el("tr", {}, el("th", { text: k }), el("td", { text: v })));
}

function simpleRows(tbody, rows, cols) {
  clear(tbody);
  for (const r of rows) {
    tbody.append(el("tr", {}, ...cols.map((c) => {
      const v = c(r);
      return v && v.nodeType ? v : el("td", { text: v === null || v === undefined ? "" : v });
    })));
  }
}

function statusCell(text, cls) {
  return el("td", { class: cls || "", text });
}

function runPairs(h) {
  const sch = h.scheduler || {};
  const run = h.summary.running;
  const last = h.summary.last_run;
  const pairs = [
    ["Running now", sch.is_running || run ? "yes" : "no"],
    ["Next run", sch.next_run_at ? when(sch.next_run_at) : "not scheduled"],
  ];
  if (last) {
    pairs.push(["Last run started", when(last.started_at) + " (" + ago(last.started_at) + ")"],
      ["Last run duration", last.finished_at ? fmtDuration(last.duration_s) : "still running"],
      ["Requests", last.requests + " (" + last.not_modified + " not modified)"],
      ["Companies checked", last.companies_checked],
      ["New jobs / matches", last.new_jobs + " / " + last.matches],
      ["Errors", last.errors],
      ["Deadline hit", last.deadline_hit ? "yes, " + (last.carried_over || []).length + " carried over" : "no"]);
    if (last.notes) pairs.push(["Notes", last.notes]);
  } else {
    pairs.push(["Last run", "none yet"]);
  }
  pairs.push(["Open matches in feed", h.summary.matches]);
  for (const [k, v] of Object.entries(sch)) {
    if (k !== "is_running" && k !== "next_run_at" && (typeof v !== "object" || v === null)) {
      pairs.push([pretty(k), v === null ? "" : v]);
    }
  }
  return pairs;
}

function renderCoverage(h) {
  const st = h.summary.by_status;
  simpleRows(document.querySelector("#h-status tbody"), Object.keys(st).sort(),
    [(s) => pretty(s), (s) => st[s].companies, (s) => st[s].baselining]);

  const fam = h.summary.by_family;
  const statuses = [...new Set(Object.values(fam).flatMap((f) => Object.keys(f).filter((k) => k !== "total")))].sort();
  const thead = clear(document.querySelector("#h-family thead"));
  thead.append(el("tr", {}, el("th", { text: "ATS family" }), el("th", { text: "Total" }),
    ...statuses.map((s) => el("th", { text: pretty(s) }))));
  simpleRows(document.querySelector("#h-family tbody"), Object.keys(fam).sort(),
    [(f) => f || "(none)", (f) => fam[f].total, ...statuses.map((s) => (f) => fam[f][s] || 0)]);
  const t = h.summary;
  document.getElementById("h-ccount").textContent =
    t.companies_total + " companies, " + t.companies_enabled + " enabled";
}

function chainState(r) {
  if (r.state) return [String(r.state), r.state === "healthy" ? "ok" : r.state === "unhealthy" ? "bad" : "warn"];
  if (r.healthy === false) return ["unhealthy", "bad"];
  if (r.cooldown_until && Date.parse(r.cooldown_until) > Date.now()) return ["cooling down", "warn"];
  return ["healthy", "ok"];
}

function renderChain(h) {
  document.getElementById("h-queue").textContent = "Jobs waiting for AI: " + h.ai_queue;
  const rows = Array.isArray(h.ai_chain) ? h.ai_chain : [];
  const body = clear(document.querySelector("#h-ai tbody"));
  for (const r of rows) {
    const key = r.entry_key || r.key || r.name || "";
    const label = r.label || (r.provider && r.model ? r.provider + " / " + r.model : key);
    const [stateText, cls] = chainState(r);
    const btn = el("button", { type: "button", text: "Retest", onclick: async () => {
      btn.disabled = true;
      try { await api("/api/health/retest-ai/" + encodeURIComponent(key).replace(/%2F/g, "/"), { method: "POST" }); }
      catch (e) { btn.textContent = "Failed: " + e.message; return; }
      btn.disabled = false;
      loadHealth();
    } });
    body.append(el("tr", {},
      el("td", { text: label }), statusCell(stateText, cls),
      el("td", { text: when(r.cooldown_until || r.unhealthy_until) }),
      el("td", { text: r.reason || "" }),
      el("td", { text: r.calls_today ?? "" }), el("td", { text: r.tokens_today ?? "" }),
      el("td", {}, key ? btn : "")));
  }
  if (!rows.length) body.append(el("tr", {}, el("td", { colspan: 7, text: "No AI chain entries reported." })));
}

function renderHealth(h) {
  kvRows(document.querySelector("#h-runs tbody"), runPairs(h));
  simpleRows(document.querySelector("#h-cycles tbody"), [...(h.summary.runs_last_day || [])].reverse(), [
    (r) => when(r.started_at), (r) => r.finished_at ? fmtDuration(r.duration_s) : "running", (r) => r.requests,
    (r) => r.not_modified, (r) => r.companies_checked, (r) => r.new_jobs, (r) => r.matches,
    (r) => r.errors, (r) => (r.deadline_hit ? "deadline hit; " : "") + (r.notes || "")]);
  renderCoverage(h);
  renderChain(h);
  const statusCls = (s) => (s === "working" ? "ok" : s === "needs_review" ? "warn" : "bad");
  simpleRows(document.querySelector("#h-companies tbody"), h.companies, [
    (c) => el("td", {}, c.name, c.enabled ? "" : el("span", { class: "tag", text: "disabled" }),
      c.state !== "live" && c.status === "working" ? el("span", { class: "tag", text: "baselining" }) : null),
    (c) => statusCell(pretty(c.status), statusCls(c.status)),
    (c) => c.status_reason || c.last_error || "",
    (c) => c.ats_type ? c.ats_type + (c.ats_id ? " / " + c.ats_id : "") : "",
    (c) => c.last_success_at ? when(c.last_success_at) : "never",
    (c) => c.open_jobs_seen ?? "", (c) => c.matches, (c) => c.consecutive_failures || ""]);
}

async function loadHealth() {
  const s = document.getElementById("status");
  try {
    renderHealth(await api("/api/health" + (healthState.problemsOnly ? "?problems_only=true" : "")));
    s.textContent = "updated " + clock(new Date());
  } catch (e) {
    s.textContent = "could not load: " + e.message;
  }
}

async function initHealth() {
  highlightNav("health");
  document.getElementById("h-problems").addEventListener("change", (ev) => {
    healthState.problemsOnly = ev.target.checked;
    loadHealth();
  });
  document.getElementById("b-run").addEventListener("click", async () => {
    const out = document.getElementById("run-msg");
    out.textContent = "Requesting...";
    try {
      const res = await api("/api/run-now", { method: "POST" });
      const started = !(res && res.result && res.result.started === false);
      out.textContent = started ? "Requested " + clock(new Date()) + "." : "A check is already running.";
    }
    catch (e) { out.textContent = "Failed: " + e.message; }
    loadHealth();
  });
  await loadHealth();
  setInterval(loadHealth, 30000);
}

// ---------- start ----------

const PAGES = { feed: initFeed, job: initJob, settings: initSettings, health: initHealth };
document.addEventListener("DOMContentLoaded", () => {
  const init = PAGES[document.body.dataset.page];
  if (init) init().catch((e) => {
    const m = document.getElementById("msg") || document.getElementById("status");
    if (m) m.textContent = "Error: " + e.message;
  });
});
