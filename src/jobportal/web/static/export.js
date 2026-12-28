"use strict";
// The feed's Export: turns the jobs the filters show right now into a file, or puts them on the clipboard.
// The owner picks which fields go in (link, title, description, ...) and the format (CSV for Excel, text, JSON).
// Everything is built here in the browser from the rows the feed already holds; only job descriptions are
// asked from the app (POST /api/descriptions), because the feed rows do not carry them.
// Third-party text (titles, descriptions) only ever goes into the exported file, never into the page as HTML.
(function () {
  const J = JobsApp;
  const STORE_KEY = "jobs.export";       // localStorage: the fields and format chosen last time
  const CHUNK = 200;                     // job ids per descriptions request
  const CELL_MAX = 32000;                // Excel cuts a cell at 32,767 characters
  const BOM = String.fromCharCode(0xfeff);   // tells Excel the CSV is UTF-8

  const FIELDS = [
    { key: "title", label: "Title" },
    { key: "company", label: "Company" },
    { key: "location", label: "Location" },
    { key: "link", label: "Link" },
    { key: "role", label: "Role" },
    { key: "level", label: "Level" },
    { key: "arrangement", label: "Workplace" },
    { key: "job_type", label: "Job type" },
    { key: "experience", label: "Experience" },
    { key: "visa", label: "Visa sponsorship" },
    { key: "posted", label: "Posted" },
    { key: "first_seen", label: "First seen" },
    { key: "lists", label: "Company lists" },
    { key: "notes", label: "Notes" },
    { key: "description", label: "Job description" },
  ];
  const FORMATS = [
    { value: "csv", label: "CSV for Excel" },
    { value: "text", label: "Text" },
    { value: "json", label: "JSON" },
  ];
  const DEFAULT_FIELDS = ["title", "company", "location", "link"];

  const state = { fields: new Set(DEFAULT_FIELDS), format: "csv" };
  let current = { rows: [], ctx: {} };   // what open() was given
  let busy = false;
  let dlg = null;
  const ui = { boxes: new Map() };

  // ---------------------------------------------------------------------------------------- remembered choices

  function loadChoices() {
    try {
      const saved = JSON.parse(window.localStorage.getItem(STORE_KEY) || "null");
      if (!saved || typeof saved !== "object") return;
      const fields = (Array.isArray(saved.fields) ? saved.fields : []).filter((k) => FIELDS.some((f) => f.key === k));
      if (fields.length) state.fields = new Set(fields);
      if (FORMATS.some((f) => f.value === saved.format)) state.format = saved.format;
    } catch (e) { /* storage blocked or old data: keep the defaults */ }
  }

  function saveChoices() {
    try {
      window.localStorage.setItem(STORE_KEY, JSON.stringify({ fields: [...state.fields], format: state.format }));
    } catch (e) { /* storage blocked */ }
  }

  // ---------------------------------------------------------------------------------------- values

  const pad = (n) => String(n).padStart(2, "0");

  /** A moment in the PC's own time, "2026-12-08 14:05": sorts and filters well in a spreadsheet. */
  function localStamp(value) {
    const d = J.parseTime(value);
    if (!d) return "";
    return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()) + " " + pad(d.getHours()) + ":" + pad(d.getMinutes());
  }

  /** The posting's own date. A date without a time of day (00:00:00 UTC) stays a plain day. */
  function postedText(value) {
    if (!value) return "";
    return /T00:00:00(\.0+)?Z$/.test(String(value)) ? String(value).slice(0, 10) : localStamp(value);
  }

  /** Every place of a feed row: its own and those of the postings grouped under it, each once. */
  function allLocations(r) {
    const out = [];
    const add = (x) => {
      const t = String(x === null || x === undefined ? "" : x).trim();
      if (t && !out.includes(t)) out.push(t);
    };
    for (const l of Array.isArray(r.locations) ? r.locations : []) add(l);
    for (const m of Array.isArray(r.members) ? r.members : []) for (const l of Array.isArray(m && m[2]) ? m[2] : []) add(l);
    return out;
  }

  function valueOf(key, r, ctx) {
    switch (key) {
      case "title": return r.title || "";
      case "company": return r.company_name || "";
      case "location": return allLocations(r).join("; ");
      case "link": return r.url || "";
      case "role": return r.role ? J.roleName(r.role) : "";
      case "level": return typeof ctx.level === "function" ? ctx.level(r) || "" : "";
      case "arrangement": return r.workplace ? J.workplaceName(r.workplace) : "";
      case "job_type": return r.employment_type ? J.employmentName(r.employment_type) : "";
      case "experience": {
        const years = J.experienceText(r.min_years, r.max_years, true);
        return years && (r.labels || []).includes("experience preferred") ? years + " preferred" : years;
      }
      case "visa": return r.sponsorship === "offered" ? "Offered" : (r.sponsorship === "not_offered" ? "Not offered" : "");
      case "posted": return postedText(r.posted_at);
      case "first_seen": return localStamp(r.first_seen_at);
      case "lists": return (Array.isArray(r.company_groups) ? r.company_groups : []).map((g) => J.groupName(g)).join("; ");
      case "notes": return (Array.isArray(r.labels) ? r.labels : []).join("; ");
      case "description": return ctx.descriptions.get(r.id) || "";
      default: return "";
    }
  }

  // ---------------------------------------------------------------------------------------- formats

  const str = (v) => String(v === null || v === undefined ? "" : v);

  function csvCell(value) {
    let s = str(value);
    if (s.length > CELL_MAX) s = s.slice(0, CELL_MAX) + " [cut]";
    // A posting's text must never run as a spreadsheet formula: a leading =, +, - or @ gets an apostrophe.
    if (/^[=+\-@\t\r]/.test(s)) s = "'" + s;
    return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }

  function toCsv(fields, table) {
    const lines = [fields.map((f) => csvCell(f.label)).join(",")];
    for (const row of table) lines.push(row.map(csvCell).join(","));
    return BOM + lines.join("\r\n") + "\r\n";
  }

  /** For the clipboard: tab-separated, so a paste lands in spreadsheet columns. One line per job. */
  function toTsv(fields, table) {
    const cell = (v) => {
      const s = str(v).replace(/[\t\r\n]+/g, " ").trim();
      return /^[=+\-@]/.test(s) ? "'" + s : s;
    };
    return [fields.map((f) => f.label).join("\t"), ...table.map((row) => row.map(cell).join("\t"))].join("\n") + "\n";
  }

  /** One field: one value per line (a list of links to paste into a link opener). Several fields: a labelled
   *  block per job. */
  function toText(fields, table) {
    const long = fields.some((f) => f.key === "description");
    if (fields.length === 1 && !long) {
      return table.map((row) => str(row[0]).trim()).filter(Boolean).join("\n") + "\n";
    }
    const blocks = table.map((row) => fields.map((f, i) => {
      const v = str(row[i]).trim();
      if (!v) return null;
      return f.key === "description" ? f.label + ":\n" + v : f.label + ": " + v;
    }).filter(Boolean).join("\n")).filter(Boolean);
    return blocks.join(long ? "\n\n" + "-".repeat(72) + "\n\n" : "\n\n") + "\n";
  }

  function toJson(fields, table) {
    const list = table.map((row) => {
      const o = {};
      fields.forEach((f, i) => { o[f.key] = row[i]; });
      return o;
    });
    return JSON.stringify(list, null, 2) + "\n";
  }

  // ---------------------------------------------------------------------------------------- work

  async function fetchDescriptions(rows, onProgress) {
    const out = new Map();
    const ids = rows.map((r) => r.id).filter((id) => Number.isInteger(id));
    for (let i = 0; i < ids.length; i += CHUNK) {
      const data = await J.api("/api/descriptions", { method: "POST", body: { ids: ids.slice(i, i + CHUNK) } });
      const found = (data && data.descriptions) || {};
      for (const k of Object.keys(found)) out.set(Number(k), found[k]);
      onProgress(Math.min(i + CHUNK, ids.length), ids.length);
    }
    return out;
  }

  function download(name, text, mime) {
    const url = URL.createObjectURL(new Blob([text], { type: mime + ";charset=utf-8" }));
    const a = el("a", { href: url, download: name, hidden: true });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  }

  function fileStamp() {
    const d = new Date();
    return d.getFullYear() + pad(d.getMonth() + 1) + pad(d.getDate()) + "-" + pad(d.getHours()) + pad(d.getMinutes());
  }

  function chosenFields() {
    return FIELDS.filter((f) => state.fields.has(f.key));
  }

  async function run(action) {
    const fields = chosenFields();
    const rows = current.rows;
    if (busy || !fields.length || !rows.length) return;
    busy = true;
    paint();
    try {
      let descriptions = new Map();
      if (state.fields.has("description")) {
        setStatus("Reading descriptions…");
        ui.progress.hidden = false;
        ui.progress.firstChild.style.width = "0%";
        descriptions = await fetchDescriptions(rows, (done, total) => {
          setStatus("Fetching descriptions, " + J.fmtNumber(done) + " of " + J.fmtNumber(total) + "…");
          ui.progress.firstChild.style.width = (total ? done / total * 100 : 100) + "%";
        });
      }
      const ctx = { level: current.ctx.level, descriptions };
      const table = rows.map((r) => fields.map((f) => valueOf(f.key, r, ctx)));
      const jobs = J.plural(rows.length, "job");
      if (action === "copy") {
        const text = state.format === "csv" ? toTsv(fields, table) : (state.format === "json" ? toJson(fields, table) : toText(fields, table));
        await J.copyText(text, { message: "Copied " + jobs + "." });
      } else {
        const name = "jobs-" + fileStamp();
        if (state.format === "csv") download(name + ".csv", toCsv(fields, table), "text/csv");
        else if (state.format === "json") download(name + ".json", toJson(fields, table), "application/json");
        else download(name + ".txt", toText(fields, table), "text/plain");
        J.toast("Saved " + jobs + " to your Downloads folder.", { kind: "good" });
      }
      let note = "";
      if (state.fields.has("description")) {
        const missing = rows.filter((r) => !descriptions.get(r.id)).length;
        if (missing) note = J.plural(missing, "job") + " had no description stored yet; " + (missing === 1 ? "it is" : "they are") + " blank.";
      }
      setStatus(note);
    } catch (e) {
      setStatus("");
      J.toast("The export did not work: " + J.errorText(e), { kind: "problem" });
    } finally {
      busy = false;
      if (ui.progress) ui.progress.hidden = true;
      paint();
    }
  }

  // ---------------------------------------------------------------------------------------- the window

  function setStatus(text) {
    if (ui.status) ui.status.textContent = text || "";
  }

  function hintText() {
    const fields = chosenFields();
    if (!fields.length) return "Tick at least one thing to include.";
    const parts = [];
    if (state.format === "csv") parts.push("Opens in Excel, one row per job. Copy puts the same table on the clipboard, ready to paste into a sheet.");
    else if (state.format === "json") parts.push("A list of records, for other tools.");
    else if (fields.length === 1 && fields[0].key === "link") parts.push("One link per line: paste it into a link opener to open them all.");
    else if (fields.length === 1 && fields[0].key !== "description") parts.push("One value per line.");
    else parts.push("A short block per job, with a blank line between jobs.");
    if (state.fields.has("description")) parts.push("Descriptions are read from this PC; a job whose description has not been read yet stays blank.");
    return parts.join(" ");
  }

  function paint() {
    if (!dlg) return;
    const n = current.rows.length;
    ui.title.textContent = n ? "Export " + J.plural(n, "job") : "Export";
    ui.count.textContent = n
      ? J.plural(n, "job") + ": " + (current.ctx.what || "everything your filters show right now") + ". A job posted in several places counts once."
      : "No job matches your filters, so there is nothing to export.";
    for (const [key, box] of ui.boxes) {
      box.checked = state.fields.has(key);
      box.disabled = busy;
    }
    ui.format.set(state.format);
    ui.hint.textContent = hintText();
    const blocked = busy || !n || state.fields.size === 0;
    ui.copy.disabled = blocked;
    ui.save.disabled = blocked;
    ui.pickLinks.disabled = busy;
    ui.pickAll.disabled = busy;
    dlg.classList.toggle("is-busy", busy);
  }

  function choose(fields, format) {
    state.fields = new Set(fields);
    state.format = format;
    saveChoices();
    setStatus("");
    paint();
  }

  function close() {
    if (!dlg) return;
    if (typeof dlg.close === "function" && dlg.open) dlg.close();
    else dlg.removeAttribute("open");
  }

  function build() {
    if (dlg) return;
    loadChoices();

    ui.count = el("p", { class: "dlg__lead" });
    ui.pickLinks = el("button", { type: "button", class: "btn btn--sm", onclick: () => choose(["link"], "text") }, "Links only");
    ui.pickAll = el("button", { type: "button", class: "btn btn--sm", onclick: () => choose(FIELDS.map((f) => f.key), "csv") }, "Everything, for Excel");

    const grid = el("div", { class: "export-fields", role: "group", "aria-label": "What to include" });
    for (const f of FIELDS) {
      const box = el("input", { type: "checkbox" });
      box.addEventListener("change", () => {
        if (box.checked) state.fields.add(f.key); else state.fields.delete(f.key);
        saveChoices();
        setStatus("");
        paint();
      });
      ui.boxes.set(f.key, box);
      grid.append(el("label", { class: "type-tile export-tile" }, box, el("span", { text: f.label }),
        f.key === "description" ? el("span", { class: "export-tile__hint", text: "Fetched when you export" }) : null));
    }

    ui.format = J.segmented({
      label: "Format", options: FORMATS, value: state.format, class: "seg--full",
      onChange: (v) => { state.format = v; saveChoices(); setStatus(""); paint(); },
    });
    ui.hint = el("p", { class: "dlg__hint" });
    ui.status = el("span", { class: "dlg__status", role: "status", "aria-live": "polite" });
    ui.progress = el("div", { class: "dlg__progress", hidden: true }, el("span", { class: "dlg__progress-bar" }));
    ui.title = el("h2", { class: "dlg__title", id: "export-title", text: "Export" });
    ui.copy = el("button", { type: "button", class: "btn", onclick: () => run("copy") }, J.icon("copy"), "Copy");
    ui.save = el("button", { type: "button", class: "btn btn--primary", onclick: () => run("save") }, J.icon("download"), "Download");

    dlg = el("dialog", { class: "dlg", "aria-labelledby": "export-title" },
      el("div", { class: "dlg__head" },
        ui.title,
        el("button", { type: "button", class: "btn btn--sm btn--quiet dlg__close", "aria-label": "Close", onclick: close }, J.icon("close"))),
      el("div", { class: "dlg__body" },
        ui.count,
        el("div", { class: "dlg__picks" }, el("span", { class: "dlg__label", text: "Quick picks" }), ui.pickLinks, ui.pickAll),
        el("div", {}, el("p", { class: "dlg__label", text: "What to include" }), grid),
        el("div", {}, el("p", { class: "dlg__label", text: "Format" }), ui.format.el),
        ui.hint),
      ui.progress,
      el("div", { class: "dlg__foot" }, ui.status, ui.copy, ui.save));
    // a click on the dimmed area around the window closes it
    dlg.addEventListener("click", (ev) => { if (ev.target === dlg && !busy) close(); });
    dlg.addEventListener("cancel", (ev) => { if (busy) ev.preventDefault(); });
    document.body.append(dlg);
  }

  /** open(rows, ctx): rows = the feed rows to export, in the order shown; ctx.level(row) -> the level text;
   *  ctx.what = what the rows are when they are not "everything the filters show" (e.g. "the jobs you ticked"). */
  function open(rows, ctx) {
    build();
    current = { rows: Array.isArray(rows) ? rows : [], ctx: ctx || {} };
    setStatus("");
    paint();
    if (typeof dlg.showModal === "function") {
      if (!dlg.open) dlg.showModal();
    } else {
      dlg.setAttribute("open", "");
    }
  }

  window.JobsExport = { open };
})();
