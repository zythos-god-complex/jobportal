"use strict";
// Automatic sending: a saved filter per person. New jobs that match it go to that person's Zytheq inbox without a click.
// Feed page only; loaded after zytheq.js.
//
// The feed hands over the filters it has on (openAuto in feed.js). This window saves them for a person and shows the
// saved ones. The matching and the sending happen in the app (pipeline/autosend.py), also with no page open:
//   GET    /api/zytheq/presets        the saved filters, with how many jobs each sent today and in all
//   POST   /api/zytheq/presets        save the filter for a person and turn it on
//   PUT    /api/zytheq/presets/<id>   on or off, jobs a day, another filter
//   DELETE /api/zytheq/presets/<id>   remove it (what it sent stays sent)
// Names and filter texts only ever go in through textContent / el().
(function () {
  const J = JobsApp;
  const Z = window.JobsZytheq;
  if (!Z) return;
  const ARM_MS = 5000;                 // the second press of "Remove" must come this soon

  const auto = {
    dlg: null, ui: {}, presets: [], perDay: 25, perDayMax: 200, loaded: false, busy: false, error: "", people: [], peopleError: "",
    now: { filter: {}, words: [], week: 0, show: null }, chosen: "", armed: 0, armTimer: 0,
  };
  const subs = new Set();

  function onChange(cb) { subs.add(cb); return () => subs.delete(cb); }
  function notify() { for (const cb of Array.from(subs)) { try { cb(); } catch (e) { console.error(e); } } }

  const active = () => auto.presets.filter((p) => p.enabled).length;

  function take(data) {
    if (!data) return;
    auto.presets = Array.isArray(data.presets) ? data.presets : [];
    const l = data.limits || {};
    if (Number(l.per_day) > 0) auto.perDay = Number(l.per_day);
    if (Number(l.per_day_max) > 0) auto.perDayMax = Number(l.per_day_max);
    auto.loaded = true;
    notify();
  }

  /** Reads the saved filters. Never rejects. */
  async function load() {
    try {
      take(await J.api("/api/zytheq/presets"));
      auto.error = "";
    } catch (e) {
      auto.error = "Could not read the saved filters: " + J.errorText(e);
    }
    paint();
  }

  async function loadPeople() {
    try {
      const data = await J.api("/api/zytheq/candidates");
      auto.people = (Array.isArray(data && data.candidates) ? data.candidates : []).filter((p) => p && typeof p.id === "string" && p.id);
      auto.peopleError = "";
    } catch (e) {
      auto.people = Z.people();        // whoever is known from before
      auto.peopleError = J.errorText(e);
    }
    paintPeople();
    paint();
  }

  /** Said in the window's foot: a toast would stand behind the open window. */
  function say(text) {
    if (auto.ui.status) auto.ui.status.textContent = text || "";
  }

  /** One change: runs it, takes over the answer, says what went wrong. Resolves true when it worked. */
  async function change(path, opts, done) {
    if (auto.busy) return false;
    auto.busy = true;
    paint();
    try {
      take(await J.api("/api/zytheq/presets" + path, opts));
      auto.error = "";
      say(done);
      return true;
    } catch (e) {
      auto.error = J.errorText(e);
      say("");
      return false;
    } finally {
      auto.busy = false;
      paint();
    }
  }

  // ---------------------------------------------------------------------------------------- the window

  function perDayValue(input, fallback) {
    const n = Math.floor(Number(input.value));
    return Number.isFinite(n) && n >= 1 ? Math.min(n, auto.perDayMax) : fallback;
  }

  function words(list) {
    return el("div", { class: "cluster cluster--tight" }, ...list.map((w) => J.chip("quiet", w)));
  }

  function paintPeople() {
    const u = auto.ui;
    if (!auto.dlg) return;
    const list = auto.people.slice().sort((a, b) => String(a.name).localeCompare(String(b.name)));
    if (!list.some((p) => p.id === auto.chosen)) auto.chosen = list.length === 1 ? list[0].id : "";
    clear(u.person).append(el("option", { value: "", text: list.length ? "Choose a person" : "No people yet" }),
      ...list.map((p) => el("option", { value: p.id, text: p.name || p.id })));
    u.person.value = auto.chosen;
  }

  function weekText(n) {
    if (!n) return "No job of the last 7 days matches. New ones that do will be sent.";
    const day = Math.max(1, Math.round(n / 7));
    return J.plural(n, "job") + " of the last 7 days " + (n === 1 ? "matches" : "match") + ", about " + J.fmtNumber(day) + " a day.";
  }

  function presetNode(p) {
    const input = el("input", { class: "switch__input", type: "checkbox", role: "switch" });
    input.checked = !!p.enabled;
    input.disabled = auto.busy;
    input.addEventListener("change", () => change("/" + p.id, { method: "PUT", body: { enabled: input.checked } }));
    const limit = el("input", { type: "number", min: "1", max: String(auto.perDayMax), value: String(p.per_day), "aria-label": "Jobs a day for " + p.candidate_name });
    limit.disabled = auto.busy;
    limit.addEventListener("change", () => {
      const n = perDayValue(limit, p.per_day);
      limit.value = String(n);
      if (n !== p.per_day) change("/" + p.id, { method: "PUT", body: { per_day: n } });
    });
    const act = (label, onclick, cls) => el("button", { type: "button", class: ["link-btn", cls], disabled: auto.busy, onclick }, label);
    const armed = auto.armed === p.id;
    return el("div", { class: "auto-item", dataset: { on: p.enabled ? "1" : "0" } },
      el("div", { class: "auto-item__head" },
        el("span", { class: "auto-item__name truncate", text: p.candidate_name }),
        el("label", { class: "switch" }, el("span", { class: "auto-item__count", text: p.enabled ? "On" : "Off" }), input,
          el("span", { class: "switch__track" }), el("span", { class: "sr-only", text: "Send new jobs to " + p.candidate_name }))),
      words(p.summary && p.summary.length ? p.summary : ["Saved filter"]),
      p.note ? el("p", { class: "auto-item__note", text: p.note }) : null,
      el("div", { class: "auto-item__foot" },
        el("span", { class: "auto-item__count" }, J.fmtNumber(p.today) + " of", limit, "sent today · " + J.fmtNumber(p.total) + " in all"),
        el("div", { class: "auto-item__acts" },
          act("Show in the feed", () => { const show = auto.now.show; close(); if (show) show(p.filter); }),
          act("Use the filters on now", () => change("/" + p.id, { method: "PUT", body: { filter: auto.now.filter, summary: auto.now.words } },
            "Saved. New jobs for " + p.candidate_name + " follow the filters you have on now.")),
          act(armed ? "Press again to remove" : "Remove", () => removePreset(p)))));
  }

  function removePreset(p) {
    clearTimeout(auto.armTimer);
    if (auto.armed !== p.id) {
      auto.armed = p.id;
      auto.armTimer = setTimeout(() => { auto.armed = 0; paint(); }, ARM_MS);
      paint();
      return;
    }
    auto.armed = 0;
    change("/" + p.id, { method: "DELETE" }, "Removed. What was sent stays in Zytheq.");
  }

  function paint() {
    const u = auto.ui;
    if (!auto.dlg) return;
    const now = auto.now;
    clear(u.words).append(now.words.length ? words(now.words)
      : el("p", { class: "zy-note", text: "No filters are on. Close this window, set the filters for this person in the feed, then come back." }));
    u.week.hidden = !now.words.length;
    u.week.textContent = weekText(now.week);
    u.form.hidden = !now.words.length;
    u.save.disabled = auto.busy || !auto.chosen;
    const who = auto.people.find((p) => p.id === auto.chosen);
    u.saveLabel.textContent = who ? "Turn on for " + who.name : "Turn on";
    const problem = auto.error || (Z.state.problem ? Z.state.problem : (auto.peopleError ? "The list of people could not be read: " + auto.peopleError : ""));
    u.problem.hidden = !problem;
    u.problemText.textContent = problem;
    u.saved.hidden = !auto.presets.length;
    const focused = document.activeElement && u.list.contains(document.activeElement) ? [...u.list.querySelectorAll("input, button")].indexOf(document.activeElement) : -1;
    clear(u.list).append(...auto.presets.map(presetNode));
    if (focused >= 0) {                // a repaint must not lose the place of someone using the keyboard
      const again = u.list.querySelectorAll("input, button")[focused];
      if (again) again.focus({ preventScroll: true });
    }
  }

  async function saveNew() {
    const p = auto.people.find((x) => x.id === auto.chosen);
    if (!p || !auto.now.words.length) return;
    const body = { candidate: { id: p.id, name: p.name || p.id }, filter: auto.now.filter, summary: auto.now.words, per_day: perDayValue(auto.ui.perDay, auto.perDay) };
    await change("", { method: "POST", body }, "On. New jobs that match go to " + (p.name || p.id) + ".");
  }

  function close() {
    if (auto.dlg && auto.dlg.open) auto.dlg.close();
  }

  function build() {
    if (auto.dlg) return;
    const u = auto.ui;
    u.problemText = el("span", {});
    u.problem = el("div", { class: "banner banner--problem", role: "status", hidden: true }, J.icon("alert"), u.problemText);
    u.words = el("div", {});
    u.week = el("p", { class: "zy-note" });
    u.person = el("select", { class: "select", id: "auto-person" });
    u.person.addEventListener("change", () => { auto.chosen = u.person.value; paint(); });
    u.perDay = el("input", { type: "number", id: "auto-perday", min: "1", max: "200", value: "25" });
    u.saveLabel = el("span", { text: "Turn on" });
    u.save = el("button", { type: "button", class: "btn btn--primary", onclick: saveNew }, u.saveLabel);
    u.form = el("div", { class: "auto-form" },
      el("div", { class: "field" }, el("label", { class: "field__label", for: "auto-person", text: "Send to" }), u.person),
      el("div", { class: "field" }, el("label", { class: "field__label", for: "auto-perday", text: "Most a day" }), u.perDay),
      u.save);
    u.list = el("div", { class: "auto-list" });
    u.status = el("span", { class: "dlg__status", role: "status", "aria-live": "polite" });
    u.saved = el("div", { hidden: true }, el("p", { class: "dlg__label", text: "Saved filters" }), u.list);
    auto.dlg = el("dialog", { class: "dlg dlg--zy", "aria-labelledby": "auto-title" },
      el("div", { class: "dlg__head" }, el("h2", { class: "dlg__title", id: "auto-title", text: "Auto-send" }),
        el("button", { type: "button", class: "btn btn--sm btn--quiet dlg__close", "aria-label": "Close", onclick: close }, J.icon("close"))),
      el("div", { class: "dlg__body" },
        el("p", { class: "dlg__lead", text: "Save a filter for a person. Every new job that matches goes to their Zytheq inbox by itself, also when this page is closed." }),
        u.problem,
        el("div", { class: "auto-new" }, el("p", { class: "dlg__label", text: "The filters you have on now" }), u.words, u.week, u.form),
        u.saved,
        el("p", { class: "zy-note", text: "Only jobs found after you turn it on are sent. For jobs already in the feed, tick them and press Send. A job that matches two people goes to both. Over the daily number, the rest goes the next day, newest first." })),
      el("div", { class: "dlg__foot" }, u.status, el("button", { type: "button", class: "btn", onclick: close }, "Close")));
    auto.dlg.addEventListener("click", (ev) => { if (ev.target === auto.dlg) close(); });
    document.body.append(auto.dlg);
  }

  /** open({filter, words, week, show}): the feed's filters as stored, the same in words, how many jobs of the last 7 days
   *  match, and show(filter) to put a saved filter back into the feed. */
  function open(now) {
    build();
    auto.now = now;
    auto.armed = 0;
    if (!auto.people.length) auto.people = Z.people();
    auto.error = "";
    say("");
    auto.ui.perDay.value = String(auto.perDay);
    paintPeople();
    paint();
    if (typeof auto.dlg.showModal === "function") { if (!auto.dlg.open) auto.dlg.showModal(); } else auto.dlg.setAttribute("open", "");
    load();
    loadPeople();
  }

  window.JobsAutoSend = { open, load, onChange, active };
})();
