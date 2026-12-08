"use strict";
// Settings page (docs/UI_PLAN.md section 8).
//
// Shape of the PUT body is unchanged from the old page: {roles: {role: {include, exclude, include_requires,
// exclude_unless}}, experience_min, experience_max, experience_mode, job_types_shown, hide_no_sponsorship,
// show_us_person_only}. include_requires and exclude_unless are not editable here; they are sent back exactly as
// the server last returned them.
//
// All third-party or user text (phrases, file paths, server error text) goes through el() / textContent only.
(function () {
  const J = window.JobsApp;
  const { el, clear, icon, chip, removableChip, fmtNumber, plural, roleName, employmentName, experienceText } = J;

  const MAX_PHRASES = 300;       // same limits as routes_settings._check_shape
  const MAX_PHRASE_CHARS = 120;
  const SECTIONS = [
    { id: "sec-roles", label: "Roles" },
    { id: "sec-titles", label: "AI titles" },
    { id: "sec-experience", label: "Experience" },
    { id: "sec-types", label: "Job types" },
    { id: "sec-visibility", label: "Visibility" },
    { id: "sec-files", label: "Files" },
  ];
  const KINDS = ["include", "exclude"];

  let payload = null;      // last response from the server
  let saved = null;        // normalised copy of payload.settings (what the server has)
  let draft = null;        // what the page currently shows
  let bar = null;          // the save bar (created once)
  let removeLeaveGuard = null;
  let ui = null;           // element references, rebuilt by build()
  let lastGoodRange = { lo: 0, hi: 0 };
  const errors = new Map(); // key -> {msg, server}
  const slots = new Map();  // key -> {err, marks: [elements to flag aria-invalid], boxes: [elements to outline]}

  // ------------------------------------------------------------------------------------------------ data helpers

  const clone = (x) => JSON.parse(JSON.stringify(x));

  function normalize(p) {
    const s = p.settings;
    const roles = {};
    for (const role of p.role_order) {
      const rule = (s.roles && s.roles[role]) || {};
      roles[role] = { include: [...(rule.include || [])], exclude: [...(rule.exclude || [])] };
    }
    return {
      roles,
      experience_min: s.experience_min,
      experience_max: s.experience_max,
      experience_mode: s.experience_mode,
      job_types_shown: [...(s.job_types_shown || [])],
      hide_no_sponsorship: !!s.hide_no_sponsorship,
      show_us_person_only: !!s.show_us_person_only,
    };
  }

  /** Size of the difference between two lists, counting repeats. */
  function listDiff(a, b) {
    const counts = new Map();
    for (const x of a) counts.set(x, (counts.get(x) || 0) + 1);
    let n = 0;
    for (const x of b) {
      const c = counts.get(x) || 0;
      if (c > 0) counts.set(x, c - 1);
      else n += 1;
    }
    for (const c of counts.values()) n += c;
    return n;
  }

  function countChanges() {
    if (!saved || !draft) return 0;
    let n = 0;
    for (const role of payload.role_order) {
      for (const kind of KINDS) n += listDiff(saved.roles[role][kind], draft.roles[role][kind]);
    }
    if (draft.experience_min !== saved.experience_min) n += 1;
    if (draft.experience_max !== saved.experience_max) n += 1;
    if (draft.experience_mode !== saved.experience_mode) n += 1;
    n += listDiff(saved.job_types_shown, draft.job_types_shown);
    if (draft.hide_no_sponsorship !== saved.hide_no_sponsorship) n += 1;
    if (draft.show_us_person_only !== saved.show_us_person_only) n += 1;
    return n;
  }

  function pendingText() {
    if (!ui) return false;
    for (const role of payload.role_order) {
      for (const kind of KINDS) if (ui.roles[role][kind].input.value.trim()) return true;
    }
    return false;
  }

  /** The exact object the old page sent. */
  function collect() {
    const roles = {};
    for (const role of payload.role_order) {
      const base = (payload.settings.roles && payload.settings.roles[role]) || {};
      roles[role] = {
        include: [...draft.roles[role].include],
        exclude: [...draft.roles[role].exclude],
        include_requires: base.include_requires || {},
        exclude_unless: base.exclude_unless || {},
      };
    }
    return {
      roles,
      experience_min: draft.experience_min,
      experience_max: draft.experience_max,
      experience_mode: draft.experience_mode,
      job_types_shown: payload.employment_types.filter((t) => draft.job_types_shown.includes(t)),
      hide_no_sponsorship: draft.hide_no_sponsorship,
      show_us_person_only: draft.show_us_person_only,
    };
  }

  function parseYears(text) {
    const t = String(text).trim();
    return /^\d+$/.test(t) ? Number(t) : null;
  }

  // ------------------------------------------------------------------------------------------------ small UI helpers

  function announce(text) {
    const live = document.getElementById("settings-live");
    if (live) live.textContent = text;
  }

  function afterChange() {
    if (bar) bar.setDirty(countChanges());
  }

  function register(key, err, marks, boxes) {
    slots.set(key, { err, marks: marks || [], boxes: boxes || [] });
  }

  function setError(key, msg, server) {
    errors.set(key, { msg, server: !!server });
    paintErrors();
  }

  function clearError(key) {
    if (errors.delete(key)) paintErrors();
  }

  function paintErrors() {
    for (const [key, slot] of slots) {
      const e = errors.get(key);
      slot.err.hidden = !e;
      slot.err.textContent = e ? e.msg : "";
      for (const m of slot.marks) {
        if (e) m.setAttribute("aria-invalid", "true");
        else m.removeAttribute("aria-invalid");
      }
      for (const b of slot.boxes) b.classList.toggle("is-invalid", !!e);
    }
  }

  function errKeyFor(role, kind) { return "role:" + role + ":" + kind; }

  // ------------------------------------------------------------------------------------------------ roles

  function conditionFor(role, kind, phrase) {
    const base = (payload.settings.roles && payload.settings.roles[role]) || {};
    if (kind === "include") {
      const needs = (base.include_requires || {})[phrase];
      return needs && needs.length ? "Also needs " + needs.join(" or ") + " in the title." : "";
    }
    const unless = (base.exclude_unless || {})[phrase];
    return unless && unless.length ? "Ignored when the title also has " + unless.join(" or ") + "." : "";
  }

  function paintChips(role, kind) {
    const g = ui.roles[role][kind];
    for (const li of Array.from(g.ul.querySelectorAll("li.phrase-chip"))) li.remove();
    for (const phrase of draft.roles[role][kind]) {
      const c = removableChip(phrase, () => removePhrase(role, kind, phrase));
      const cond = conditionFor(role, kind, phrase);
      if (cond) c.title = "“" + phrase + "”: " + cond;
      g.ul.insertBefore(el("li", { class: "phrase-chip" }, c), g.addLi);
    }
    if (g.empty) g.empty.hidden = draft.roles[role][kind].length > 0;
  }

  function paintConditions(role) {
    const host = clear(ui.roles[role].conds);
    const base = (payload.settings.roles && payload.settings.roles[role]) || {};
    const lines = [];
    for (const [phrase, needs] of Object.entries(base.include_requires || {})) {
      if (draft.roles[role].include.includes(phrase) && needs.length) {
        lines.push("“" + phrase + "” also needs " + needs.join(" or ") + " in the title.");
      }
    }
    for (const [phrase, unless] of Object.entries(base.exclude_unless || {})) {
      if (draft.roles[role].exclude.includes(phrase) && unless.length) {
        lines.push("“" + phrase + "” is ignored when the title also has " + unless.join(" or ") + ".");
      }
    }
    host.hidden = lines.length === 0;
    for (const line of lines) host.append(el("p", { class: "field__hint", text: line }));
  }

  function paintRoleCount(role) {
    const counts = payload.role_counts;
    const node = ui.roles[role].count;
    if (!counts || counts[role] === undefined || counts[role] === null) {
      node.hidden = true;
      return;
    }
    node.hidden = false;
    node.textContent = plural(counts[role], "job") + " in feed";
  }

  function paintRole(role) {
    for (const kind of KINDS) paintChips(role, kind);
    paintConditions(role);
    paintRoleCount(role);
  }

  function addPhrases(role, kind, rawLines) {
    const list = draft.roles[role][kind];
    const seen = new Set(list.map((x) => x.toLowerCase()));
    const added = [];
    const dups = [];
    let tooLong = 0;
    let full = false;
    for (const raw of rawLines) {
      const t = String(raw).trim().replace(/\s+/g, " ");
      if (!t) continue;
      if (t.length > MAX_PHRASE_CHARS) { tooLong += 1; continue; }
      if (seen.has(t.toLowerCase())) { dups.push(t); continue; }
      if (list.length + added.length >= MAX_PHRASES) { full = true; break; }
      seen.add(t.toLowerCase());
      added.push(t);
    }
    list.push(...added);
    const key = errKeyFor(role, kind);
    if (tooLong) setError(key, "A phrase can be at most " + MAX_PHRASE_CHARS + " characters. Shorten it and press Enter again.", false);
    else if (full) setError(key, "A list can hold at most " + MAX_PHRASES + " phrases.", false);
    else clearError(key);
    paintChips(role, kind);
    paintConditions(role);
    afterChange();
    const name = roleName(role) + " " + kind;
    if (added.length) announce("Added " + (added.length === 1 ? "“" + added[0] + "”" : added.length + " phrases") + " to " + name + ".");
    else if (dups.length && !tooLong) announce("Already in the " + name + " list.");
    return { added: added.length, dups: dups.length, tooLong, full };
  }

  function removePhrase(role, kind, phrase) {
    const list = draft.roles[role][kind];
    const i = list.indexOf(phrase);
    if (i >= 0) list.splice(i, 1);
    clearError(errKeyFor(role, kind));
    paintChips(role, kind);
    paintConditions(role);
    afterChange();
    announce("Removed “" + phrase + "” from " + roleName(role) + " " + kind + ".");
    ui.roles[role][kind].input.focus();
  }

  function commitInput(role, kind) {
    const input = ui.roles[role][kind].input;
    if (!input.value.trim()) {
      input.value = "";
      if (errors.has(errKeyFor(role, kind)) && !errors.get(errKeyFor(role, kind)).server) clearError(errKeyFor(role, kind));
      return;
    }
    const r = addPhrases(role, kind, [input.value]);
    if (!r.tooLong && !r.full) input.value = "";
  }

  function buildGroup(role, kind) {
    const name = roleName(role);
    const label = kind === "include" ? "Include" : "Exclude";
    const hint = kind === "include" ? "A title needs one of these" : "A title must have none of these";
    const key = errKeyFor(role, kind);
    const input = el("input", {
      type: "text", class: "phrase-input", autocomplete: "off", spellcheck: "false", placeholder: "Add a phrase",
      "aria-label": "Add " + kind + " phrase for " + name, "aria-describedby": "err-" + role + "-" + kind,
    });
    const addLi = el("li", { class: "phrase-add" }, input);
    const ul = el("ul", { class: "phrase-list", "aria-label": label + " phrases for " + name }, addLi);
    const err = el("p", { class: "field__error", id: "err-" + role + "-" + kind, hidden: true });
    const empty = kind === "include"
      ? el("p", { class: "field__hint", hidden: true, text: "No include phrases, so this role matches nothing." }) : null;
    input.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") { ev.preventDefault(); commitInput(role, kind); }
    });
    input.addEventListener("blur", () => commitInput(role, kind));
    input.addEventListener("input", () => {
      const e = errors.get(key);
      if (e && !e.server) clearError(key);
    });
    input.addEventListener("paste", (ev) => {
      const text = ev.clipboardData ? ev.clipboardData.getData("text") : "";
      if (!text || !/[\r\n]/.test(text)) return;   // a single line pastes normally; Enter adds it
      ev.preventDefault();
      addPhrases(role, kind, text.split(/\r?\n/));
    });
    register(key, err, [input], [ul]);
    const body = el("div", { class: "phrase-group__body" }, ul, empty, err);
    const node = el("div", { class: "phrase-group" },
      el("div", { class: "phrase-group__label" }, el("span", { class: "phrase-group__name", text: label }),
        el("span", { class: "phrase-group__hint", text: hint })),
      body);
    return { node, ul, addLi, input, empty };
  }

  function buildRole(role) {
    const count = el("span", { class: "role-block__count" });
    const head = el("div", { class: "role-block__head" },
      el("span", { class: "role-dot", "data-role": role }),
      el("h3", { class: "role-block__name", text: roleName(role) }),
      count);
    const inc = buildGroup(role, "include");
    const exc = buildGroup(role, "exclude");
    const conds = el("div", { class: "role-block__conds", hidden: true });
    ui.roles[role] = { count, conds, include: inc, exclude: exc };
    return el("div", { class: "role-block" }, head, inc.node, exc.node, conds);
  }

  // ------------------------------------------------------------------------------------------------ experience

  function minimumShown(mode, lo, hi, low) {
    if (mode === "open_ended_2_to_6") return low >= lo - 1 && low <= hi;
    if (mode === "min_in_range") return low >= lo && low <= hi;
    return true;   // open_ended_show_all
  }

  function rangeShown(lo, hi, low, high) {   // same overlap rule as pipeline/decision._check_experience
    return !(Math.max(low || 0, lo) > Math.min(high, hi));
  }

  function modeInfo(mode, lo, hi) {
    const from = Math.max(0, lo - 1);
    if (mode === "open_ended_show_all") {
      return { title: "Show them all", desc: "A posting that gives only a minimum is shown whatever the number." };
    }
    if (mode === "open_ended_2_to_6") {
      return {
        title: "Only a minimum from " + from + "+ through " + hi + "+",
        desc: "Shown when the minimum is " + from + " to " + hi + " years. This starts one year below your range.",
      };
    }
    if (mode === "min_in_range") {
      return {
        title: "Only if the minimum is inside the range",
        desc: "Shown when the minimum is " + lo + " to " + hi + " years.",
      };
    }
    return { title: J.pretty(mode), desc: "" };
  }

  function exampleChip(text, shown) {
    return shown ? chip("meaning", text + " shown", { tone: "good", icon: "check" })
      : chip("quiet", text + " hidden", { icon: "block" });
  }

  function validateRange() {
    const lo = draft.experience_min;
    const hi = draft.experience_max;
    if (lo === null || hi === null || lo === undefined || hi === undefined) {
      setError("exp", "Enter whole numbers of years, 0 or more.", false);
    } else if (lo > hi) {
      setError("exp", "The first number cannot be higher than the second.", false);
    } else {
      clearError("exp");
      lastGoodRange = { lo, hi };
    }
  }

  function paintExperience() {
    const { lo, hi } = lastGoodRange;
    const stale = errors.has("exp");
    ui.examplesHost.classList.toggle("is-stale", stale);
    const minima = Array.from(new Set([lo - 2, lo - 1, lo, hi, hi + 3].filter((n) => n >= 1))).sort((a, b) => a - b);
    for (const [mode, m] of Object.entries(ui.modes)) {
      const info = modeInfo(mode, lo, hi);
      m.title.textContent = info.title;
      m.desc.textContent = info.desc;
      m.label.classList.toggle("is-selected", draft.experience_mode === mode);
      m.input.checked = draft.experience_mode === mode;
      const ex = clear(m.examples);
      if (info.desc) for (const n of minima) ex.append(exampleChip(experienceText(n, null), minimumShown(mode, lo, hi, n)));
    }
    const insideHigh = Math.min(hi, lo + 2);
    const inside = experienceText(lo, insideHigh, true);
    const outside = experienceText(hi + 2, hi + 4, true);
    const always = clear(ui.always);
    always.append(
      el("span", { class: "exp-always__label", text: "Always, whichever you pick:" }),
      exampleChip("“" + inside + "”", rangeShown(lo, hi, lo, insideHigh)),
      exampleChip("“" + outside + "”", rangeShown(lo, hi, hi + 2, hi + 4)),
      chip("meaning", "No years stated: shown", { tone: "good", icon: "check" }));
  }

  function buildExperience() {
    const errId = "err-exp";
    const minIn = el("input", { type: "number", id: "exp-min", min: 0, max: 40, step: 1, inputmode: "numeric",
      "aria-label": "Fewest years of experience", "aria-describedby": errId });
    const maxIn = el("input", { type: "number", id: "exp-max", min: 0, max: 40, step: 1, inputmode: "numeric",
      "aria-label": "Most years of experience", "aria-describedby": errId });
    const err = el("p", { class: "field__error", id: errId, hidden: true });
    register("exp", err, [minIn, maxIn], []);
    const onInput = () => {
      draft.experience_min = parseYears(minIn.value);
      draft.experience_max = parseYears(maxIn.value);
      validateRange();
      paintExperience();
      afterChange();
    };
    minIn.addEventListener("input", onInput);
    maxIn.addEventListener("input", onInput);
    ui.expMin = minIn;
    ui.expMax = maxIn;

    const modeErr = el("p", { class: "field__error", id: "err-mode", hidden: true });
    const modeBox = el("div", { class: "mode-list" });
    ui.modes = {};
    for (const mode of payload.experience_modes) {
      const input = el("input", { type: "radio", name: "exp-mode", value: mode });
      const title = el("span", { class: "mode__title" });
      const desc = el("span", { class: "mode__desc" });
      const examples = el("span", { class: "mode__examples" });
      const label = el("label", { class: "mode" }, input, el("span", { class: "mode__body" }, title, desc, examples));
      input.addEventListener("change", () => {
        if (!input.checked) return;
        draft.experience_mode = mode;
        clearError("mode");
        paintExperience();
        afterChange();
      });
      ui.modes[mode] = { input, title, desc, examples, label };
      modeBox.append(label);
    }
    const radios = Object.values(ui.modes).map((m) => m.input);
    register("mode", modeErr, radios, [modeBox]);
    ui.always = el("div", { class: "exp-always" });
    ui.examplesHost = el("div", { class: "exp-examples" },
      el("fieldset", { class: "mode-fieldset" },
        el("legend", { class: "mode-fieldset__legend", text: "When a posting gives only a minimum, like “5+ years”:" }),
        modeBox, modeErr),
      ui.always);

    return el("div", { class: "stack" },
      el("fieldset", { class: "exp-range" },
        el("legend", { class: "sr-only", text: "Years of experience wanted" }),
        el("span", { text: "Show postings that ask for" }), minIn, el("span", { text: "to" }), maxIn, el("span", { text: "years." })),
      err,
      ui.examplesHost);
  }

  // ------------------------------------------------------------------------------------------------ job types

  function paintTypes() {
    for (const [t, btn] of Object.entries(ui.typeBtns)) {
      btn.setAttribute("aria-pressed", draft.job_types_shown.includes(t) ? "true" : "false");
    }
    ui.typesHint.hidden = draft.job_types_shown.length > 0;
  }

  function buildTypes() {
    ui.typeBtns = {};
    const row = el("div", { class: "cluster type-chips", role: "group", "aria-label": "Job types shown" });
    for (const t of payload.employment_types) {
      const btn = el("button", { type: "button", class: "chip-toggle", "aria-pressed": "false" },
        icon("check", { size: 12 }), el("span", { text: employmentName(t) }));
      btn.addEventListener("click", () => {
        const i = draft.job_types_shown.indexOf(t);
        if (i >= 0) draft.job_types_shown.splice(i, 1);
        else draft.job_types_shown.push(t);
        clearError("types");
        paintTypes();
        afterChange();
      });
      ui.typeBtns[t] = btn;
      row.append(btn);
    }
    const err = el("p", { class: "field__error", id: "err-types", hidden: true });
    register("types", err, Object.values(ui.typeBtns), [row]);
    ui.typesHint = el("p", { class: "field__hint", hidden: true,
      text: "No type is selected, so only jobs that state no type will show." });
    return el("div", { class: "stack stack--tight" }, row,
      el("p", { class: "field__hint", text: "Jobs that do not state a type are always shown." }), ui.typesHint, err);
  }

  // ------------------------------------------------------------------------------------------------ visibility

  function buildSwitch(key, label, desc) {
    const id = "sw-" + key;
    const input = el("input", { class: "switch__input", type: "checkbox", role: "switch", id, "aria-describedby": id + "-desc" });
    input.addEventListener("change", () => {
      draft[key] = input.checked;
      clearError("vis");
      afterChange();
    });
    ui.switches[key] = input;
    return el("div", { class: "vis-row" },
      el("label", { class: "switch" }, input, el("span", { class: "switch__track" }), el("span", { class: "switch__label", text: label })),
      el("p", { class: "vis-row__desc field__hint", id: id + "-desc", text: desc }));
  }

  function buildVisibility() {
    ui.switches = {};
    const err = el("p", { class: "field__error", id: "err-vis", hidden: true });
    const box = el("div", { class: "stack" },
      buildSwitch("hide_no_sponsorship", "Hide jobs that say they will not sponsor visas",
        "Jobs that say nothing about visas stay visible, and so do jobs that offer sponsorship."),
      buildSwitch("show_us_person_only", "Show jobs flagged “US persons only”",
        "Off: these are hidden from the feed. On: they appear, marked with a flag."),
      err);
    register("vis", err, Object.values(ui.switches), []);
    const locked = el("div", { class: "locked-note" },
      icon("lock"),
      el("p", {},
        el("strong", { text: "Always hidden, and not switchable: " }),
        "security clearance required; US citizens only; postings dated before the app’s first look at that company."));
    return el("div", { class: "stack" }, box, locked);
  }

  // ------------------------------------------------------------------------------------------------ files

  function fileRow(label, path, extra) {
    const copy = el("button", { type: "button", class: "btn btn--sm", "aria-label": "Copy path of " + label.toLowerCase(),
      onclick: () => J.copyText(path, { message: label + " path copied." }) }, icon("copy"), "Copy path");
    return el("div", { class: "file-row" },
      el("div", { class: "file-row__label", text: label }),
      el("div", { class: "file-row__main" },
        el("code", { class: "file-row__path mono", text: path }),
        extra || null),
      copy);
  }

  function companiesNote(info) {
    const parts = [];
    const enabled = info.companies_loaded;
    const total = info.companies_total;
    parts.push(el("span", { text: total === undefined || total === null
      ? fmtNumber(enabled) + " companies enabled"
      : fmtNumber(enabled) + " of " + fmtNumber(total) + " companies enabled" }));
    const n = info.registry_row_problems;
    if (n > 0) {
      parts.push(chip("meaning", n === 1 ? "1 row had a problem" : fmtNumber(n) + " rows had problems", { tone: "caution" }));
      parts.push(el("a", { href: "/health.html", text: "See Health" }));
    } else if (info.registry_ok === true) {
      parts.push(el("span", { class: "muted", text: "No row problems" }));
    }
    if (info.registry_loaded_at) parts.push(el("span", { class: "muted", text: "Loaded " + J.when(info.registry_loaded_at) }));
    const box = el("div", { class: "cluster file-row__note" }, ...parts);
    if (info.registry_fatal) {
      return el("div", { class: "stack stack--tight" }, box,
        el("div", { class: "banner banner--problem", role: "alert" }, icon("alert"),
          el("span", { text: "The company list could not be loaded: " + String(info.registry_fatal) })));
    }
    return box;
  }

  function paintFiles() {
    const info = payload.info || {};
    const host = clear(ui.files);
    host.append(
      fileRow("Company list", info.companies_csv || "", companiesNote(info)),
      fileRow("AI models", info.ai_chain_yaml || ""),
      fileRow("App config", info.app_yaml || ""));
  }

  // ------------------------------------------------------------------------------------------------ titles sorted by AI
  // Separate from the form above: each change is saved at once (PUT /api/titles), there is no Save button for it.

  const TITLES_PAGE = 50;
  const titles = { q: "", role: "", rows: [], total: 0, waiting: 0, enabled: false, busy: false, timer: 0 };

  function buildTitles() {
    const search = el("input", { type: "search", autocomplete: "off", placeholder: "Find a title", "aria-label": "Find a title" });
    search.addEventListener("input", () => {
      titles.q = search.value;
      clearTimeout(titles.timer);
      titles.timer = setTimeout(() => loadTitles(false), 250);
    });
    const filter = el("select", { "aria-label": "Show" },
      el("option", { value: "", text: "All answers" }),
      ...payload.role_order.map((r) => el("option", { value: r, text: roleName(r) })),
      el("option", { value: "none", text: "Not one of my roles" }));
    filter.addEventListener("change", () => { titles.role = filter.value; loadTitles(false); });
    ui.titleMeta = el("p", { class: "title-meta", role: "status", "aria-live": "polite" });
    ui.titleList = el("div", { class: "title-list" });
    ui.titleMore = el("button", { type: "button", class: "btn btn--sm", hidden: true, onclick: () => loadTitles(true) }, "Show more");
    loadTitles(false);
    return el("div", { class: "stack" },
      el("div", { class: "title-tools" }, el("label", { class: "search" }, icon("search"), search), filter),
      ui.titleMeta, ui.titleList, el("div", {}, ui.titleMore));
  }

  async function loadTitles(more) {
    if (titles.busy) return;
    titles.busy = true;
    try {
      const offset = more ? titles.rows.length : 0;
      const data = await J.api("/api/titles?limit=" + TITLES_PAGE + "&offset=" + offset +
        "&q=" + encodeURIComponent(titles.q) + "&role=" + encodeURIComponent(titles.role));
      titles.rows = more ? titles.rows.concat(data.rows || []) : (data.rows || []);
      titles.total = data.total || 0;
      titles.waiting = data.waiting || 0;
      titles.enabled = !!data.enabled;
      renderTitles();
    } catch (e) {
      ui.titleMeta.textContent = "Could not load the titles: " + J.errorText(e);
    } finally {
      titles.busy = false;
    }
  }

  function renderTitles() {
    const bits = [plural(titles.total, "title") + (titles.q || titles.role ? " found" : " sorted so far")];
    if (titles.waiting) bits.push(plural(titles.waiting, "title") + " waiting for the AI");
    if (!titles.enabled) bits.push("the AI is off (no key), so only your phrases and the answers below are used");
    ui.titleMeta.textContent = bits.join(" · ");
    clear(ui.titleList);
    if (!titles.rows.length) {
      ui.titleList.append(el("p", { class: "title-empty", text: titles.q || titles.role
        ? "No titles match."
        : "Nothing yet. The first answers appear a few minutes after a new job arrives whose title matches none of your phrases." }));
    }
    for (const row of titles.rows) ui.titleList.append(titleRow(row));
    ui.titleMore.hidden = titles.rows.length >= titles.total;
  }

  function titleRow(row) {
    const select = el("select", { "aria-label": "Role for " + (row.sample || row.core) },
      el("option", { value: "", text: "Not one of my roles" }),
      ...payload.role_order.map((r) => el("option", { value: r, text: roleName(r) })));
    select.value = row.role || "";
    const tags = el("span", { class: "title-row__tags" });
    const paintTags = () => {
      clear(tags);
      if (row.source === "user") tags.append(chip("quiet", "Your choice"));
      else if (row.unsure) tags.append(chip("meaning", "AI unsure", { tone: "caution" }));
    };
    paintTags();
    const node = el("div", { class: ["title-row", row.role ? "is-role" : "is-none"], dataset: row.role ? { role: row.role } : {} },
      el("span", { class: "role-dot", "aria-hidden": "true" }),
      el("div", { class: "title-row__main" },
        el("span", { class: "title-row__title", text: row.sample || row.core }),
        el("span", { class: "title-row__core", text: row.core })),
      tags, select);
    select.addEventListener("change", async () => {
      const role = select.value;
      select.disabled = true;
      try {
        const out = await J.api("/api/titles", { method: "PUT", body: { core: row.core, role } });
        row.role = role; row.source = "user"; row.unsure = 0;
        node.classList.toggle("is-role", !!role);
        node.classList.toggle("is-none", !role);
        if (role) node.dataset.role = role; else delete node.dataset.role;
        paintTags();
        J.toast("Saved." + (out && out.changed ? " " + plural(out.changed, "job") + " in the feed changed." : "") +
          (out && out.queued ? " " + plural(out.queued, "waiting job") + " will be looked at on the next check." : ""), { kind: "good" });
      } catch (e) {
        select.value = row.role || "";
        J.toast("Could not save: " + J.errorText(e), { kind: "problem" });
      } finally {
        select.disabled = false;
      }
    });
    return node;
  }

  // ------------------------------------------------------------------------------------------------ page assembly

  function section(id, title, intro, body) {
    return el("section", { class: "card settings-section", id, "aria-labelledby": id + "-h" },
      el("h2", { class: "panel-title", id: id + "-h", text: title }),
      intro ? el("p", { class: "settings-section__intro", text: intro }) : null,
      body);
  }

  function setupScrollSpy(links) {
    let current = null;
    let queued = false;
    const set = (id) => {
      if (id === current) return;
      current = id;
      for (const [sid, a] of links) {
        if (sid === id) a.setAttribute("aria-current", "true");
        else a.removeAttribute("aria-current");
      }
    };
    const update = () => {
      queued = false;
      const header = document.querySelector(".app-header");
      const offset = (header ? header.offsetHeight : 52) + 32;
      let active = SECTIONS[0].id;
      for (const s of SECTIONS) {
        const node = document.getElementById(s.id);
        if (node && node.getBoundingClientRect().top - offset <= 0) active = s.id;
      }
      const atBottom = window.scrollY > 0 && window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 2;
      if (atBottom) active = SECTIONS[SECTIONS.length - 1].id;
      set(active);
    };
    const schedule = () => {
      if (!queued) { queued = true; requestAnimationFrame(update); }
    };
    window.addEventListener("scroll", schedule, { passive: true });
    window.addEventListener("resize", schedule);
    for (const [sid, a] of links) a.addEventListener("click", () => set(sid));
    update();
  }

  function build() {
    ui = { roles: {} };
    slots.clear();
    const links = [];
    const list = el("ul", { class: "settings-index__list" });
    for (const s of SECTIONS) {
      const a = el("a", { href: "#" + s.id, text: s.label });
      links.push([s.id, a]);
      list.append(el("li", {}, a));
    }
    const index = el("nav", { class: "settings-index", "aria-label": "Settings sections" }, list);

    const roleHost = el("div", { class: "role-list" });
    for (const role of payload.role_order) roleHost.append(buildRole(role));
    ui.files = el("div", { class: "file-list" });

    const main = el("div", { class: "settings-main" },
      section("sec-roles", "Roles",
        "A job matches a role when its title contains one of the include phrases as whole words and none of the exclude phrases. Type a phrase and press Enter. Paste several lines to add them all.",
        roleHost),
      section("sec-titles", "Titles sorted by AI",
        "A new job whose title matches none of your phrases is sorted by the AI, once, and the answer is remembered. Change any answer here: your choice is final and applies straight away.",
        buildTitles()),
      section("sec-experience", "Experience", null, buildExperience()),
      section("sec-types", "Job types", "Only the selected types are shown.", buildTypes()),
      section("sec-visibility", "Visibility", null, buildVisibility()),
      section("sec-files", "Files", "Where the app reads its configuration. These files are edited outside this page.", ui.files));

    const root = document.getElementById("settings-root");
    clear(root).append(el("div", { class: "settings-layout" }, index, main));
    root.removeAttribute("aria-busy");
    setupScrollSpy(links);
  }

  function paintAll() {
    for (const role of payload.role_order) paintRole(role);
    ui.expMin.value = draft.experience_min === null ? "" : String(draft.experience_min);
    ui.expMax.value = draft.experience_max === null ? "" : String(draft.experience_max);
    validateRange();
    paintExperience();
    paintTypes();
    for (const [key, input] of Object.entries(ui.switches)) input.checked = !!draft[key];
    paintFiles();
    paintErrors();
    afterChange();
  }

  // ------------------------------------------------------------------------------------------------ save and discard

  /** Puts a 422 message next to the field it is about. Returns true when a field was found. */
  function applyServerError(message) {
    const m = String(message);
    let hit = /role (\w+): (include|exclude)\b/.exec(m) || /^(\w+)\.(include|exclude)\b/.exec(m);
    let key = null;
    if (hit && payload.role_order.includes(hit[1])) key = errKeyFor(hit[1], hit[2]);
    if (!key) {
      hit = /role (\w+)/.exec(m);
      if (hit && payload.role_order.includes(hit[1])) key = errKeyFor(hit[1], "include");
    }
    if (!key) {
      if (/experience_min|experience_max/.test(m)) key = "exp";
      else if (/experience_mode/.test(m)) key = "mode";
      else if (/job_types_shown/.test(m)) key = "types";
      else if (/hide_no_sponsorship|show_us_person_only/.test(m)) key = "vis";
    }
    if (!key || !slots.has(key)) return false;
    setError(key, m, true);
    return true;
  }

  function focusFirstInvalid() {
    const first = document.querySelector("#settings-root [aria-invalid=\"true\"]");
    if (first) first.focus();
  }

  function savedMessage(applied) {
    if (!applied) return "Saved.";
    let text = "Saved. " + plural(applied.rechecked || 0, "job") + " re-checked, " + fmtNumber(applied.changed || 0) + " changed.";
    const queued = applied.refetch_queued || 0;
    if (queued > 0) {
      text += " " + plural(queued, "older title") + " will be re-screened " +
        (applied.run_requested ? "in the check that just started." : "in the next check.");
    } else if (applied.run_requested) {
      text += " A check was started.";
    }
    return text;
  }

  async function doSave() {
    for (const role of payload.role_order) for (const kind of KINDS) commitInput(role, kind);
    for (const [key, e] of Array.from(errors)) if (e.server) errors.delete(key);
    validateRange();
    paintErrors();
    if (errors.size) {
      focusFirstInvalid();
      throw new Error("Some fields need fixing. They are outlined in red.");
    }
    const sent = JSON.stringify(draft);
    const body = collect();
    let res;
    try {
      res = await J.api("/api/settings", { method: "PUT", body });
    } catch (e) {
      if (e && e.status === 422 && applyServerError(e.message)) focusFirstInvalid();
      throw e;
    }
    if (!res) throw new Error("The app sent no answer.");
    payload = res;
    saved = normalize(res);
    if (JSON.stringify(draft) === sent) draft = clone(saved);   // nothing was edited while saving
    errors.clear();
    paintAll();
    Promise.resolve(J.refreshStatus()).catch(() => {});          // the header pill and new count may have changed
    const message = savedMessage(res.applied);
    announce(message);
    return message;
  }

  function discard() {
    draft = clone(saved);
    errors.clear();
    for (const role of payload.role_order) for (const kind of KINDS) ui.roles[role][kind].input.value = "";
    paintAll();
    J.toast("Changes discarded.");
  }

  // ------------------------------------------------------------------------------------------------ loading

  function showSkeleton() {
    const root = document.getElementById("settings-root");
    root.setAttribute("aria-busy", "true");
    const lines = el("div", { class: "settings-index settings-index--skeleton", "aria-hidden": "true" });
    for (let i = 0; i < 5; i += 1) {
      const l = el("span", { class: "skeleton skeleton--line" });
      l.style.width = (50 + (i % 3) * 15) + "%";
      lines.append(l);
    }
    clear(root).append(
      el("p", { class: "sr-only", text: "Loading settings" }),
      el("div", { class: "settings-layout" }, lines,
        el("div", { class: "settings-main" }, J.skeletonBlock(340), J.skeletonBlock(220), J.skeletonBlock(120), J.skeletonBlock(160))));
  }

  function showLoadError(e) {
    const root = document.getElementById("settings-root");
    root.removeAttribute("aria-busy");
    clear(root).append(el("div", { class: "banner banner--problem", role: "alert" }, icon("alert"),
      el("div", { class: "stack stack--tight" },
        el("strong", { text: "Could not load settings." }),
        el("span", { text: J.errorText(e) }),
        el("div", {}, el("button", { type: "button", class: "btn btn--sm", text: "Try again", onclick: load })))));
  }

  async function load() {
    showSkeleton();
    let p;
    try {
      p = await J.api("/api/settings");
      if (!p || !p.settings) throw new Error("The app sent no settings.");
    } catch (e) {
      showLoadError(e);
      return;
    }
    payload = p;
    saved = normalize(p);
    draft = clone(saved);
    lastGoodRange = { lo: draft.experience_min, hi: draft.experience_max };
    errors.clear();
    build();
    paintAll();
    if (!bar) {
      bar = J.saveBar({ onSave: doSave, onDiscard: discard });
      document.body.append(bar.el);
    }
    if (!removeLeaveGuard) removeLeaveGuard = J.warnOnLeave(() => countChanges() > 0 || pendingText());
    bar.setDirty(0);
  }

  J.ready(load);
})();
