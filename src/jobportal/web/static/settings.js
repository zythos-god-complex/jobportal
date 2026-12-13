"use strict";
// Settings page (UI/UX plan, Part 10).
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

  /** Which parts differ from what the server has: {roles: Set of role keys, experience, types, visibility}. */
  function dirtyParts() {
    const out = { roles: new Set(), experience: false, types: false, visibility: false };
    if (!saved || !draft) return out;
    for (const role of payload.role_order) {
      for (const kind of KINDS) if (listDiff(saved.roles[role][kind], draft.roles[role][kind]) > 0) out.roles.add(role);
    }
    out.experience = draft.experience_min !== saved.experience_min || draft.experience_max !== saved.experience_max ||
      draft.experience_mode !== saved.experience_mode;
    out.types = listDiff(saved.job_types_shown, draft.job_types_shown) > 0;
    out.visibility = draft.hide_no_sponsorship !== saved.hide_no_sponsorship || draft.show_us_person_only !== saved.show_us_person_only;
    return out;
  }

  /** The small dots: next to a section name in the index, and on a role tab, where something is not saved yet. */
  function paintDirty() {
    if (!ui || !ui.navDots) return;
    const d = dirtyParts();
    const set = (node, on) => {
      if (!node) return;
      if (node.hidden === !on) return;
      node.hidden = !on;
      if (on && !J.reducedMotion() && node.animate) node.animate([{ transform: "scale(0)" }, { transform: "scale(1)" }], { duration: 150, easing: "cubic-bezier(0.34, 1.4, 0.64, 1)" });
    };
    set(ui.navDots["sec-roles"], d.roles.size > 0);
    set(ui.navDots["sec-experience"], d.experience);
    set(ui.navDots["sec-types"], d.types);
    set(ui.navDots["sec-visibility"], d.visibility);
    for (const role of payload.role_order) set(ui.roles[role].tab && ui.roles[role].tab.dirty, d.roles.has(role));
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
    paintDirty();
  }

  function register(key, err, marks, boxes) {
    slots.set(key, { err, marks: marks || [], boxes: boxes || [] });
  }

  function setError(key, msg, server) {
    const fresh = !errors.has(key);
    errors.set(key, { msg, server: !!server });
    paintErrors();
    const slot = slots.get(key);
    const target = slot && slot.marks[0];
    if (fresh && target && target.animate && !J.reducedMotion()) {
      target.animate([{ transform: "translateX(0)" }, { transform: "translateX(-4px)" }, { transform: "translateX(4px)" },
        { transform: "translateX(-2px)" }, { transform: "translateX(0)" }], { duration: 240, easing: "linear" });
    }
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
    const savedList = saved.roles[role][kind];
    const left = new Map();
    for (const x of savedList) left.set(x, (left.get(x) || 0) + 1);
    for (const phrase of draft.roles[role][kind]) {
      const c = removableChip(phrase, () => removePhrase(role, kind, phrase));
      const cond = conditionFor(role, kind, phrase);
      if (cond) c.title = "“" + phrase + "”: " + cond;
      const n = left.get(phrase) || 0;
      if (n > 0) left.set(phrase, n - 1); else c.classList.add("is-unsaved");
      g.ul.insertBefore(el("li", { class: "phrase-chip" }, c), g.addLi);
    }
    g.count.textContent = String(draft.roles[role][kind].length);
    // phrases taken out but not saved yet stay listed under the box, with an Undo
    const have = new Map();
    for (const x of draft.roles[role][kind]) have.set(x, (have.get(x) || 0) + 1);
    const removed = [];
    for (const x of savedList) {
      const n = have.get(x) || 0;
      if (n > 0) have.set(x, n - 1); else removed.push(x);
    }
    clear(g.removed);
    g.removed.hidden = removed.length === 0;
    if (removed.length) {
      g.removed.append(el("span", { text: "Removed: " + removed.join(", ") + " · " }),
        el("button", { type: "button", class: "link-btn", text: "Undo", onclick: () => {
          for (const x of removed) if (!draft.roles[role][kind].includes(x)) draft.roles[role][kind].push(x);
          clearError(errKeyFor(role, kind));
          paintChips(role, kind);
          paintConditions(role);
          afterChange();
        } }));
    }
    if (kind === "include") {
      const none = draft.roles[role].include.length === 0;
      ui.roles[role].emptyBanner.hidden = !none;
      if (ui.roles[role].tab) ui.roles[role].tab.warn.hidden = !none;
    }
  }

  function paintConditions(role) {
    const host = clear(ui.roles[role].conds);
    const base = (payload.settings.roles && payload.settings.roles[role]) || {};
    const lines = [];
    host.append(icon("info"));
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
    host.append(el("div", {}, ...lines.map((line) => el("p", { text: line }))));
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
    const tab = ui.roles[role].tab;
    if (tab) { tab.count.hidden = false; tab.count.textContent = fmtNumber(counts[role]); }
  }

  function paintRole(role) {
    for (const kind of KINDS) paintChips(role, kind);
    paintConditions(role);
    paintRoleCount(role);
  }

  /** A phrase that is already in the list is not added twice: its chip flashes once instead. */
  function flashDuplicates(role, kind, dups) {
    const want = new Set(dups.map((d) => d.toLowerCase()));
    for (const li of ui.roles[role][kind].ul.querySelectorAll("li.phrase-chip")) {
      const t = li.querySelector(".chip__text");
      if (t && want.has(t.textContent.toLowerCase())) {
        li.classList.add("is-dup");
        setTimeout(() => li.classList.remove("is-dup"), 600);
      }
    }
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
    if (dups.length) flashDuplicates(role, kind, dups);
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
      type: "text", class: "phrase-input", autocomplete: "off", spellcheck: "false", placeholder: "Add a phrase…",
      "aria-label": "Add " + kind + " phrase for " + name, "aria-describedby": "err-" + role + "-" + kind,
    });
    const addLi = el("li", { class: "phrase-add" }, input);
    const ul = el("ul", { class: "phrase-list", "aria-label": label + " phrases for " + name }, addLi);
    const err = el("p", { class: "field__error", id: "err-" + role + "-" + kind, hidden: true });
    const removed = el("p", { class: "field__hint phrase-removed", hidden: true });
    const count = el("span", { class: "phrase-group__n", text: "0" });
    let armed = false;      // Backspace in an empty box marks the last chip; a second Backspace removes it
    const disarm = () => { armed = false; for (const li of ul.querySelectorAll(".is-armed")) li.classList.remove("is-armed"); };
    input.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === ",") { ev.preventDefault(); commitInput(role, kind); disarm(); return; }
      if (ev.key === "Backspace" && input.value === "" && draft.roles[role][kind].length) {
        const list = draft.roles[role][kind];
        if (armed) { const last = list[list.length - 1]; disarm(); removePhrase(role, kind, last); return; }
        const items = ul.querySelectorAll("li.phrase-chip");
        if (items.length) { items[items.length - 1].classList.add("is-armed"); armed = true; }
        return;
      }
      if (ev.key !== "Backspace") disarm();
    });
    input.addEventListener("blur", () => { disarm(); commitInput(role, kind); });
    input.addEventListener("input", () => {
      disarm();
      const e = errors.get(key);
      if (e && !e.server) clearError(key);
    });
    input.addEventListener("paste", (ev) => {
      const text = ev.clipboardData ? ev.clipboardData.getData("text") : "";
      if (!text || !/[\r\n]/.test(text)) return;   // a single line pastes normally; Enter adds it
      ev.preventDefault();
      addPhrases(role, kind, text.split(/\r?\n/));
    });
    ul.addEventListener("click", (ev) => { if (ev.target === ul || ev.target === addLi) input.focus(); });   // the whole box is the field
    register(key, err, [input], [ul]);
    const node = el("div", { class: "phrase-group" },
      el("div", { class: "phrase-group__head" },
        el("span", { class: "phrase-group__name" }, label, " · ", count),
        el("span", { class: "phrase-group__hint", text: hint })),
      ul, removed, err);
    return { node, ul, addLi, input, count, removed };
  }

  function buildRole(role) {
    const count = el("span", { class: "role-block__count" });
    const head = el("div", { class: "role-block__head" },
      el("span", { class: "role-dot", "data-role": role }),
      el("h3", { class: "role-block__name", text: roleName(role) }),
      count);
    const inc = buildGroup(role, "include");
    const exc = buildGroup(role, "exclude");
    const conds = el("div", { class: "role-block__conds banner banner--info", hidden: true });
    const emptyBanner = el("div", { class: "banner banner--caution", hidden: true }, icon("alert"),
      el("span", { text: "No include phrases, so this role matches nothing." }));
    const node = el("div", { class: "role-block", role: "tabpanel", id: "panel-" + role, "aria-labelledby": "tab-" + role, hidden: true },
      head, emptyBanner, el("div", { class: "phrase-cols" }, inc.node, exc.node), conds);
    ui.roles[role] = { count, conds, include: inc, exclude: exc, emptyBanner, node, tab: null };
    return node;
  }

  const ROLE_TAB_KEY = "jobs.settings.role";

  /** One tab per role (name, feed count, a dot when something is not saved); one role's editor shows at a time. */
  function buildRoleTabs(panels) {
    let current = null;
    try { current = window.sessionStorage.getItem(ROLE_TAB_KEY); } catch (e) { current = null; }
    if (!payload.role_order.includes(current)) current = payload.role_order[0];
    const tabs = el("div", { class: "tabs role-tabs", role: "tablist", "aria-label": "Roles" });
    const parts = new Map();
    for (const role of payload.role_order) {
      const count = el("span", { class: "badge", hidden: true });
      const dirty = el("span", { class: "tab__dirty", hidden: true, "aria-hidden": "true" });
      const warn = el("span", { class: "tab__warn", hidden: true, title: "No include phrases" }, icon("alert", { size: 12 }));
      const b = el("button", { type: "button", class: "tab", role: "tab", id: "tab-" + role, "aria-controls": "panel-" + role },
        el("span", { class: "role-dot", "data-role": role, "aria-hidden": "true" }), el("span", { text: roleName(role) }), count, dirty, warn);
      b.addEventListener("click", () => select(role, true));
      parts.set(role, b);
      ui.roles[role].tab = { count, dirty, warn };
      tabs.append(b);
    }
    function select(role, fromUser) {
      const old = current;
      current = role;
      for (const [r, b] of parts) {
        b.setAttribute("aria-selected", r === role ? "true" : "false");
        b.tabIndex = r === role ? 0 : -1;
        const panel = ui.roles[r].node;
        const show = r === role;
        if (panel.hidden === !show) continue;
        panel.hidden = !show;
        if (show && fromUser && !J.reducedMotion() && panel.animate) panel.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 150, easing: "linear" });
      }
      if (fromUser) { try { window.sessionStorage.setItem(ROLE_TAB_KEY, role); } catch (e) { /* storage blocked */ } }
      return old;
    }
    tabs.addEventListener("keydown", (ev) => {
      const ids = payload.role_order;
      const i = ids.indexOf(current);
      let next = null;
      if (ev.key === "ArrowRight") next = ids[(i + 1) % ids.length];
      else if (ev.key === "ArrowLeft") next = ids[(i - 1 + ids.length) % ids.length];
      else if (ev.key === "Home") next = ids[0];
      else if (ev.key === "End") next = ids[ids.length - 1];
      if (!next) return;
      ev.preventDefault();
      parts.get(next).focus();
      select(next, true);
    });
    J.slide(tabs);
    select(current, false);
    return el("div", { class: "role-list" }, tabs, ...panels);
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

  /** An example posting: a tick when it would be shown, a strike when it would be hidden. */
  function exampleChip(text, shown) {
    return el("span", { class: ["chip", "ex-chip", shown ? "is-shown" : "is-hidden"], title: shown ? "Shown" : "Hidden" },
      icon(shown ? "check" : "close", { size: 12 }), el("span", { class: "chip__text", text }),
      el("span", { class: "sr-only", text: shown ? " (shown)" : " (hidden)" }));
  }
  const plusYears = (n) => n + "+ " + (n === 1 ? "yr" : "yrs");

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
    }
    const prev = ui.preview;
    const before = new Map(Array.from(prev.querySelectorAll(".ex-chip")).map((n) => [n.dataset.k, n.classList.contains("is-shown")]));
    clear(prev);
    minima.forEach((n, i) => {
      const shown = minimumShown(draft.experience_mode, lo, hi, n);
      const c = exampleChip(plusYears(n), shown);
      c.dataset.k = String(n);
      if (before.has(String(n)) && before.get(String(n)) !== shown && !J.reducedMotion() && c.animate) {
        c.animate([{ opacity: 0.3 }, { opacity: 1 }], { duration: 150, delay: i * 30, easing: "linear", fill: "backwards" });
      }
      prev.append(c);
    });
    const insideHigh = Math.min(hi, lo + 2);
    const inside = experienceText(lo, insideHigh, true);
    const outside = experienceText(hi + 2, hi + 4, true);
    const always = clear(ui.always);
    always.append(
      el("span", { class: "exp-always__label", text: "Always, whichever you pick:" }),
      exampleChip(inside, rangeShown(lo, hi, lo, insideHigh)),
      exampleChip(outside, rangeShown(lo, hi, hi + 2, hi + 4)),
      exampleChip("No years stated", true));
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
      const label = el("label", { class: "mode" }, input, el("span", { class: "mode__body" }, title, desc));
      input.addEventListener("change", () => {
        if (!input.checked) return;
        draft.experience_mode = mode;
        clearError("mode");
        paintExperience();
        afterChange();
      });
      ui.modes[mode] = { input, title, desc, label };
      modeBox.append(label);
    }
    const radios = Object.values(ui.modes).map((m) => m.input);
    register("mode", modeErr, radios, [modeBox]);
    ui.always = el("div", { class: "exp-always" });
    ui.preview = el("div", { class: "exp-preview__chips" });
    ui.examplesHost = el("div", { class: "exp-examples" },
      el("fieldset", { class: "mode-fieldset" },
        el("legend", { class: "mode-fieldset__legend", text: "When a posting gives only a minimum, like “5+ years”:" }),
        modeBox, modeErr),
      el("div", { class: "exp-preview" }, el("span", { class: "exp-preview__label", text: "With this choice" }), ui.preview),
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
    for (const [t, input] of Object.entries(ui.typeBtns)) {
      const on = draft.job_types_shown.includes(t);
      input.checked = on;
      input.closest(".type-tile").classList.toggle("is-on", on);
    }
    ui.typesHint.hidden = draft.job_types_shown.length > 0;
  }

  function buildTypes() {
    ui.typeBtns = {};
    const row = el("div", { class: "type-tiles", role: "group", "aria-label": "Job types shown" });
    for (const t of payload.employment_types) {
      const input = el("input", { type: "checkbox", value: t });
      input.addEventListener("change", () => {
        const i = draft.job_types_shown.indexOf(t);
        if (input.checked && i < 0) draft.job_types_shown.push(t);
        else if (!input.checked && i >= 0) draft.job_types_shown.splice(i, 1);
        clearError("types");
        paintTypes();
        afterChange();
      });
      ui.typeBtns[t] = input;
      row.append(el("label", { class: "type-tile" }, input, el("span", { text: employmentName(t) })));
    }
    const err = el("p", { class: "field__error", id: "err-types", hidden: true });
    register("types", err, Object.values(ui.typeBtns), [row]);
    ui.typesHint = el("div", { class: "banner banner--caution", hidden: true }, icon("alert"),
      el("span", { text: "No type is selected, so only jobs that state no type will show." }));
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
      el("div", { class: "vis-row__text" },
        el("label", { class: "vis-row__title", for: id, text: label }),
        el("p", { class: "vis-row__desc", id: id + "-desc", text: desc })),
      el("label", { class: "switch" }, input, el("span", { class: "switch__track" }), el("span", { class: "sr-only", text: label })));
  }

  function buildVisibility() {
    ui.switches = {};
    const err = el("p", { class: "field__error", id: "err-vis", hidden: true });
    const box = el("div", { class: "vis-list" },
      buildSwitch("hide_no_sponsorship", "Hide jobs that say they will not sponsor visas",
        "Jobs that say nothing about visas stay visible, and so do jobs that offer sponsorship."),
      buildSwitch("show_us_person_only", "Show jobs flagged “US persons only”",
        "Off: these are hidden from the feed. On: they appear, marked with a flag."),
      err);
    register("vis", err, Object.values(ui.switches), []);
    const locked = el("div", { class: "banner banner--info" },
      icon("lock"),
      el("p", {},
        el("strong", { text: "Always hidden, and not switchable: " }),
        "security clearance required; US citizens only; postings dated before the app’s first look at that company."));
    return el("div", { class: "stack" }, box, locked);
  }

  // ------------------------------------------------------------------------------------------------ files

  /** A long path with the middle cut out; the whole path stays in the tooltip and is what Copy takes. */
  function midEllipsis(text, max) {
    const t = String(text || "");
    if (t.length <= max) return t;
    const keep = max - 1;
    const head = Math.ceil(keep / 2);
    return t.slice(0, head) + "…" + t.slice(t.length - (keep - head));
  }

  function fileRow(label, path, extra) {
    const ico = el("span", { class: "copy-ico" }, icon("copy"));
    const copy = el("button", { type: "button", class: "btn btn--icon btn--sm", "aria-label": "Copy path of " + label.toLowerCase(),
      "data-tip": "Copy path", "data-tip-pos": "left" }, ico);
    copy.addEventListener("click", async () => {
      const ok = await J.copyText(path, { silent: true });
      if (!ok) { J.toast("Could not copy.", { kind: "problem" }); return; }
      ico.replaceChildren(icon("check"));
      setTimeout(() => ico.replaceChildren(icon("copy")), 1200);
    });
    return el("div", { class: "file-row" },
      el("div", { class: "file-row__label", text: label }),
      el("div", { class: "file-row__main" },
        el("code", { class: "file-row__path mono", title: path, text: midEllipsis(path, 64) }),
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
      parts.push(el("span", { class: "status status--caution", text: n === 1 ? "1 row had a problem" : fmtNumber(n) + " rows had problems" }));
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
  const titles = { q: "", role: "", rows: [], total: 0, waiting: 0, enabled: false, busy: false, timer: 0, page: 0 };

  function buildTitles() {
    const search = el("input", { type: "search", autocomplete: "off", placeholder: "Find a title", "aria-label": "Find a title" });
    search.addEventListener("input", () => {
      titles.q = search.value;
      clearTimeout(titles.timer);
      titles.timer = setTimeout(() => loadTitles(0), 250);
    });
    const filter = el("select", { "aria-label": "Show" },
      el("option", { value: "", text: "All" }),
      ...payload.role_order.map((r) => el("option", { value: r, text: roleName(r) })),
      el("option", { value: "none", text: "No role" }));
    filter.addEventListener("change", () => { titles.role = filter.value; loadTitles(0); });
    ui.titleMeta = el("p", { class: "title-meta", role: "status", "aria-live": "polite" });
    ui.titleOff = el("div", { class: "banner banner--info", hidden: true }, icon("info"),
      el("span", { text: "AI title sorting is off (no key), so only your phrases and the answers below are used." }));
    ui.titleBody = el("tbody");
    ui.titleEmpty = el("p", { class: "title-empty", hidden: true });
    ui.titlePos = el("span", { class: "title-pos num" });
    ui.titlePrev = el("button", { type: "button", class: "btn btn--icon btn--sm", "aria-label": "Previous page", onclick: () => loadTitles(titles.page - 1) }, icon("chevron-left"));
    ui.titleNext = el("button", { type: "button", class: "btn btn--icon btn--sm", "aria-label": "Next page", onclick: () => loadTitles(titles.page + 1) }, icon("chevron-right"));
    ui.titlePager = el("div", { class: "title-pager", hidden: true }, ui.titlePos, ui.titlePrev, ui.titleNext);
    loadTitles(0);
    return el("div", { class: "stack" },
      ui.titleOff,
      el("div", { class: "title-tools" }, el("label", { class: "search" }, icon("search"), search), filter, ui.titleMeta),
      el("div", { class: "table-wrap", hidden: false },
        el("table", { class: "table table--dense title-table" },
          el("thead", {}, el("tr", {},
            el("th", { text: "Title core" }), el("th", { text: "Role" }), el("th", { text: "Source" }), el("th", { text: "Sample title" }), el("th", { text: "Decided" }))),
          ui.titleBody)),
      ui.titleEmpty, ui.titlePager);
  }

  async function loadTitles(page) {
    if (titles.busy) return;
    titles.busy = true;
    try {
      const data = await J.api("/api/titles?limit=" + TITLES_PAGE + "&offset=" + (Math.max(page, 0) * TITLES_PAGE) +
        "&q=" + encodeURIComponent(titles.q) + "&role=" + encodeURIComponent(titles.role));
      titles.rows = data.rows || [];
      titles.page = Math.max(page, 0);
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
    ui.titleMeta.textContent = titles.waiting ? plural(titles.waiting, "title") + " waiting for the AI" : "";
    ui.titleOff.hidden = titles.enabled;
    clear(ui.titleBody);
    ui.titleEmpty.hidden = titles.rows.length > 0;
    ui.titleEmpty.textContent = titles.q || titles.role
      ? "No titles match."
      : "Nothing yet. The first answers appear a few minutes after a new job arrives whose title matches none of your phrases.";
    for (const row of titles.rows) ui.titleBody.append(titleRow(row));
    const from = titles.total ? titles.page * TITLES_PAGE + 1 : 0;
    const to = titles.page * TITLES_PAGE + titles.rows.length;
    ui.titlePager.hidden = titles.total <= TITLES_PAGE;
    ui.titlePos.textContent = fmtNumber(from) + "–" + fmtNumber(to) + " of " + fmtNumber(titles.total);
    ui.titlePrev.disabled = titles.page <= 0;
    ui.titleNext.disabled = to >= titles.total;
  }

  function titleRow(row) {
    const select = el("select", { class: "title-select", "aria-label": "Role for " + (row.sample || row.core) },
      el("option", { value: "", text: "No role" }),
      ...payload.role_order.map((r) => el("option", { value: r, text: roleName(r) })));
    select.value = row.role || "";
    const tags = el("span", { class: "title-row__tags" });
    const source = el("td", {});
    const paintTags = () => {
      clear(tags);
      if (row.unsure) tags.append(el("span", { class: "status status--caution", text: "Unsure" }));
      clear(source);
      if (row.source === "user") source.append(el("span", { class: "chip chip--quiet", text: "Yours" }));
      else source.append(el("span", { class: "status status--ai", text: row.model ? "AI · " + row.model : "AI" }));
    };
    paintTags();
    const node = el("tr", { class: ["title-row", row.role ? "is-role" : "is-none"], dataset: row.role ? { role: row.role } : {} },
      el("td", {}, el("span", { class: "title-row__core mono", title: row.core, text: row.core })),
      el("td", {}, el("span", { class: "title-row__rolecell" }, select, tags)),
      source,
      el("td", {}, el("span", { class: "title-row__title", title: row.sample || "", text: row.sample || "" })),
      el("td", {}, el("span", { class: "mono title-row__when", text: row.decided_at ? J.when(row.decided_at) : "" })));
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
        if (!J.reducedMotion() && node.animate) node.animate([{ backgroundColor: "var(--good-soft)" }, { backgroundColor: "transparent" }], { duration: 900, easing: "linear" });
        J.toast("Moved to " + (role ? roleName(role) : "no role") + "." + (out && out.changed ? " " + plural(out.changed, "job") + " changed." : "") +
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
      el("div", { class: "sec-head" }, el("h2", { class: "sec-head__title", id: id + "-h", text: title })),
      intro ? el("p", { class: "settings-section__intro", text: intro }) : null,
      body);
  }

  function setupScrollSpy(links, indicator, list) {
    let current = null;
    let queued = false;
    const place = () => {
      const a = links.find(([sid]) => sid === current);
      if (!a || !a[1].offsetHeight) return;
      indicator.style.height = a[1].offsetHeight + "px";
      indicator.style.transform = "translateY(" + a[1].offsetTop + "px)";
      indicator.classList.add("is-ready");
    };
    const set = (id) => {
      if (id === current) return;
      current = id;
      for (const [sid, a] of links) {
        if (sid === id) a.setAttribute("aria-current", "true");
        else a.removeAttribute("aria-current");
      }
      place();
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
    window.addEventListener("resize", () => { schedule(); place(); });
    for (const [sid, a] of links) a.addEventListener("click", () => set(sid));
    update();
  }

  function build() {
    ui = { roles: {}, navDots: {} };
    slots.clear();
    const links = [];
    const list = el("ul", { class: "settings-index__list" });
    const indicator = el("span", { class: "settings-index__ind", "aria-hidden": "true" });
    for (const s of SECTIONS) {
      const dot = el("span", { class: "nav-dirty", hidden: true, title: "Unsaved changes", "aria-hidden": "true" });
      ui.navDots[s.id] = dot;
      const a = el("a", { href: "#" + s.id }, el("span", { text: s.label }), dot);
      links.push([s.id, a]);
      list.append(el("li", {}, a));
    }
    list.append(indicator);
    const index = el("nav", { class: "settings-index", "aria-label": "Settings sections" }, list);

    const roleHost = buildRoleTabs(payload.role_order.map((role) => buildRole(role)));
    ui.files = el("div", { class: "file-list" });

    const main = el("div", { class: "settings-main" },
      section("sec-roles", "Roles",
        "A job matches a role when its title contains one of the include phrases as whole words and none of the exclude phrases. Type a phrase and press Enter, or paste several lines.",
        roleHost),
      section("sec-titles", "AI titles",
        "A new job whose title matches none of your phrases is sorted by the AI, once, and the answer is remembered. Change any answer here: your choice is final and applies straight away.",
        buildTitles()),
      section("sec-experience", "Experience", null, buildExperience()),
      section("sec-types", "Job types", "Only the selected types are shown.", buildTypes()),
      section("sec-visibility", "Visibility", null, buildVisibility()),
      section("sec-files", "Files", "Where the app reads its configuration. These files are edited outside this page.", ui.files));

    const root = document.getElementById("settings-root");
    clear(root).append(el("div", { class: "settings-layout" }, index, main));
    root.removeAttribute("aria-busy");
    setupScrollSpy(links, indicator, list);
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
        el("div", { class: "settings-main" }, J.skeletonBlock(300), J.skeletonBlock(200))));
  }

  function showLoadError(e) {
    const root = document.getElementById("settings-root");
    root.removeAttribute("aria-busy");
    clear(root).append(el("div", { class: "empty card", role: "alert" }, icon("alert", { size: 20 }),
      el("div", { class: "empty__title", text: "Could not load settings." }),
      el("p", { class: "empty__text", text: J.errorText(e) }),
      el("button", { type: "button", class: "btn", text: "Try again", onclick: load })));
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
