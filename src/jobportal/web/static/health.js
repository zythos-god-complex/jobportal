"use strict";
// TEMPORARY: the pre-redesign health page, moved here unchanged in behaviour from app.js. The health page agent
// replaces this whole file (and health.css). It builds the old tables itself because health.html only has <main id="page">.
(function () {
  const healthState = { problemsOnly: false };

  function buildPage(main) {
    main.classList.add("legacy");
    const headRow = (cols) => el("thead", {}, el("tr", {}, ...cols.map((t) => el("th", { text: t }))));
    main.append(
      el("h1", { text: "Health" }),
      el("p", { id: "legacy-status", role: "status", "aria-live": "polite" }),
      el("p", {}, el("button", { id: "b-run", type: "button", text: "Run a check now" }), " ", el("span", { id: "run-msg", role: "status" })),
      el("h2", { text: "Runs" }),
      el("table", { class: "kv", id: "h-runs" }, el("tbody")),
      el("h3", { text: "Cycles in the last day" }),
      el("table", { id: "h-cycles" },
        headRow(["Started", "Duration", "Requests", "Not modified", "Companies", "New jobs", "Matches", "Errors", "Notes"]), el("tbody")),
      el("h2", { text: "Coverage" }),
      el("table", { id: "h-status" }, headRow(["Status", "Companies", "Baselining"]), el("tbody")),
      el("h3", { text: "By ATS family" }),
      el("table", { id: "h-family" }, el("thead"), el("tbody")),
      el("h2", { text: "AI chain" }),
      el("p", { id: "h-queue" }),
      el("table", { id: "h-ai" },
        headRow(["Entry", "State", "Cool-down until", "Reason", "Calls today", "Tokens today", ""]), el("tbody")),
      el("h2", { text: "Companies" }),
      el("p", {}, el("label", {}, el("input", { id: "h-problems", type: "checkbox" }), " problems only"), " ", el("span", { id: "h-ccount" })),
      el("table", { id: "h-companies" },
        headRow(["Company", "Status", "Reason", "ATS", "Last success", "Open jobs", "Matches", "Failures"]), el("tbody")));
  }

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
    const s = document.getElementById("legacy-status");
    try {
      renderHealth(await api("/api/health" + (healthState.problemsOnly ? "?problems_only=true" : "")));
      s.textContent = "updated " + clock(new Date());
    } catch (e) {
      s.textContent = "could not load: " + e.message;
    }
  }

  async function initHealth() {
    buildPage(document.getElementById("page"));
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
        JobsApp.refreshStatus();
      }
      catch (e) { out.textContent = "Failed: " + e.message; }
      loadHealth();
    });
    await loadHealth();
    setInterval(loadHealth, 30000);
  }

  JobsApp.ready(initHealth);
})();
