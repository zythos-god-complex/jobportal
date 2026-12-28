"use strict";
// Shared script for all four pages (loaded before the page's own script). Plain ES2020, no build step.
//
// Rules this file keeps (the CSP allows only same-origin scripts and styles):
//   * all third-party text (titles, companies, locations, reasons, errors) goes in with textContent /
//     createTextNode / el() only, never as HTML; links are checked with safeUrl and get rel="noopener noreferrer";
//   * no inline styles: bars are sized with element.style.width (CSSOM), which the CSP allows.
//
// Global names kept from the old app.js (page code written against them keeps working):
//   el clear safeUrl extLink api pretty ago when fmtDuration clock highlightNav
// Everything else lives on window.JobsApp (documented in the report of the foundation step and below).

// ================================================================================================ DOM

/** el(tag, attrs, ...children). attrs: class (string|array), text, dataset {..}, on<event> functions, any other
 *  attribute (true => empty attribute, false/null/undefined => skipped). "style", innerHTML and outerHTML are
 *  ignored on purpose. href/src with a javascript:, data: or vbscript: scheme are dropped. Children: nodes or
 *  anything else (turned into text); null/undefined/false skipped. */
function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = Array.isArray(v) ? v.filter(Boolean).join(" ") : String(v);
    else if (k === "text") node.textContent = String(v);
    else if (k === "style" || k === "innerHTML" || k === "outerHTML") continue;
    else if (k === "dataset") Object.assign(node.dataset, v);
    else if (k.length > 2 && k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2).toLowerCase(), v);
    else if ((k === "href" || k === "src" || k === "action" || k === "formaction") && /^\s*(javascript|data|vbscript):/i.test(String(v))) continue;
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

/** A new-tab link to a third-party page, or a plain span when the address is not http(s).
 *  opts: {class, title, children: [nodes appended after the text]} */
function extLink(url, text, opts) {
  const o = opts || {};
  const href = safeUrl(url);
  const kids = o.children || [];
  if (!href) return el("span", { class: o.class, title: o.title }, text, ...kids);
  return el("a", { href, target: "_blank", rel: "noopener noreferrer", class: o.class, title: o.title }, text, ...kids);
}

/** JSON fetch. Objects as `body` are sent as JSON. Returns the parsed body, or null for 304.
 *  Throws Error(message) for HTTP errors (message = the server's "detail"), with .status set; a failed
 *  connection throws Error("Can't reach the app") with .network = true. */
async function api(path, opts) {
  const o = Object.assign({ headers: {} }, opts || {});
  if (o.body !== undefined && typeof o.body !== "string") {
    o.body = JSON.stringify(o.body);
    o.headers["Content-Type"] = "application/json";
  }
  let r;
  try {
    r = await fetch(path, o);
  } catch (e) {
    const err = new Error("Can't reach the app");
    err.network = true;
    throw err;
  }
  if (r.status === 304) return null;
  let data = null;
  try { data = await r.json(); } catch (e) { /* no body */ }
  if (!r.ok) {
    const d = data && data.detail;
    const err = new Error(typeof d === "string" ? d : (d ? JSON.stringify(d) : "HTTP " + r.status));
    err.status = r.status;
    throw err;
  }
  return data;
}

// ================================================================================================ names and formats

const Fmt = (function () {
const DASH = "–";
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

/** "some_value" -> "Some value" (fallback for names the tables below do not know). */
function pretty(s) {
  if (s === null || s === undefined || s === "") return "";
  const t = String(s).replace(/_/g, " ");
  return t.charAt(0).toUpperCase() + t.slice(1);
}

function parseTime(v) {
  if (v instanceof Date) return isNaN(v) ? null : v;
  if (v === null || v === undefined || v === "") return null;
  const d = new Date(v);
  return isNaN(d) ? null : d;
}
function sameDay(a, b) {
  return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
}
function fmtClockTime(d) {
  const h = d.getHours();
  return (h % 12 || 12) + ":" + String(d.getMinutes()).padStart(2, "0") + " " + (h >= 12 ? "pm" : "am");
}
function fmtDayMonth(d, now) {
  const base = d.getDate() + " " + MONTHS[d.getMonth()];
  return d.getFullYear() === now.getFullYear() ? base : base + " " + d.getFullYear();
}

/** "8 Dec, 9:03 am" (the year only when it is not this year). Empty string for no value. */
function when(v) {
  const d = parseTime(v);
  if (!d) return v ? String(v) : "";
  return fmtDayMonth(d, new Date()) + ", " + fmtClockTime(d);
}

/** "Mon 7 Dec, 9:03 am": like when() with the weekday, for tooltips. */
function whenLong(v) {
  const d = parseTime(v);
  if (!d) return v ? String(v) : "";
  return WEEKDAYS[d.getDay()] + " " + when(d);
}

/** "9:03 am" */
function clock(v) {
  const d = parseTime(v);
  return d ? fmtClockTime(d) : "";
}

/** A posting's own date. Many boards give a day only (stored as midnight UTC): shown as "8 Dec" with no time. */
function fmtPosted(v) {
  if (!v) return "";
  if (/T00:00:00(\.0+)?(Z|\+00:00)?$/.test(String(v))) {
    const d = parseTime(v);
    if (!d) return String(v);
    const utc = new Date(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate());
    return fmtDayMonth(utc, new Date());
  }
  return when(v);
}

/** The day a posting was published, for the feed's Posted column: "Today", "Yesterday", "8 Dec". A date without a time of
 *  day is stored as midnight UTC and is taken as that calendar day, wherever this PC is. */
function postedDay(v) {
  const d = parseTime(v);
  if (!d) return "";
  const day = /T00:00:00(\.0+)?(Z|\+00:00)?$/.test(String(v)) ? new Date(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()) : d;
  const now = new Date();
  if (sameDay(day, now)) return "Today";
  if (sameDay(day, new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1))) return "Yesterday";
  return fmtDayMonth(day, now);
}

/** Recent times as people say them: "just now", "4 min ago", "2 h ago", "Yesterday 4:12 pm", "7 Dec". */
function ago(v) {
  const d = parseTime(v);
  if (!d) return "";
  const now = new Date();
  const s = Math.max(0, Math.round((now - d) / 1000));
  if (s < 60) return "just now";
  const m = Math.floor(s / 60);
  if (m < 60) return m + " min ago";
  if (sameDay(d, now)) return Math.floor(m / 60) + " h ago";
  const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
  if (sameDay(d, yesterday)) return "Yesterday " + fmtClockTime(d);
  return fmtDayMonth(d, now);
}

/** The feed's time gutter: "now", "4m", "17m", "2h", then the weekday ("Mon"), then "7 Dec". */
function gutterTime(v) {
  const d = parseTime(v);
  if (!d) return "";
  const now = new Date();
  const s = Math.max(0, Math.round((now - d) / 1000));
  if (s < 60) return "now";
  const m = Math.floor(s / 60);
  if (m < 60) return m + "m";
  const h = Math.floor(m / 60);
  if (h < 24) return h + "h";
  if (s < 6 * 86400) return WEEKDAYS[d.getDay()];
  return fmtDayMonth(d, now);
}

/** Day heading: "Today", "Yesterday", "Mon 7 Dec". dayKey() gives the same day the same string. */
function dayHeading(v) {
  const d = parseTime(v);
  if (!d) return "";
  const now = new Date();
  if (sameDay(d, now)) return "Today";
  if (sameDay(d, new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1))) return "Yesterday";
  return WEEKDAYS[d.getDay()] + " " + fmtDayMonth(d, now);
}
function dayKey(v) {
  const d = parseTime(v);
  if (!d) return "";
  return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
}

/** Seconds as a short span: "under a minute", "11 min", "1 h 27 min", "3 d". */
function fmtSpan(seconds) {
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return "under a minute";
  const m = Math.round(s / 60);
  if (m < 60) return m + " min";
  const h = Math.floor(m / 60);
  if (h < 48) return h + " h" + (m % 60 ? " " + (m % 60) + " min" : "");
  return Math.floor(h / 24) + " d";
}

/** "seen 1 h 27 min later" (when the app first saw a job after the board's own posted time); "" if unknown. */
function lagText(postedAt, firstSeenAt) {
  if (!postedAt || /T00:00:00(\.0+)?(Z|\+00:00)?$/.test(String(postedAt))) return "";
  const p = parseTime(postedAt);
  const f = parseTime(firstSeenAt);
  if (!p || !f) return "";
  const lag = (f - p) / 1000;
  if (lag < 0) return "";
  if (lag < 60) return "seen within a minute";
  return "seen " + fmtSpan(lag) + " later";
}

/** "11 min", "under a minute" or "due now" until a future time. */
function untilText(v) {
  const d = parseTime(v);
  if (!d) return "";
  const s = (d - new Date()) / 1000;
  return s <= 0 ? "due now" : fmtSpan(s);
}

/** Durations from the runs table: "45 s", "11.9 min", "1 h 52 min". */
function fmtDuration(sec) {
  if (sec === null || sec === undefined) return "";
  if (sec < 90) return Math.round(sec) + " s";
  const min = sec / 60;
  if (min < 100) return min.toFixed(1) + " min";
  return Math.floor(min / 60) + " h " + Math.round(min % 60) + " min";
}

function fmtNumber(n) {
  if (n === null || n === undefined || n === "") return DASH;
  const x = Number(n);
  return isNaN(x) ? String(n) : x.toLocaleString("en-US");
}
function plural(n, one, many) {
  return fmtNumber(n) + " " + (Number(n) === 1 ? one : (many || one + "s"));
}

const ROLE_NAMES = {
  product_manager: "Product Manager", business_analyst: "Business Analyst", ai_engineer: "AI Engineer",
  software_engineer: "Software Engineer", cybersecurity: "Cybersecurity",
};
const GROUP_NAMES = {
  fortune500: "Fortune 500", sp500: "S&P 500", unicorn: "Unicorn", cloud100: "Cloud 100", ai50: "AI 50",
  fast500: "Fast 500", "vc-a16z": "a16z", "vc-sequoia": "Sequoia", "vc-accel": "Accel", "vc-benchmark": "Benchmark",
  community: "Board directory",
};
const ATS_NAMES = {
  ashby: "Ashby", greenhouse: "Greenhouse", lever: "Lever", workday: "Workday", workable: "Workable", icims: "iCIMS",
  jobvite: "Jobvite", taleo: "Taleo", successfactors: "SuccessFactors", smartrecruiters: "SmartRecruiters",
  phenom: "Phenom", eightfold: "Eightfold", oracle: "Oracle Recruiting", generic: "Careers page",
  amazon: "Amazon Jobs", rippling: "Rippling", gem: "Gem", bamboohr: "BambooHR", pinpoint: "Pinpoint", recruitee: "Recruitee",
  breezy: "Breezy HR", teamtailor: "Teamtailor", jazzhr: "JazzHR", paylocity: "Paylocity",
  "(not detected)": "Not detected", "": "Not detected",
};
const WORKPLACE_NAMES = { onsite: "On-site", hybrid: "Hybrid", remote: "Remote", not_stated: "Not stated" };
const EMPLOYMENT_NAMES = {
  full_time: "Full-time", part_time: "Part-time", contract: "Contract", contract_to_hire: "Contract-to-hire",
  internship: "Internship", temporary: "Temporary", other: "Other", not_stated: "Not stated",
};
const LOCATION_STATUS_NAMES = { us: "United States", non_us: "Outside the US", unclear: "Not clear" };
const AI_STATE_NAMES = {
  not_needed: "Not needed", pending: "AI checking", done: "Read by AI", failed: "AI failed", skipped_optout: "Skipped",
};
const FACT_NAMES = {
  min_years: "Minimum years", max_years: "Maximum years", sponsorship: "Visa sponsorship", citizen_only: "US citizens only",
  us_person_only: "US persons only", clearance: "Security clearance", job_type: "Job type", workplace: "Workplace",
};
const SPONSORSHIP_NAMES = { offered: "Sponsors visas", not_offered: "No sponsorship", not_mentioned: "Not mentioned" };
const CLEARANCE_NAMES = { none: "Not required", preferred: "Preferred", required: "Required" };
const FACT_SOURCE_NAMES = { rules: "Rules", ai: "AI", ats: "Job board" };
const COMPANY_STATUS_NAMES = { working: "Working", blocked: "Blocked", needs_review: "Needs review", unsupported: "Not supported" };
const CHAIN_STATE_NAMES = { healthy: "Healthy", cooling: "Cooling down", unhealthy: "Unhealthy" };
const EXPERIENCE_MODE_NAMES = {
  open_ended_show_all: "Show them all", open_ended_2_to_6: "Only 2+ through 6+", min_in_range: "Only if the minimum is in range",
};

const nameFrom = (map, key) => (key === null || key === undefined ? "" : (key in map ? map[key] : pretty(key)));
const roleName = (v) => nameFrom(ROLE_NAMES, v);
const groupName = (v) => (v in GROUP_NAMES ? GROUP_NAMES[v] : pretty(String(v || "").replace(/^vc-/, "")));
const atsName = (v) => nameFrom(ATS_NAMES, v === undefined ? "" : v);
const workplaceName = (v) => nameFrom(WORKPLACE_NAMES, v);
const employmentName = (v) => nameFrom(EMPLOYMENT_NAMES, v);
const locationStatusName = (v) => nameFrom(LOCATION_STATUS_NAMES, v);
const aiStateName = (v) => nameFrom(AI_STATE_NAMES, v);
const factName = (v) => nameFrom(FACT_NAMES, v);
const sponsorshipName = (v) => nameFrom(SPONSORSHIP_NAMES, v);
const companyStatusName = (v) => nameFrom(COMPANY_STATUS_NAMES, v);
const experienceModeName = (v) => nameFrom(EXPERIENCE_MODE_NAMES, v);

/** Where a fact came from: "Rules", "Job board", "AI (model name)". */
function sourceName(source, model) {
  if (!source) return "";
  if (source === "ai") return model ? "AI (" + model + ")" : "AI";
  return nameFrom(FACT_SOURCE_NAMES, source);
}

/** A fact value in words ("Full-time", "No sponsorship", "Yes"); "Not stated" for none. */
function factValue(field, v) {
  if (v === null || v === undefined || v === "") return "Not stated";
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (field === "sponsorship") return sponsorshipName(v);
  if (field === "clearance") return nameFrom(CLEARANCE_NAMES, v);
  if (field === "job_type") return employmentName(v);
  if (field === "workplace") return workplaceName(v);
  if (field === "min_years" || field === "max_years") return String(v);
  return pretty(v);
}

/** Years asked for: "7+ yrs", "3 to 5 yrs", "5 yrs"; long form "7+ years". "" when the posting states none. */
function experienceText(min, max, long) {
  const unit = (n) => (long ? (n === 1 ? "year" : "years") : (n === 1 ? "yr" : "yrs"));
  const has = (x) => x !== null && x !== undefined;
  if (!has(min) && !has(max)) return "";
  if (has(min) && !has(max)) return min + "+ " + unit(min);
  if (!has(min)) return "up to " + max + " " + unit(max);
  if (min === max) return min + " " + unit(min);
  return min + " to " + max + " " + unit(max);
}

/** An unknown value: a quiet dash, with "Not stated" for hover and screen readers. */
function dash(what) {
  const label = what || "Not stated";
  return el("span", { class: "dash", title: label },
    el("span", { "aria-hidden": "true", text: DASH }), el("span", { class: "sr-only", text: label }));
}

  return { DASH, parseTime, when, whenLong, clock, fmtPosted, postedDay, ago, gutterTime, dayHeading, dayKey, fmtSpan, lagText, untilText, fmtDuration, fmtNumber, plural, pretty, roleName, groupName, atsName, workplaceName, employmentName, locationStatusName, aiStateName, factName, factValue, sponsorshipName, companyStatusName, experienceModeName, sourceName, experienceText, dash, ROLE_NAMES, GROUP_NAMES, ATS_NAMES, WORKPLACE_NAMES, EMPLOYMENT_NAMES, LOCATION_STATUS_NAMES, AI_STATE_NAMES, FACT_NAMES, SPONSORSHIP_NAMES, CLEARANCE_NAMES, FACT_SOURCE_NAMES, COMPANY_STATUS_NAMES, CHAIN_STATE_NAMES };
})();

// Old global names (kept for code written against the previous app.js).
function pretty(s) { return Fmt.pretty(s); }
function when(v) { return Fmt.when(v); }
function clock(v) { return Fmt.clock(v); }
function ago(v) { return Fmt.ago(v); }
function fmtDuration(sec) { return Fmt.fmtDuration(sec); }

function highlightNav(page) {
  const a = document.getElementById("nav-" + page);
  if (a) {
    a.setAttribute("aria-current", "page");
    a.append(el("span", { class: "nav-ind", "aria-hidden": "true" }));   // the underline; it slides between pages (view transition)
  }
}

// ================================================================================================ JobsApp

const JobsApp = (function () {
  const {
    DASH, parseTime, whenLong, fmtPosted, postedDay, gutterTime, dayHeading, dayKey, fmtSpan, lagText, untilText, fmtNumber, plural,
    roleName, groupName, atsName, workplaceName, employmentName, locationStatusName, aiStateName, factName, factValue,
    sponsorshipName, companyStatusName, experienceModeName, sourceName, experienceText, dash,
    ROLE_NAMES, GROUP_NAMES, ATS_NAMES, WORKPLACE_NAMES, EMPLOYMENT_NAMES, LOCATION_STATUS_NAMES, AI_STATE_NAMES,
    FACT_NAMES, SPONSORSHIP_NAMES, CLEARANCE_NAMES, FACT_SOURCE_NAMES, COMPANY_STATUS_NAMES, CHAIN_STATE_NAMES,
  } = Fmt;
  const UI_SCALE = 1.12;                 // the whole interface is 1.12 times the plan (see style.css)
  const ICON_URL = "/static/icons.svg";
  const SVG_NS = "http://www.w3.org/2000/svg";
  const STATUS_MS = 20000;
  const STALE_MIN = 30;
  const DOWN_TEXT = "Can't reach the app. Is it running? Use start.bat.";

  const clamp = (x, lo, hi) => Math.min(hi, Math.max(lo, x));
  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  // ---------------------------------------------------------------------------------------- icons and chips

  /** <svg class="icon"><use href="/static/icons.svg#i-NAME"/></svg>. opts: {size: 16, class, label}. Without a
   *  label the icon is hidden from screen readers (it always sits next to words). */
  function icon(name, opts) {
    const o = opts || {};
    const size = Math.round((o.size || 16) * UI_SCALE);
    const svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("data-s", "1");
    svg.setAttribute("class", "icon" + (o.class ? " " + o.class : ""));
    svg.setAttribute("width", String(size));
    svg.setAttribute("height", String(size));
    svg.setAttribute("viewBox", "0 0 16 16");
    svg.setAttribute("focusable", "false");
    if (o.label) {
      svg.setAttribute("role", "img");
      svg.setAttribute("aria-label", o.label);
    } else {
      svg.setAttribute("aria-hidden", "true");
    }
    const use = document.createElementNS(SVG_NS, "use");
    use.setAttribute("href", ICON_URL + "#i-" + name);
    svg.append(use);
    return svg;
  }

  const TONE_ICON = { good: "check-circle", caution: "alert", problem: "block" };

  /** The four chip kinds. kind: "quiet" | "meaning" | "live" | "new".
   *  opts: {tone: "good"|"caution"|"problem" (meaning only), icon: name, title, class}. */
  function chip(kind, label, opts) {
    const o = opts || {};
    const k = ["quiet", "meaning", "live", "new"].includes(kind) ? kind : "quiet";
    const tone = ["good", "caution", "problem"].includes(o.tone) ? o.tone : "caution";
    const node = el("span", {
      class: ["chip", "chip--" + k, k === "meaning" && "chip--" + tone, o.class], title: o.title,
    });
    if (k === "live") node.append(el("span", { class: "dot dot--action dot--pulse", "aria-hidden": "true" }));
    const ic = o.icon || (k === "meaning" ? TONE_ICON[tone] : null);
    if (ic) node.append(icon(ic, { size: 12, class: "chip__icon" }));
    node.append(el("span", { class: "chip__text", text: label }));
    return node;
  }

  // Company logos: the ids of the companies the app holds a picture for (GET /api/logos). The pictures come from
  // this app only (/api/logo/<id>). Until the list is loaded, and for every other company, the letter tile shows.
  const logoIds = new Set();
  let logosPromise = null;
  const logos = {
    /** Loads the list once per page. Never rejects: without it there are simply no logos. */
    load() {
      if (!logosPromise) {
        logosPromise = api("/api/logos").then((d) => {
          for (const id of (d && d.ids) || []) logoIds.add(Number(id));
        }).catch(() => {});
      }
      return logosPromise;
    },
    has: (id) => logoIds.has(Number(id)),
  };

  /** The company tile: its logo when the app holds one (opts.companyId), else a coloured letter.
   *  opts: {large, class, companyId}. */
  function monogram(name, opts) {
    const o = opts || {};
    const s = String(name || "?").trim();
    const m = s.match(/[A-Za-z0-9]/);
    let h = 0;
    for (let i = 0; i < s.length; i += 1) h = (h * 31 + s.charCodeAt(i)) >>> 0;
    const letter = (m ? m[0] : "?").toUpperCase();
    const tile = el("span", {
      class: ["mono-tile", "hue-" + (h % 10), o.large && "mono-tile--lg", o.class], "aria-hidden": "true",
      text: letter,
    });
    if (o.companyId !== undefined && o.companyId !== null && logos.has(o.companyId)) {
      const img = el("img", { src: "/api/logo/" + encodeURIComponent(o.companyId), alt: "", loading: "lazy", decoding: "async" });
      img.addEventListener("error", () => {         // a picture that will not load: back to the letter
        tile.classList.remove("mono-tile--logo");
        tile.textContent = letter;
      });
      tile.textContent = "";
      tile.classList.add("mono-tile--logo");
      tile.append(img);
    }
    return tile;
  }

  /** A phrase chip with a remove button (Settings). onRemove(text) is called on click. */
  function removableChip(text, onRemove) {
    const btn = el("button", { type: "button", class: "chip__remove", "aria-label": "Remove " + text,
      onclick: () => onRemove && onRemove(text) }, icon("close", { size: 12 }));
    return el("span", { class: "chip chip--removable" }, el("span", { class: "chip__text", text }), btn);
  }

  const chips = {
    newMark: () => chip("new", "NEW"),
    aiChecking: () => chip("live", "AI reading", { title: "An AI model is still reading this posting." }),
    group: (g) => chip("quiet", groupName(g)),
    delayed: () => chip("quiet", "Delayed source", { title: "This source lists jobs late; the posting may be older than it looks here." }),
    /** Sponsors visas (good) / No sponsorship (problem) / null when the posting says nothing. */
    visa(sponsorship) {
      if (sponsorship === "offered") return chip("meaning", "Sponsors visas", { tone: "good" });
      if (sponsorship === "not_offered") return chip("meaning", "No sponsorship", { tone: "problem" });
      return null;
    },
    /** Flag chips of a feed row, only those that apply: US persons only, Clearance preferred,
     *  Remote country not stated, Delayed source. Returns an array (possibly empty). */
    flags(row) {
      const out = [];
      const labels = row.labels || [];
      if (row.us_person_hidden) out.push(chip("meaning", "US persons only", { tone: "caution", icon: "flag" }));
      if (labels.includes("clearance preferred")) out.push(chip("meaning", "Clearance preferred", { tone: "caution", icon: "flag" }));
      if (labels.includes("role unsure")) out.push(chip("meaning", "Role unsure", { tone: "caution", title: "The AI sorted this title and could not be sure from the title alone." }));
      if (labels.includes("remote, country not stated")) out.push(chip("quiet", "Remote, country not stated"));
      if (row.is_delayed_source) out.push(chips.delayed());
      return out;
    },
    companyStatus(status) {
      const text = companyStatusName(status);
      if (status === "working") return chip("meaning", text, { tone: "good" });
      if (status === "blocked") return chip("meaning", text, { tone: "problem" });
      if (status === "needs_review") return chip("meaning", text, { tone: "caution" });
      return chip("quiet", text);
    },
    /** AI chain entry state from an ai_chain row ({state, cooldown_until, reason}). */
    chainState(r) {
      const state = r.state || (r.healthy === false ? "unhealthy" : "healthy");
      if (state === "healthy") return chip("meaning", "Healthy", { tone: "good" });
      if (state === "cooling") {
        const until = r.cooldown_until ? " until " + clock(r.cooldown_until) : "";
        return chip("meaning", "Cooling down" + until, { tone: "caution", icon: "clock" });
      }
      return chip("meaning", "Unhealthy", { tone: "problem" });
    },
  };

  // ---------------------------------------------------------------------------------------- progress, skeletons

  /** A progress bar. opts: {value, max = 100, tone: "good"|"caution"|"problem"|undefined (blue), label, tick}
   *  (tick: a mark at that value on the same scale, e.g. the 13 minute limit). Sized with style.width. */
  function progress(opts) {
    const max = opts.max > 0 ? opts.max : 100;
    const value = clamp(Number(opts.value) || 0, 0, max);
    const bar = el("span", { class: "progress__bar" });
    bar.style.width = (value / max * 100) + "%";
    const root = el("div", {
      class: ["progress", opts.tone && "progress--" + opts.tone], role: "progressbar", "aria-valuemin": 0,
      "aria-valuemax": max, "aria-valuenow": value, "aria-label": opts.label,
    }, bar);
    if (opts.tick !== undefined && opts.tick !== null) {
      const tick = el("span", { class: "progress__tick", "aria-hidden": "true" });
      tick.style.left = clamp(opts.tick / max * 100, 0, 100) + "%";
      root.append(tick);
    }
    return root;
  }

  /** A split bar. parts: [{value, tone: "good"|"caution"|"problem"|"action"|"muted", label}], total (default:
   *  the sum). opts: {label}. Described to screen readers as one image. */
  function splitBar(parts, total, opts) {
    const sum = parts.reduce((a, p) => a + (p.value || 0), 0);
    const whole = total > 0 ? total : sum;
    const root = el("div", {
      class: "progress progress--split", role: "img",
      "aria-label": (opts && opts.label ? opts.label + ": " : "") +
        parts.filter((p) => p.value).map((p) => fmtNumber(p.value) + " " + (p.label || p.tone)).join(", "),
    });
    for (const p of parts) {
      if (!p.value || whole <= 0) continue;
      const seg = el("span", { class: "progress__seg progress__seg--" + (p.tone || "action"), title: (p.label || "") + " " + fmtNumber(p.value) });
      seg.style.width = (p.value / whole * 100) + "%";
      root.append(seg);
    }
    return root;
  }

  const SKELETON_TITLE_W = [78, 62, 86, 70, 54, 82];
  const SKELETON_META_W = [46, 38, 52, 42, 34, 48];

  /** n placeholder rows shaped like feed rows (gutter, two lines, trailing chip). Put them in a container with
   *  aria-busy="true". Returns a DocumentFragment. */
  function skeletonRows(n, opts) {
    const frag = document.createDocumentFragment();
    for (let i = 0; i < (n || 6); i += 1) {
      const gutter = el("span", { class: "skeleton skeleton--line" });
      gutter.style.width = "28px";
      const title = el("span", { class: "skeleton skeleton--title" });
      title.style.width = SKELETON_TITLE_W[i % SKELETON_TITLE_W.length] + "%";
      const meta = el("span", { class: "skeleton skeleton--line" });
      meta.style.width = SKELETON_META_W[i % SKELETON_META_W.length] + "%";
      frag.append(el("div", { class: ["skeleton-row", opts && opts.class], "aria-hidden": "true" },
        gutter, el("div", { class: "skeleton-row__lines" }, title, meta), el("span", { class: "skeleton skeleton--chip" })));
    }
    return frag;
  }

  /** n placeholder <tr>s with `cols` cells, for tables. */
  function skeletonTableRows(n, cols) {
    const frag = document.createDocumentFragment();
    for (let i = 0; i < (n || 6); i += 1) {
      const tr = el("tr", { "aria-hidden": "true" });
      for (let c = 0; c < (cols || 4); c += 1) {
        const line = el("span", { class: "skeleton skeleton--line" });
        line.style.width = (c === 0 ? 70 : 40 + ((i + c) % 3) * 15) + "%";
        tr.append(el("td", {}, line));
      }
      frag.append(tr);
    }
    return frag;
  }

  /** n placeholder stat tiles. */
  function skeletonTiles(n) {
    const frag = document.createDocumentFragment();
    for (let i = 0; i < (n || 4); i += 1) {
      const a = el("span", { class: "skeleton skeleton--line" });
      a.style.width = "50%";
      const b = el("span", { class: "skeleton skeleton--title" });
      b.style.width = "70%";
      const c = el("span", { class: "skeleton skeleton--line" });
      c.style.width = "90%";
      frag.append(el("div", { class: "skeleton-tile", "aria-hidden": "true" }, a, b, c));
    }
    return frag;
  }

  /** One grey block (a card-shaped placeholder). height in px. */
  function skeletonBlock(height) {
    const b = el("div", { class: "skeleton skeleton--block", "aria-hidden": "true" });
    if (height) b.style.height = height + "px";
    return b;
  }

  // ---------------------------------------------------------------------------------------- feedback

  function errorText(e) {
    if (e && e.network) return DOWN_TEXT;
    return e && e.message ? e.message : String(e);
  }

  let toastHost = null;
  /** A short message at the bottom right of the window. opts: {kind: "info"|"good"|"problem", ms, action: {label, onClick}}.
   *  Problems stay until closed. Hovering pauses the timer. Returns dismiss(). */
  function toast(message, opts) {
    const o = opts || {};
    if (!toastHost) {
      toastHost = el("div", { class: "toast-host", "aria-live": "polite" });
      document.body.append(toastHost);
    }
    const kind = o.kind || "info";
    let gone = false;
    let timer = null;
    const dismiss = () => {
      if (gone) return;
      gone = true;
      clearTimeout(timer);
      node.classList.add("is-leaving");
      setTimeout(() => node.remove(), reducedMotion() ? 0 : 170);
    };
    const close = el("button", { type: "button", class: "btn btn--icon btn--sm btn--quiet toast__close", "aria-label": "Dismiss", onclick: dismiss }, icon("x-small"));
    const action = o.action ? el("button", { type: "button", class: "link-btn toast__action", text: o.action.label,
      onclick: () => { try { o.action.onClick(); } finally { dismiss(); } } }) : null;
    const node = el("div", { class: ["toast", kind !== "info" && "toast--" + kind], role: kind === "problem" ? "alert" : null },
      kind === "good" ? icon("check-circle") : (kind === "problem" ? icon("alert") : null),
      el("span", { class: "toast__text", text: message }), action, close);
    toastHost.append(node);
    while (toastHost.children.length > 3) toastHost.firstElementChild.remove();
    const ms = o.ms || (o.action ? 8000 : 4000);
    const arm = () => { if (kind !== "problem" || o.ms) timer = setTimeout(dismiss, ms); };
    node.addEventListener("pointerenter", () => clearTimeout(timer));
    node.addEventListener("pointerleave", () => { if (!gone) { clearTimeout(timer); arm(); } });
    arm();
    return dismiss;
  }

  /** fn wrapped so it runs `ms` after the last call. Extra methods: .cancel(), .flush() (run now if pending). */
  function debounce(fn, ms) {
    let timer = null;
    let lastArgs = null;
    const wrapped = (...args) => {
      lastArgs = args;
      clearTimeout(timer);
      timer = setTimeout(() => { timer = null; fn(...lastArgs); }, ms);
    };
    wrapped.cancel = () => { clearTimeout(timer); timer = null; };
    wrapped.flush = () => { if (timer !== null) { clearTimeout(timer); timer = null; fn(...lastArgs); } };
    return wrapped;
  }

  /** Saves the latest value some time after the last change. save(value) may be async.
   *  opts: {delay = 800, onSaving(), onSaved(result), onError(error)}. queue(value) replaces any pending value;
   *  flush() saves now and resolves when done; cancel() drops it; pending is true while a value waits. */
  function debouncedSaver(save, opts) {
    const o = Object.assign({ delay: 800 }, opts || {});
    let timer = null;
    let value;
    let has = false;
    async function run() {
      timer = null;
      if (!has) return;
      const v = value;
      has = false;
      if (o.onSaving) o.onSaving();
      try {
        const r = await save(v);
        if (o.onSaved) o.onSaved(r);
      } catch (e) {
        if (o.onError) o.onError(e);
      }
    }
    return {
      queue(v) { value = v; has = true; clearTimeout(timer); timer = setTimeout(run, o.delay); },
      flush() { clearTimeout(timer); return run(); },
      cancel() { clearTimeout(timer); timer = null; has = false; },
      get pending() { return has; },
    };
  }

  /** The "N unsaved changes / Discard / Save changes" bar. opts: {onSave: async () => (string|void),
   *  onDiscard: () => void, saveLabel, discardLabel}. Append bar.el to <body>. bar.setDirty(n) shows/hides it;
   *  bar.error(msg) turns it red; bar.saved(msg, ms) shows a green confirmation then hides; bar.dirty reads the
   *  count. A rejected onSave shows its message in the bar. */
  function saveBar(opts) {
    let dirty = 0;
    let state = "dirty";
    let timer = null;
    const text = el("span", { class: "savebar__text", role: "status", "aria-live": "polite" });
    const discard = el("button", { type: "button", class: "btn", text: opts.discardLabel || "Discard" });
    const save = el("button", { type: "button", class: "btn btn--primary", text: opts.saveLabel || "Save changes" });
    const root = el("div", { class: "savebar", role: "region", "aria-label": "Unsaved changes", hidden: true }, text, discard, save);

    function show() { root.hidden = false; document.documentElement.dataset.savebar = "on"; }
    function hide() { root.hidden = true; delete document.documentElement.dataset.savebar; }
    function paint(s, msg) {
      state = s;
      root.dataset.state = s;
      text.setAttribute("role", s === "error" ? "alert" : "status");
      text.textContent = msg;
      show();
    }
    const api_ = {
      el: root,
      get dirty() { return dirty; },
      setDirty(n) {
        dirty = n;
        clearTimeout(timer);
        if (n > 0) paint("dirty", n + " unsaved change" + (n === 1 ? "" : "s"));
        else if (state !== "saved") hide();
      },
      error(msg) { clearTimeout(timer); paint("error", msg); },
      saved(msg, ms) {
        clearTimeout(timer);
        paint("saved", msg || "Saved.");
        timer = setTimeout(() => { state = "dirty"; if (dirty > 0) paint("dirty", dirty + " unsaved change" + (dirty === 1 ? "" : "s")); else hide(); }, ms || 4000);
      },
    };
    discard.addEventListener("click", () => { if (opts.onDiscard) opts.onDiscard(); });
    save.addEventListener("click", async () => {
      save.disabled = true;
      save.setAttribute("aria-busy", "true");
      try {
        const msg = await opts.onSave();
        api_.saved(typeof msg === "string" ? msg : "Saved.");
      } catch (e) {
        api_.error("Not saved: " + errorText(e));
      } finally {
        save.disabled = false;
        save.removeAttribute("aria-busy");
      }
    });
    return api_;
  }

  /** Asks before the page is left while isDirty() is true. Returns a function that removes the guard. */
  function warnOnLeave(isDirty) {
    const handler = (ev) => {
      if (!isDirty()) return;
      ev.preventDefault();
      ev.returnValue = "";
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }

  /** Copies text to the clipboard; resolves true/false. Shows a toast unless opts.silent. */
  async function copyText(text, opts) {
    let ok = false;
    try {
      await navigator.clipboard.writeText(text);
      ok = true;
    } catch (e) {
      const ta = el("textarea", { "aria-hidden": "true", tabindex: "-1" });
      ta.value = text;
      document.body.append(ta);
      ta.select();
      try { ok = document.execCommand("copy"); } catch (e2) { ok = false; }
      ta.remove();
    }
    if (!(opts && opts.silent)) toast(ok ? ((opts && opts.message) || "Copied.") : "Could not copy.", { kind: ok ? "good" : "problem" });
    return ok;
  }

  /** True while the user types in a field (page shortcuts must not fire then). */
  function isTyping(ev) {
    const t = ev.target;
    if (!t || !t.tagName) return false;
    return t.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName);
  }

  /** Shows a page-level error banner at the top of #page (used when a page's init throws). */
  function showFatal(e) {
    const host = document.getElementById("page") || document.body;
    host.prepend(el("div", { class: "banner banner--problem", role: "alert" }, icon("alert"), el("span", { text: errorText(e) })));
  }

  // ---------------------------------------------------------------------------------------- motion helpers, popover

  const reduceQuery = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : null;
  /** True when the user asked the system for less motion. Script effects (animate(), count-up, FLIP) skip then. */
  function reducedMotion() { return !!(reduceQuery && reduceQuery.matches); }

  /** A sliding thumb (segmented control) or underline (tabs) that glides to the selected option. Call once per
   *  container; it follows aria-checked / aria-selected / aria-pressed and size changes by itself. */
  function slide(root) {
    if (!root || root.classList.contains("has-thumb")) return;
    const tabs = root.classList.contains("tabs");
    const thumb = el("span", { class: tabs ? "tabs__ind" : "seg__thumb", "aria-hidden": "true" });
    root.classList.add("has-thumb");
    root.append(thumb);
    const SEL = '.seg__btn[aria-checked="true"], .seg__btn[aria-pressed="true"], .tab[aria-selected="true"]';
    let placed = false;
    function place() {
      const cur = root.querySelector(SEL);
      if (!cur || !cur.offsetWidth) { thumb.classList.remove("is-ready"); placed = false; return; }
      if (!placed) thumb.style.transition = "none";
      thumb.style.width = cur.offsetWidth + "px";
      thumb.style.transform = "translateX(" + cur.offsetLeft + "px)";
      if (!placed) {
        void thumb.offsetWidth;
        thumb.style.transition = "";
        thumb.classList.add("is-ready");
        placed = true;
      }
    }
    new MutationObserver(place).observe(root, { attributes: true, subtree: true, attributeFilter: ["aria-checked", "aria-selected", "aria-pressed", "hidden"] });
    if (window.ResizeObserver) {
      const ro = new ResizeObserver(place);
      ro.observe(root);
      for (const c of Array.from(root.children)) if (c !== thumb) ro.observe(c);
    }
    place();
  }

  let openPop = null;
  function closePop(restoreFocus) {
    const p = openPop;
    if (!p) return;
    openPop = null;
    document.removeEventListener("keydown", p.onKey, true);
    document.removeEventListener("pointerdown", p.onDown, true);
    window.removeEventListener("resize", p.onAway);
    window.removeEventListener("scroll", p.onAway, true);
    p.anchor.setAttribute("aria-expanded", "false");
    if (p.opts.onClose) { try { p.opts.onClose(); } catch (e) { console.error(e); } }
    p.node.classList.add("is-leaving");
    setTimeout(() => p.node.remove(), reducedMotion() ? 0 : 130);
    if (restoreFocus && p.anchor.focus) p.anchor.focus();
  }

  /** A small panel under an anchor button (theme menu, status details). build(api) returns a node (or an array);
   *  api = {el, close(), reposition()}. opts: {role: "menu" | "dialog", label, class, onClose}. Closes on Esc, a click
   *  outside, choosing, a resize or a scroll; focus returns to the anchor. Opening the same anchor again closes it.
   *  Menus: arrows, Home and End move between [role^="menuitem"] items. Returns api, or null when it closed one. */
  function popover(anchor, build, opts) {
    const o = opts || {};
    if (openPop && openPop.anchor === anchor) { closePop(true); return null; }
    closePop(false);
    const role = o.role || "menu";
    const node = el("div", { class: ["pop", o.class], role, "aria-label": o.label || null, tabindex: "-1" });
    const api = { el: node, close: () => closePop(true), reposition: () => position() };
    const content = build(api);
    for (const c of Array.isArray(content) ? content : [content]) if (c) node.append(c);
    document.body.append(node);
    function position() {
      const r = anchor.getBoundingClientRect();
      const w = node.offsetWidth;
      const h = node.offsetHeight;
      const right = r.left + r.width / 2 > window.innerWidth / 2;
      let left = right ? r.right - w : r.left;
      left = Math.max(8, Math.min(left, window.innerWidth - w - 8));
      let top = r.bottom + 6;
      const up = top + h > window.innerHeight - 8 && r.top - 6 - h > 8;
      if (up) top = r.top - 6 - h;
      node.style.left = left + "px";
      node.style.top = top + "px";
      node.style.setProperty("--pop-ox", (up ? "bottom " : "top ") + (right ? "right" : "left"));
    }
    position();
    const items = () => Array.from(node.querySelectorAll('[role^="menuitem"]'));
    const onKey = (ev) => {
      if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); closePop(true); return; }
      if (role !== "menu") return;
      const list = items();
      if (!list.length) return;
      const i = list.indexOf(document.activeElement);
      let next = null;
      if (ev.key === "ArrowDown") next = list[(i + 1) % list.length];
      else if (ev.key === "ArrowUp") next = list[(i - 1 + list.length) % list.length];
      else if (ev.key === "Home") next = list[0];
      else if (ev.key === "End") next = list[list.length - 1];
      if (next) { ev.preventDefault(); next.focus(); }
    };
    const onDown = (ev) => { if (!node.contains(ev.target) && !anchor.contains(ev.target)) closePop(false); };
    const onAway = (ev) => { if (ev && ev.type === "scroll" && node.contains(ev.target)) return; closePop(false); };
    document.addEventListener("keydown", onKey, true);
    document.addEventListener("pointerdown", onDown, true);
    window.addEventListener("resize", onAway);
    window.addEventListener("scroll", onAway, true);
    openPop = { anchor, node, opts: o, onKey, onDown, onAway };
    anchor.setAttribute("aria-expanded", "true");
    const first = role === "menu" ? (items().find((b) => b.getAttribute("aria-checked") === "true") || items()[0]) : null;
    (first || node).focus({ preventScroll: true });
    return api;
  }

  // ---------------------------------------------------------------------------------------- widgets

  /** Radio-style button group (arrow keys move and select). opts: {label, options: [{value, label, icon, title}],
   *  value, onChange(value), wrap}. Returns {el, get(), set(value)}. */
  function segmented(opts) {
    let current = opts.value;
    const root = el("div", { class: ["seg", opts.wrap && "seg--wrap", opts.class], role: "radiogroup", "aria-label": opts.label });
    const buttons = opts.options.map((o) => {
      const b = el("button", { type: "button", class: "seg__btn", role: "radio", title: o.title, dataset: { value: String(o.value) } },
        o.icon ? icon(o.icon) : null, o.icon ? el("span", { class: "sr-only", text: o.label }) : o.label);
      b.addEventListener("click", () => set(o.value, true));
      return [o.value, b];
    });
    for (const [, b] of buttons) root.append(b);
    function paint() {
      for (const [v, b] of buttons) {
        b.setAttribute("aria-checked", v === current ? "true" : "false");
        b.tabIndex = v === current ? 0 : -1;
      }
    }
    function set(v, fire) {
      if (v === current && fire) return;
      current = v;
      paint();
      if (fire && opts.onChange) opts.onChange(v);
    }
    root.addEventListener("keydown", (ev) => {
      const keys = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };
      if (!(ev.key in keys)) return;
      ev.preventDefault();
      const i = buttons.findIndex(([v]) => v === current);
      const next = buttons[(i + keys[ev.key] + buttons.length) % buttons.length];
      next[1].focus();
      set(next[0], true);
    });
    paint();
    slide(root);
    return { el: root, get: () => current, set: (v) => set(v, false) };
  }

  /** The Comfortable / Compact switch (remembered in localStorage by theme.js). */
  function densitySwitch() {
    const seg = segmented({
      label: "Row density", value: window.JobsTheme.getDensity(),
      options: [{ value: "comfortable", label: "Comfortable", icon: "rows", title: "Comfortable" }, { value: "compact", label: "Compact", icon: "rows-dense", title: "Compact" }],
      onChange: (v) => window.JobsTheme.setDensity(v),
    });
    window.JobsTheme.onChange((s) => seg.set(s.density));
    return seg.el;
  }

  /** Tab list with the keyboard pattern (arrows, Home, End). opts: {label, tabs: [{id, label, count}], selected,
   *  onSelect(id), idPrefix, panelId}. Returns {el, get(), select(id), setCounts({id: n})}. */
  function tabList(opts) {
    const prefix = opts.idPrefix || "tab";
    let current = opts.selected !== undefined ? opts.selected : opts.tabs[0].id;
    const root = el("div", { class: "tabs", role: "tablist", "aria-label": opts.label });
    const parts = new Map();
    for (const t of opts.tabs) {
      const count = el("span", { class: "tab__count", text: t.count === undefined || t.count === null ? "" : fmtNumber(t.count) });
      const b = el("button", { type: "button", class: "tab", role: "tab", id: prefix + "-" + t.id, "aria-controls": opts.panelId },
        el("span", { text: t.label }), count);
      b.addEventListener("click", () => select(t.id, true));
      parts.set(t.id, { b, count });
      root.append(b);
    }
    function paint() {
      for (const [id, p] of parts) {
        p.b.setAttribute("aria-selected", id === current ? "true" : "false");
        p.b.tabIndex = id === current ? 0 : -1;
      }
    }
    function select(id, fire) {
      if (id === current && fire) return;
      current = id;
      paint();
      if (fire && opts.onSelect) opts.onSelect(id);
    }
    root.addEventListener("keydown", (ev) => {
      const ids = opts.tabs.map((t) => t.id);
      const i = ids.indexOf(current);
      let next = null;
      if (ev.key === "ArrowRight") next = ids[(i + 1) % ids.length];
      else if (ev.key === "ArrowLeft") next = ids[(i - 1 + ids.length) % ids.length];
      else if (ev.key === "Home") next = ids[0];
      else if (ev.key === "End") next = ids[ids.length - 1];
      if (next === null) return;
      ev.preventDefault();
      parts.get(next).b.focus();
      select(next, true);
    });
    paint();
    slide(root);
    return {
      el: root,
      get: () => current,
      select: (id) => select(id, false),
      setCounts(map) {
        for (const [id, n] of Object.entries(map)) {
          const p = parts.get(id);
          if (p) p.count.textContent = n === null || n === undefined ? "" : fmtNumber(n);
        }
      },
    };
  }

  // ---------------------------------------------------------------------------------------- run notes, verdict

  /** The runs.notes text in plain words, as a list of sentences. deadline_hit without a note says so too. */
  function runNotes(run) {
    const out = [];
    for (const raw of String((run && run.notes) || "").split(/;\s*/).filter(Boolean)) {
      let m;
      if (raw === "cancelled") out.push("Stopped by you");
      else if (raw === "interrupted") out.push("Interrupted when the app stopped");
      else if ((m = /^(\d+) companies carried over to the next cycle$/.exec(raw))) out.push("Hit the time limit: " + plural(+m[1], "company", "companies") + " carried over");
      else if (raw === "background work cut off at the deadline") out.push("Hit the time limit during background work");
      else if ((m = /^background: (\d+) company checks, (\d+) details, (\d+) liveness checks, (\d+) closed$/.exec(raw))) {
        out.push("Background: " + m[1] + " company checks, " + m[2] + " postings read, " + m[4] + " closed");
      } else if ((m = /^backfill: (\d+) seen jobs queued for screening$/.exec(raw))) out.push(plural(+m[1], "earlier job") + " queued for screening");
      else if ((m = /^companies\.csv not applied: (.*)$/.exec(raw))) out.push("Company file not applied: " + m[1]);
      else if ((m = /^cycle error: (.*)$/.exec(raw))) out.push("The check failed: " + m[1]);
      else out.push(raw);
    }
    if (run && run.deadline_hit && !out.some((t) => t.startsWith("Hit the time limit"))) out.unshift("Hit the time limit");
    return out;
  }

  /** "running" | "good" | "caution" | "problem" for a run: hollow while running, orange at the limit, red on errors. */
  function runTone(run) {
    if (!run.finished_at) return "running";
    // With thousands of companies a few always fail (a dead board, a site having a bad minute). A check counts
    // as a problem when the check itself failed, or more than 2% of the companies it read did (at least 6).
    const failed = Number(run.errors) || 0;
    const checked = Number(run.companies_checked) || 0;
    if (/cycle error/.test(String(run.notes || "")) || failed > Math.max(5, checked * 0.02)) return "problem";
    if (run.deadline_hit) return "caution";
    return "good";
  }

  const VERDICT = {
    ok: { tone: "good", icon: "check-circle", headline: "Running normally" },
    attention: { tone: "caution", icon: "alert", headline: "Needs attention" },
    down: { tone: "problem", icon: "x-circle", headline: "Not running" },
    first_look: { tone: "action", icon: "clock", headline: "First look in progress" },
  };
  function verdictInfo(level) {
    return VERDICT[level] || { tone: "muted", icon: "info", headline: "Checking" };
  }

  // ---------------------------------------------------------------------------------------- status poller

  const poll = { timer: null, busy: null, fails: 0 };
  let state = { reachable: true, data: null, fetchedAt: 0 };
  let newCountOverride = null;
  let baseTitle = "Jobs";
  let lastPillState = "";
  const statusSubs = new Set();
  const minuteSubs = new Set();
  let tickCount = 0;

  function firstLookOpen(d) {
    return !!(d && d.first_look && d.first_look.total > 0 && d.first_look.done < d.first_look.total);
  }

  /** What the header pill shows: {state: idle|running|first_look|stale|down|loading, text}. */
  function describePill(s) {
    if (!s.reachable) return { state: "down", text: DOWN_TEXT };
    const d = s.data;
    if (!d) return { state: "loading", text: "Checking status…" };
    if (firstLookOpen(d)) {
      return { state: "first_look", text: "First look: " + fmtNumber(d.first_look.done) + " of " + fmtNumber(d.first_look.total) + " companies" };
    }
    if (d.running) return { state: "running", text: "Checking now" };
    const fin = parseTime(d.last_finished_at);
    if (fin && (Date.now() - fin) / 60000 > STALE_MIN) return { state: "stale", text: "Last check " + ago(fin) };
    const next = d.next_run_at ? " · " + (parseTime(d.next_run_at) - Date.now() > 0 ? "next in " + untilText(d.next_run_at) : "next check due") : "";
    if (!fin) return { state: "idle", text: "No check finished yet" + next };
    return { state: "idle", text: "Checked " + ago(fin) + next };
  }

  function effectiveNewCount() {
    if (newCountOverride !== null) return newCountOverride;
    const n = state.data && state.data.new_count;
    return typeof n === "number" ? n : 0;
  }

  function applyTitle() {
    const n = effectiveNewCount();
    document.title = (n > 0 ? "(" + (n > 99 ? "99+" : n) + ") " : "") + baseTitle;
  }

  function renderHeader() {
    const pillState = describePill(state);
    const pill = document.getElementById("status-pill");
    if (pill) {
      pill.dataset.state = pillState.state;
      pill.title = pillState.text;
    }
    const text = document.getElementById("status-text");
    if (text) text.textContent = pillState.text;
    if (pillState.state !== lastPillState) {
      const live = document.getElementById("status-live");
      if (live && lastPillState) {
        if (pillState.state === "idle" && lastPillState === "running") live.textContent = "Check finished";
        else if (pillState.state !== "idle") live.textContent = pillState.text;
      }
      lastPillState = pillState.state;
    }
    const dot = document.getElementById("nav-health-dot");
    if (dot) {
      const level = !state.reachable ? "down" : (state.data ? state.data.level : "");
      dot.dataset.level = level || "";
      const label = level ? verdictInfo(level).headline : "Checking";
      dot.setAttribute("title", "Health: " + label);
      const sr = document.getElementById("nav-health-dot-text");
      if (sr) sr.textContent = " (" + label + ")";
    }
    const n = effectiveNewCount();
    const badge = document.getElementById("nav-new");
    if (badge) {
      badge.hidden = n <= 0;
      const num = document.getElementById("nav-new-n");
      if (num && n > 0 && roll(num, n > 99 ? "99+" : String(n))) {
        badge.classList.remove("is-pop");
        void badge.offsetWidth;
        badge.classList.add("is-pop");
      }
    }
    paintRing();
    applyTitle();
  }

  /** Puts `text` in `node`; when it changed and the page is visible the new digits slide in from below (M13).
   *  Returns true when it changed after the first paint. */
  function roll(node, text) {
    const first = !node.dataset.rolled;
    node.dataset.rolled = "1";
    if (node.textContent === text) return false;
    node.textContent = text;
    if (first || reducedMotion() || document.hidden || !node.animate) return false;
    node.animate([{ transform: "translateY(8px)", opacity: 0 }, { transform: "none", opacity: 1 }],
      { duration: 150, easing: "cubic-bezier(0.16, 1, 0.3, 1)" });
    return true;
  }

  const RING_LEN = 34.56;
  /** The 14 px ring in the status pill: time left until the next check, or first-look progress. */
  function paintRing() {
    const bar = document.getElementById("status-ring-bar");
    if (!bar) return;
    const d = state.data;
    let frac = 0;
    if (state.reachable && d) {
      if (firstLookOpen(d)) frac = clamp(d.first_look.done / d.first_look.total, 0, 1);
      else if (!d.running && d.next_run_at) {
        const total = (d.interval_minutes || 15) * 60000;
        frac = clamp((parseTime(d.next_run_at) - Date.now()) / total, 0, 1);
      }
    }
    bar.style.strokeDashoffset = String(RING_LEN * (1 - frac));
  }

  const secondSubs = new Set();
  function onSecond(cb) {
    secondSubs.add(cb);
    return () => secondSubs.delete(cb);
  }
  function mmss(ms) {
    const s = Math.max(0, Math.round(ms / 1000));
    return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
  }

  /** The panel under the status pill: when the next check comes, how the last one went, first-look progress,
   *  and the reasons behind an "attention" verdict. */
  function wireStatusPill() {
    const pill = document.getElementById("status-pill");
    if (!pill) return;
    let unsub = null;
    function build() {
      const root = el("div", { class: "pop-rows" });
      const nextVal = el("span", { class: "mono" });
      const lastVal = el("span");
      const flBar = el("div");
      const reasons = el("div", { class: "stack stack--tight" });
      const flRow = el("div", { class: "pop-row" }, el("span", { text: "First look" }), el("span", { class: "mono" }));
      const paint = () => {
        const d = state.data;
        if (!state.reachable || !d) {
          root.replaceChildren(el("span", { text: describePill(state).text }));
          return;
        }
        const fin = parseTime(d.last_finished_at);
        if (d.running) nextVal.textContent = "Checking now";
        else if (!d.next_run_at) nextVal.textContent = DASH;
        else {
          const left = parseTime(d.next_run_at) - Date.now();
          nextVal.textContent = left > 0 ? mmss(left) : "due now";
        }
        lastVal.textContent = fin ? ago(fin) + (d.last_duration_s != null ? " · took " + fmtDuration(d.last_duration_s) : "") : "none finished yet";
        const open = firstLookOpen(d);
        flRow.hidden = !open;
        flBar.hidden = !open;
        if (open) {
          flRow.lastChild.textContent = fmtNumber(d.first_look.done) + " of " + fmtNumber(d.first_look.total);
          flBar.replaceChildren(progress({ value: d.first_look.done, max: d.first_look.total, label: "First look" }));
        }
        const rs = d.level === "attention" ? (d.reasons || []).map((r) => r.text).filter(Boolean).slice(0, 4) : [];
        reasons.replaceChildren(...rs.map((t) => el("span", { class: "status status--caution", text: t })));
        reasons.hidden = rs.length === 0;
      };
      root.append(
        el("div", { class: "pop-row" }, el("span", { text: "Next check in" }), nextVal),
        el("div", { class: "pop-row" }, el("span", { text: "Last check" }), lastVal),
        flRow, flBar, reasons,
        el("div", { class: "pop-sep" }),
        el("a", { class: "btn btn--sm", href: "/health.html" }, el("span", { text: "Open Health" }), icon("arrow-right")));
      paint();
      unsub = onSecond(paint);
      return root;
    }
    pill.addEventListener("click", () => {
      popover(pill, build, { role: "dialog", label: "Check status", class: "pop--pad status-pop",
        onClose: () => { if (unsub) unsub(); unsub = null; } });
    });
  }

  function snapshot() {
    const pill = describePill(state);
    return {
      reachable: state.reachable, data: state.data, fetchedAt: state.fetchedAt, pill,
      level: !state.reachable ? "down" : (state.data ? state.data.level : ""), newCount: effectiveNewCount(),
      firstLookOpen: firstLookOpen(state.data),
    };
  }

  function notifyStatus() {
    const snap = snapshot();
    for (const cb of Array.from(statusSubs)) {
      try { cb(snap); } catch (e) { console.error(e); }
    }
  }

  function schedulePoll() {
    clearTimeout(poll.timer);
    poll.timer = setTimeout(pollStatus, poll.fails > 0 ? 4000 : STATUS_MS);
  }

  /** Fetches /api/status now (the poller does this every 20 s by itself). Resolves with the snapshot. */
  function pollStatus() {
    if (poll.busy) return poll.busy;
    poll.busy = (async () => {
      const ctl = new AbortController();
      const killer = setTimeout(() => ctl.abort(), 8000);
      try {
        const since = visit.get();
        const data = await api("/api/status" + (since ? "?since=" + encodeURIComponent(since) : ""), { signal: ctl.signal });
        poll.fails = 0;
        state = { reachable: true, data, fetchedAt: Date.now() };
      } catch (e) {
        poll.fails += 1;
        if (poll.fails >= 2 || !state.data) state = Object.assign({}, state, { reachable: false });
      } finally {
        clearTimeout(killer);
      }
      renderHeader();
      notifyStatus();
      return snapshot();
    })().finally(() => {
      poll.busy = null;
      schedulePoll();
    });
    return poll.busy;
  }

  /** onStatus(cb): cb(snapshot) now (if a status is known) and after every poll. Returns an unsubscribe function.
   *  snapshot: {reachable, data (the /api/status JSON or null), fetchedAt (ms), pill: {state, text},
   *  level ("ok"|"attention"|"down"|"first_look"|""), newCount, firstLookOpen}. */
  function onStatus(cb) {
    statusSubs.add(cb);
    if (state.data || !state.reachable) queueMicrotask(() => { if (statusSubs.has(cb)) cb(snapshot()); });
    return () => statusSubs.delete(cb);
  }

  /** onMinute(cb): cb() about once a minute while the page is open (to refresh "4 min ago" texts). One shared timer. */
  function onMinute(cb) {
    minuteSubs.add(cb);
    return () => minuteSubs.delete(cb);
  }

  /** The count shown on the Feed link and in the tab title. null returns to the server's count. */
  function setNewCount(n) {
    newCountOverride = n === null || n === undefined ? null : Math.max(0, Number(n) || 0);
    renderHeader();
  }

  /** The base browser tab title ("Settings · Jobs"); the new-count prefix is added automatically. */
  function setTitle(t) {
    baseTitle = t;
    applyTitle();
  }

  // ---------------------------------------------------------------------------------------- visit tracking

  let uiStatePromise = null;
  let pageHideHooked = false;
  const filterSaver = debouncedSaver((filters) => api("/api/ui-state", { method: "PUT", body: { last_filters: filters } }), { delay: 800 });

  const visit = {
    /** The NEW boundary of this browser tab (ISO) or null. Rows first seen after it are new. */
    get() {
      try { return window.sessionStorage.getItem("visitSince"); } catch (e) { return null; }
    },
    set(iso) {
      try { window.sessionStorage.setItem("visitSince", iso); } catch (e) { /* private mode */ }
    },
    /** Loads /api/ui-state once: {visitSince, lastFilters, serverNow}. A reload inside the same tab keeps the marks;
     *  a new tab starts from the stored last visit. */
    init() {
      if (!uiStatePromise) {
        uiStatePromise = api("/api/ui-state").then((st) => {
          const since = visit.get() || st.last_visit_at || st.server_now;
          visit.set(since);
          return { visitSince: since, lastFilters: st.last_filters || {}, serverNow: st.server_now };
        });
        uiStatePromise.catch(() => { uiStatePromise = null; });
      }
      return uiStatePromise;
    },
    /** True when a feed row (or anything with first_seen_at) is new in this visit. */
    isNew(row) {
      const since = visit.get();
      return !!since && !!row.first_seen_at && row.first_seen_at > since;
    },
    /** "Mark all seen": stores the visit on the server, moves the boundary to now, zeroes the badge (and drops any
     *  setNewCount override). */
    async markAllSeen() {
      const st = await api("/api/ui-state", { method: "PUT", body: { mark_all_seen: true } });
      const since = st.last_visit_at || st.server_now;
      visit.set(since);
      newCountOverride = null;
      if (state.data) state.data = Object.assign({}, state.data, { new_count: 0 });
      renderHeader();
      const inFlight = poll.busy;            // an answer computed from the old boundary must not win
      if (inFlight) inFlight.then(() => pollStatus()); else pollStatus();
      return since;
    },
    /** Closing the tab ends the visit: the next visit's NEW mark starts from now. Call once from the feed page. */
    endOnPageHide() {
      if (pageHideHooked) return;
      pageHideHooked = true;
      window.addEventListener("pagehide", () => {
        fetch("/api/ui-state", { method: "PUT", keepalive: true, headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ mark_all_seen: true }) }).catch(() => {});
      });
    },
    /** Remembers the feed's filters on the server (debounced 800 ms). `filters` is an object of scalars/lists. */
    queueFilters(filters) { filterSaver.queue(filters); },
  };

  // ---------------------------------------------------------------------------------------- page start-up

  const readyCallbacks = [];
  let initDone = false;

  /** ready(fn): runs fn once the DOM and the shared header are ready (after common.js's own set-up). Returns a
   *  promise; a rejection is shown as an error banner at the top of #page. */
  function ready(fn) {
    return new Promise((resolve) => {
      const run = () => {
        Promise.resolve().then(fn).then(resolve, (e) => { console.error(e); showFatal(e); resolve(); });
      };
      if (initDone) run();
      else readyCallbacks.push(run);
    });
  }

  const THEME_ICON = { system: "monitor", light: "sun", dark: "moon" };
  /** One icon button in the app bar that opens a menu: System, Light, Dark. */
  function wireThemeMenu() {
    const btn = document.getElementById("theme-btn");
    if (!btn || !window.JobsTheme) return;
    const paint = () => {
      const use = btn.querySelector("use");
      if (use) use.setAttribute("href", ICON_URL + "#i-" + THEME_ICON[window.JobsTheme.getTheme()]);
    };
    btn.addEventListener("click", () => {
      popover(btn, (api) => {
        const menu = el("div", { class: "menu" });
        for (const [v, label] of [["system", "System"], ["light", "Light"], ["dark", "Dark"]]) {
          menu.append(el("button", {
            type: "button", class: "menu__item", role: "menuitemradio", "aria-checked": window.JobsTheme.getTheme() === v ? "true" : "false",
            onclick: () => { window.JobsTheme.setTheme(v); api.close(); },
          }, icon(THEME_ICON[v]), el("span", { text: label }), icon("check")));
        }
        return menu;
      }, { role: "menu", label: "Theme" });
    });
    window.JobsTheme.onChange(paint);
    paint();
  }

  /** Icons written into the HTML files (not made by icon()) get the same scale as everything else. */
  function scaleStaticIcons() {
    for (const svg of $$("svg.icon:not([data-s])")) {
      const w = Number(svg.getAttribute("width")) || 16;
      svg.setAttribute("width", String(Math.round(w * UI_SCALE)));
      svg.setAttribute("height", String(Math.round((Number(svg.getAttribute("height")) || w) * UI_SCALE)));
      svg.setAttribute("data-s", "1");
    }
  }

  function init() {
    scaleStaticIcons();
    const page = document.body.dataset.page;
    highlightNav(page === "job" ? "feed" : page);
    baseTitle = document.title || "Jobs";
    wireThemeMenu();
    wireStatusPill();
    renderHeader();
    pollStatus();
    setInterval(() => {
      renderHeader();                       // keeps "Checked 4 min ago" honest between polls
      tickCount += 1;
      if (tickCount % 2 === 0) for (const cb of Array.from(minuteSubs)) { try { cb(); } catch (e) { console.error(e); } }
    }, 30000);
    setInterval(() => {
      if (document.hidden) return;
      paintRing();
      for (const cb of Array.from(secondSubs)) { try { cb(); } catch (e) { console.error(e); } }
    }, 1000);
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && Date.now() - state.fetchedAt > 10000) pollStatus();
    });
    window.addEventListener("online", () => pollStatus());
    initDone = true;
    for (const run of readyCallbacks.splice(0)) run();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();

  return {
    // dom
    el, clear, safeUrl, extLink, api, icon, $, $$, isTyping, showFatal, errorText, ready,
    // names and formats
    DASH, pretty, parseTime, when, whenLong, clock, fmtPosted, postedDay, ago, gutterTime, dayHeading, dayKey, fmtSpan, lagText,
    untilText, fmtDuration, fmtNumber, plural, roleName, groupName, atsName, workplaceName, employmentName,
    locationStatusName, aiStateName, factName, factValue, sponsorshipName, companyStatusName, experienceModeName,
    sourceName, experienceText, dash,
    // components
    chip, chips, removableChip, monogram, logos, progress, splitBar, skeletonRows, skeletonTableRows, skeletonTiles, skeletonBlock,
    segmented, densitySwitch, tabList, popover, slide, roll, reducedMotion, toast, saveBar, warnOnLeave, copyText, debounce, debouncedSaver,
    // run and health helpers
    runNotes, runTone, verdictInfo,
    // status, title, visit
    onStatus, onMinute, refreshStatus: pollStatus, getStatus: snapshot, setNewCount, setTitle, visit,
    // lookup tables (read only)
    names: { ROLE_NAMES, GROUP_NAMES, ATS_NAMES, WORKPLACE_NAMES, EMPLOYMENT_NAMES, LOCATION_STATUS_NAMES, AI_STATE_NAMES,
      FACT_NAMES, SPONSORSHIP_NAMES, CLEARANCE_NAMES, FACT_SOURCE_NAMES, COMPANY_STATUS_NAMES, CHAIN_STATE_NAMES },
    page: document.body ? document.body.dataset.page : "",
  };
})();
window.JobsApp = JobsApp;
