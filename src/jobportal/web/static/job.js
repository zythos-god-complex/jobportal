"use strict";
// Job detail page (UI/UX plan, Part 9). Loaded after common.js. Plain ES2020, no build step.
//
// What it reads:   GET /api/job/<id>  (job_detail_json)   GET /api/settings (best effort: only used to word the
//                  "why you are seeing this" lines; the page works without it)
// What it keeps:   sessionStorage "jobs.feedOrder"  JSON array of representative job ids in the order the feed
//                  shows them (written by feed.js; see the contract below). Absent or unusable: no Previous/Next.
//                  sessionStorage "jobsBackToFeed"  "1" when this tab reached the page from the feed, so
//                  "Back to feed" can use history.back() (same filters, same scroll position).
// Rules kept:      every third-party string goes in through el()/textContent; links pass safeUrl (extLink does it);
//                  no inline styles (only element.style.width on skeleton lines, which the CSP allows).
//
// CONTRACT for the feed page (feed.js): after every render of the filtered, sorted list, write
//     sessionStorage.setItem("jobs.feedOrder", JSON.stringify(visibleRows.map((r) => r.id)));
// (r.id is the representative job id, the same id the "Details" link uses.) Wrap in try/catch.
(function () {
  const A = JobsApp;
  const { el, clear, icon, chip, chips, extLink, safeUrl, api, parseTime, when, fmtPosted, lagText, roleName,
    groupName, atsName, workplaceName, employmentName, locationStatusName, aiStateName, factValue, sponsorshipName,
    experienceText, dash, plural } = A;

  // zytheq.js: sending this job to the owner's Zytheq inbox. Without it the page has no such button.
  const Z = window.JobsZytheq || null;
  const ORDER_KEY = "jobs.feedOrder";     // the same key feed.js writes
  const BACK_KEY = "jobsBackToFeed";
  const FEED_PATHS = ["/", "/index.html"];

  const page = document.getElementById("page");
  let backTimer = null;
  let orderIds = [];
  let orderIdx = -1;
  let cameFromFeed = false;
  let postingHref = null;       // the safe posting address of the job on screen, or null
  let prevId = null;
  let nextId = null;
  let shownJob = null;          // the job on screen (for the Zytheq line, which changes after a send)
  let zyLine = null;

  // ------------------------------------------------------------------------------------------ navigation

  function readOrder() {
    try {
      const raw = window.sessionStorage.getItem(ORDER_KEY);
      if (!raw) return [];
      const v = JSON.parse(raw);
      return Array.isArray(v) ? v.map(Number).filter((n) => Number.isInteger(n) && n > 0) : [];
    } catch (e) {
      return [];
    }
  }

  /** True when this tab got here from the feed (directly, or via Previous/Next from a page that did). */
  function detectCameFromFeed() {
    let ref = null;
    try { ref = document.referrer ? new URL(document.referrer) : null; } catch (e) { ref = null; }
    let flag = false;
    if (ref && ref.origin === location.origin) {
      if (FEED_PATHS.includes(ref.pathname)) flag = true;
      else if (ref.pathname === "/job.html") {
        try { flag = window.sessionStorage.getItem(BACK_KEY) === "1"; } catch (e) { flag = false; }
      }
    }
    if (window.history.length <= 1) flag = false;       // opened in a fresh tab: there is nothing to go back to
    try { window.sessionStorage.setItem(BACK_KEY, flag ? "1" : "0"); } catch (e) { /* private mode */ }
    return flag;
  }

  function goBack() {
    if (!cameFromFeed) { location.assign("/"); return; }
    const here = location.href;
    window.history.back();
    clearTimeout(backTimer);
    // If history.back() had nowhere to go, fall back to the feed address.
    backTimer = setTimeout(() => {
      if (location.href === here && document.visibilityState === "visible") location.assign("/");
    }, 500);
  }
  window.addEventListener("pagehide", () => clearTimeout(backTimer));

  function goToJob(id) {
    if (!id) return;
    location.replace("/job.html?id=" + encodeURIComponent(String(id)));
  }

  function plainClick(ev) {
    return ev.button === 0 && !ev.metaKey && !ev.ctrlKey && !ev.shiftKey && !ev.altKey;
  }

  function openPosting() {
    if (postingHref) window.open(postingHref, "_blank", "noopener,noreferrer");
  }

  function onKey(ev) {
    if (document.querySelector("dialog[open]")) return;       // a window is open: Esc closes it, nothing else
    if (ev.defaultPrevented || ev.metaKey || ev.ctrlKey || ev.altKey || A.isTyping(ev)) return;
    const t = ev.target;
    const inWidget = !!(t && t.closest && t.closest('[role="radiogroup"], [role="tablist"], [role="menu"], dialog'));
    if (ev.key === "Escape") {
      ev.preventDefault();
      goBack();
    } else if (ev.key === "Backspace") {
      if (inWidget) return;
      ev.preventDefault();
      goBack();
    } else if (ev.key === "ArrowLeft" && !inWidget && prevId) {
      ev.preventDefault();
      goToJob(prevId);
    } else if (ev.key === "ArrowRight" && !inWidget && nextId) {
      ev.preventDefault();
      goToJob(nextId);
    } else if (ev.key === "Enter" && postingHref) {
      // Enter on a link, button or summary does its own thing; only a bare page opens the posting.
      if (t && t.closest && t.closest("a, button, summary, input, select, textarea, [role=radio], [role=tab]")) return;
      ev.preventDefault();
      openPosting();
    }
  }

  // ------------------------------------------------------------------------------------------ small parts

  const plain = (text, cls) => el("span", { class: cls, text });

  function factIndex(j) {
    const m = {};
    for (const f of j.fact_rows || []) m[f.field] = f;
    return m;
  }

  function isNewJob(j) {
    const since = parseTime(A.visit.get());
    const seen = parseTime(j.first_seen_at);
    return !!(since && seen && seen > since);
  }

  // ------------------------------------------------------------------------------------------ small parts (more)

  /** "rules", "job board" or "AI" for a fact's source; "" when unknown. */
  function srcWord(kind) {
    if (kind === "rules") return "rules";
    if (kind === "ats") return "job board";
    if (kind === "ai") return "AI";
    return "";
  }

  /** A button that opens and closes a block of content with the accordion motion (grid rows). */
  function disclosure(label, content, opts) {
    const o = opts || {};
    const open = !!o.open;
    const btn = el("button", { type: "button", class: "acc__btn", "aria-expanded": open ? "true" : "false" },
      icon("chevron-right", { size: 12, class: "acc__chev" }), el("span", { text: label }));
    const root = el("div", { class: ["acc", open && "is-open", o.class] }, btn,
      el("div", { class: "acc__wrap" }, el("div", { class: "acc__clip" }, content)));
    btn.addEventListener("click", () => {
      const on = !root.classList.contains("is-open");
      root.classList.toggle("is-open", on);
      btn.setAttribute("aria-expanded", on ? "true" : "false");
    });
    return root;
  }

  function skeletonPage() {
    const line = (w, cls) => {
      const s = el("span", { class: "skeleton " + (cls || "skeleton--line") });
      if (w) s.style.width = w + "%";
      return s;
    };
    const strip = el("div", { class: "sum-strip" });
    for (let i = 0; i < 4; i += 1) strip.append(el("div", { class: "sum-cell" }, line(40), line(60, "skeleton--title"), line(30)));
    return el("div", { class: "stack", "aria-hidden": "true" },
      el("div", { class: "card job-head" }, line(30), line(70, "skeleton--title"), line(46), el("div", { class: "cluster" }, line(0, "skeleton--chip"), line(0, "skeleton--chip"))),
      el("div", { class: "job-grid" },
        el("div", { class: "stack" }, el("div", { class: "card card--flush" }, strip), A.skeletonBlock(120), A.skeletonBlock(96), A.skeletonBlock(96)),
        el("div", { class: "stack" }, A.skeletonBlock(80), A.skeletonBlock(140))));
  }

  // ------------------------------------------------------------------------------------------ top row

  function topRow() {
    const back = el("a", {
      class: "btn btn--quiet job-back", href: "/", "data-tip": "Back to the feed  Esc", "data-tip-pos": "up",
      onclick: (ev) => { if (plainClick(ev)) { ev.preventDefault(); goBack(); } },
    }, icon("arrow-left"), "Feed");
    const bar = el("div", { class: "job-bar" }, back);
    if (orderIdx < 0) return bar;
    const step = (id, label, ic) => {
      if (!id) return el("button", { type: "button", class: "btn btn--icon btn--sm", disabled: true, "aria-label": label }, icon(ic));
      return el("a", {
        class: "btn btn--icon btn--sm", href: "/job.html?id=" + encodeURIComponent(String(id)), "aria-label": label,
        "data-tip": label + (ic === "chevron-left" ? "  ←" : "  →"), "data-tip-pos": "up",
        onclick: (ev) => { if (plainClick(ev)) { ev.preventDefault(); goToJob(id); } },
      }, icon(ic));
    };
    bar.append(el("div", { class: "cluster job-pager", role: "group", "aria-label": "Step through the feed" },
      step(prevId, "Previous job", "chevron-left"),
      el("span", { class: "job-pager__pos num", text: (orderIdx + 1) + " of " + orderIds.length }),
      step(nextId, "Next job", "chevron-right")));
    return bar;
  }

  // ------------------------------------------------------------------------------------------ zytheq

  const sendLabels = [];            // the labels of every "Send to Zytheq" button on screen (header and compact bar)
  let sentFlashTimer = null;

  function sendLabelText(j) {
    return Z && Z.entriesFor(j).length ? "Send again" : "Send to Zytheq";
  }

  /** The "Sent to" card in the side column: one status line per person, or "Not sent yet". */
  function paintZy(j) {
    for (const l of sendLabels) if (!sentFlashTimer) l.textContent = sendLabelText(j);
    if (!zyLine) return;
    const show = !!Z && Z.visible();
    zyLine.hidden = !show;
    if (!show) return;
    const list = zyLine.querySelector(".side-list");
    clear(list);
    const entries = Z.entriesFor(j);
    if (!entries.length) { list.append(el("p", { class: "side-none", text: "Not sent yet" })); return; }
    for (const e of entries) {
      const tone = e.status === "failed" ? "problem" : (e.status === "waiting" ? "" : (e.unassigned ? "caution" : "good"));
      const word = e.status === "failed" ? "Failed" : (e.status === "waiting" ? "Waiting" : "Sent");
      list.append(el("div", { class: ["status", tone && "status--" + tone, "side-status"], title: Z.describe(e) },
        el("span", { text: word + " · " + e.name + (e.status === "sent" && e.sentAt ? " · " + when(e.sentAt) : "") })));
    }
  }

  function flashSent(j) {
    clearTimeout(sentFlashTimer);
    for (const l of sendLabels) l.textContent = "Sent";
    sentFlashTimer = setTimeout(() => { sentFlashTimer = null; paintZy(j); }, 1500);
  }

  function sendToZytheq(j) {
    if (!Z) return;
    Z.openSend([{ id: j.id, title: j.title, company: j.company_name, entries: Z.entriesFor(j) }], { onSent: () => flashSent(j) });
  }

  /** The three actions of the header (and, smaller, of the sticky bar). Fresh nodes every call. */
  function actionNodes(j, small) {
    const sm = small ? " btn--sm" : "";
    const out = [];
    if (postingHref) {
      out.push(extLink(j.url, "Open posting", { class: "btn btn--primary" + sm, children: [icon("arrow-up-right")] }));
      if (Z && j.state === "open") {
        const label = el("span", { text: sendLabelText(j) });
        sendLabels.push(label);
        out.push(el("button", { type: "button", class: "btn" + sm, onclick: () => sendToZytheq(j) }, icon("send"), label));
      }
      const ico = el("span", { class: "copy-ico" }, icon("copy"));
      const copy = el("button", { type: "button", class: "btn btn--icon" + sm, "aria-label": "Copy link", "data-tip": "Copy link", "data-tip-pos": "up" }, ico);
      copy.addEventListener("click", async () => {
        const ok = await A.copyText(postingHref, { silent: true });
        if (!ok) { A.toast("Could not copy.", { kind: "problem" }); return; }
        ico.replaceChildren(icon("check"));
        ico.classList.add("is-done");
        copy.setAttribute("aria-label", "Link copied");
        setTimeout(() => { ico.replaceChildren(icon("copy")); ico.classList.remove("is-done"); copy.setAttribute("aria-label", "Copy link"); }, 1200);
      });
      out.push(copy);
    } else {
      out.push(el("span", { class: "t-meta muted-2", text: "This job has no usable posting address." }));
    }
    return out;
  }

  // ------------------------------------------------------------------------------------------ head

  function scrollToLocations() {
    const sec = document.getElementById("job-locations");
    if (sec) { sec.scrollIntoView({ block: "start" }); sec.focus({ preventScroll: true }); }
  }

  function headBlock(j) {
    const head = el("header", { class: "card job-head", dataset: j.role ? { role: j.role } : {} });
    const top = el("div", { class: "job-head__top" },
      A.monogram(j.company_name, { companyId: j.company_id }),
      el("span", { class: "job-company__name", text: j.company_name }),
      ...(j.company_groups || []).map((g) => chips.group(g)),
      j.company_is_delayed ? chips.delayed() : null);
    if (isNewJob(j)) top.append(el("span", { class: "status status--accent job-new", text: "New" }));
    head.append(top);
    head.append(el("h1", { class: "job-title", id: "job-title", text: j.title }));

    const locs = (j.all_locations && j.all_locations.length ? j.all_locations : j.locations) || [];
    const meta = el("div", { class: "job-meta" });
    const part = (...kids) => { if (meta.childNodes.length) meta.append(el("span", { class: "job-sep", "aria-hidden": "true", text: "·" })); meta.append(...kids); };
    if (j.role) part(el("span", { class: "role-tag", dataset: { role: j.role } }, el("span", { class: "role-dot", "aria-hidden": "true" }), roleName(j.role)));
    if (locs.length) {
      const where = el("span", { class: "job-where", text: locs[0] });
      part(where);
      if (locs.length > 1) meta.append(" ", el("button", { type: "button", class: "link-btn", text: "+" + (locs.length - 1), onclick: scrollToLocations }));
    } else part(dash("No location listed"), el("span", { class: "sr-only", text: "No location listed" }));
    part(el("span", { text: j.posted_at ? "Posted " + fmtPosted(j.posted_at) : "Posting date not stated" }));
    const lag = lagText(j.posted_at, j.first_seen_at);
    part(el("span", { class: isNewJob(j) ? "job-lag" : "", text: lag || "first seen " + when(j.first_seen_at) }));
    if (j.ai_state === "pending") {
      meta.append(" ", el("span", { class: "status status--ai", text: "AI is still reading this posting" }));
    }
    head.append(meta);

    sendLabels.length = 0;
    head.append(el("div", { class: "job-actions" }, ...actionNodes(j, false)));
    return head;
  }

  /** The slim bar that takes over when the header scrolls away (J-M3). */
  function compactBar(j) {
    const bar = el("div", { class: "job-compact", "aria-hidden": "true", inert: true },
      el("div", { class: "job-compact__inner" },
        el("div", { class: "job-compact__text" },
          el("span", { class: "job-compact__title", text: j.title }), el("span", { class: "job-compact__company", text: j.company_name })),
        el("div", { class: "job-compact__actions" }, ...actionNodes(j, true))));
    return bar;
  }

  function banners(j, f, hiddenOnlyUsPersons) {
    const out = [];
    if (j.state && j.state !== "open") {
      out.push(el("div", { class: "banner banner--problem", role: "status" }, icon("clock"),
        el("span", { text: "This posting has closed" + (j.closed_at ? " (" + when(j.closed_at) + ")" : "") +
          ". The company no longer lists it." })));
    }
    if (f && f.us_person_only) {
      const text = hiddenOnlyUsPersons
        ? "Flagged: US persons only. Hidden from the feed unless you turn on “Show US-persons jobs”."
        : "Flagged: US persons only." + (j.shown ? " It is in your feed because “Show US-persons jobs” is turned on." : "");
      out.push(el("div", { class: "banner banner--caution", role: "status" }, icon("flag"), el("span", { text })));
    }
    if (!j.details_fetched && j.state === "open") {
      out.push(el("div", { class: "banner banner--info", role: "status" }, icon("info"),
        el("span", { text: "The full posting has not been read yet. Its description is fetched on the next check, and the facts below fill in then." })));
    }
    return out;
  }

  // ------------------------------------------------------------------------------------------ summary strip

  function sumCell(label, value, opts) {
    const o = opts || {};
    let valueNode;
    if (o.empty && o.aiBusy) valueNode = el("div", { class: "sum-cell__value sum-cell__value--empty" }, el("span", { class: "spinner spinner--ai", "aria-hidden": "true" }), "Reading…");
    else if (o.empty) valueNode = el("div", { class: "sum-cell__value sum-cell__value--empty", text: value });
    else if (o.tone) valueNode = el("div", { class: "sum-cell__value" }, el("span", { class: "status status--" + o.tone }, el("span", { text: value })));
    else valueNode = el("div", { class: "sum-cell__value", text: value });
    const sub = el("div", { class: "sum-cell__sub" });
    if (o.sourceKind === "ai") sub.append(el("span", { class: "status status--ai", text: "AI", title: o.model ? "Read by " + o.model : "" }));
    else if (o.sourceKind) sub.append(el("span", { text: srcWord(o.sourceKind) }));
    else if (o.source) sub.append(el("span", { text: o.source }));
    if (o.unsure && o.sourceKind !== "ai") sub.append(el("span", { class: "status status--caution", text: "Unsure", title: "The rules could not settle this one." }));
    if (!sub.childNodes.length) sub.append(el("span", { class: "sr-only", text: "No source" }));
    return el("div", { class: "sum-cell" }, el("div", { class: "sum-cell__label", text: label }), valueNode, sub);
  }

  function summaryStrip(j, fr, hasFacts) {
    const busy = j.ai_state === "pending";
    const unsureSet = new Set((j.facts && j.facts.unsure) || []);
    const notRead = "Not read yet";
    const notStated = "Not stated";

    // Workplace and job type: the stored row value (from the job board) backs up the extracted fact.
    const simple = (label, field, rowValue, nameFn) => {
      const f = fr[field];
      const v = (f && f.value) || rowValue || null;
      if (!v) {
        return sumCell(label, hasFacts ? notStated : notRead, {
          empty: true, aiBusy: busy, unsure: unsureSet.has(field), source: hasFacts ? "" : "read on the next check",
        });
      }
      const fromFact = !!(f && f.value);
      const kind = fromFact ? f.source : "ats";
      return sumCell(label, nameFn(v), { sourceKind: kind, model: fromFact ? f.model : null, unsure: unsureSet.has(field) });
    };
    const workplace = simple("Workplace", "workplace", j.workplace, workplaceName);
    const jobType = simple("Job type", "job_type", j.employment_type, employmentName);

    // Experience: the minimum and maximum are two facts, shown as one value.
    let experience;
    const fMin = fr.min_years;
    const fMax = fr.max_years;
    const minV = fMin && fMin.value !== null && fMin.value !== undefined ? fMin.value : null;
    const maxV = fMax && fMax.value !== null && fMax.value !== undefined ? fMax.value : null;
    const expUnsure = unsureSet.has("min_years") || unsureSet.has("max_years");
    if (minV === null && maxV === null) {
      experience = sumCell("Experience", hasFacts ? notStated : notRead, {
        empty: true, aiBusy: busy, unsure: expUnsure, source: hasFacts ? "" : "read on the next check",
      });
    } else {
      const src = minV !== null ? fMin : fMax;
      experience = sumCell("Experience", experienceText(minV, maxV, true) + (j.facts && j.facts.years_preferred ? " preferred" : ""), { sourceKind: src.source, model: src.model, unsure: expUnsure });
    }

    // Visa
    let visa;
    const fs = fr.sponsorship;
    if (!hasFacts || !fs) {
      visa = sumCell("Visa sponsorship", notRead, { empty: true, aiBusy: busy, source: "read on the next check" });
    } else if (fs.value === "offered" || fs.value === "not_offered") {
      visa = sumCell("Visa sponsorship", sponsorshipName(fs.value), {
        tone: fs.value === "offered" ? "good" : "problem", sourceKind: fs.source, model: fs.model, unsure: unsureSet.has("sponsorship"),
      });
    } else {
      visa = sumCell("Visa sponsorship", "Not mentioned", { empty: true, unsure: unsureSet.has("sponsorship"), source: "the posting says nothing about it" });
    }
    return el("section", { class: "card card--flush", "aria-label": "Summary" }, el("div", { class: "sum-strip" }, workplace, jobType, experience, visa));
  }

  // ------------------------------------------------------------------------------------------ screening

  const TONE_ICON = { good: "check-circle", caution: "alert", problem: "block", neutral: "info", pending: "clock" };
  const TONE_WORD = { good: "Passed: ", caution: "Note: ", problem: "Failed: ", neutral: "Note: ", pending: "Waiting: " };
  const COVERED_LABELS = new Set(["experience not stated", "experience preferred", "type not stated", "clearance preferred",
    "visa sponsorship not offered", "visa sponsorship offered", "part-time", "contract", "contract-to-hire", "temporary"]);

  function experienceLine(f, st) {
    const min = f.min_years;
    const max = f.max_years;
    const has = (x) => x !== null && x !== undefined;
    if (!has(min) && !has(max)) return { tone: "neutral", text: "Experience not stated", detail: "Postings that do not state it are kept." };
    const asks = experienceText(min, max, true);
    if (f.years_preferred) return { tone: "neutral", text: "Prefers " + asks, detail: "It is not a requirement, so your range does not apply." };
    if (has(max)) {
      const range = st ? "overlaps the " + st.experience_min + " to " + st.experience_max + " years you set" : "";
      return { tone: "good", text: "Asks for " + asks, detail: range };
    }
    const base = "states a minimum only (" + min + "+)";
    let detail = base;
    if (st && st.experience_mode === "open_ended_show_all") detail = base + ", which you chose to show";
    else if (st && st.experience_mode === "open_ended_2_to_6") detail = base + "; you show open-ended minimums from " + (st.experience_min - 1) + " to " + st.experience_max;
    else if (st && st.experience_mode === "min_in_range") detail = base + "; you show minimums from " + st.experience_min + " to " + st.experience_max;
    return { tone: "good", text: "Experience rule", detail };
  }

  function whyItems(j, st) {
    const f = j.facts;
    const items = [];
    const add = (tone, text, detail) => items.push({ tone, text, detail: detail || "" });

    const byAi = typeof j.role_keyword === "string" && j.role_keyword.startsWith("ai: ");
    if (j.role) {
      add((j.labels || []).includes("role unsure") ? "caution" : "good", "Title matches " + roleName(j.role),
        byAi ? "sorted by the AI from the title (change it under Settings, AI titles)"
          : (j.role_keyword ? "matched phrase: “" + j.role_keyword + "”" : ""));
    }

    const locs = (j.all_locations && j.all_locations.length ? j.all_locations : j.locations) || [];
    if (j.location_status === "us") {
      add("good", "Located in the United States", locs.length === 1 ? locs[0] : (locs.length > 1 ? plural(locs.length, "location") + " listed, at least one in the US" : ""));
    } else if (j.location_status === "unclear") {
      add("neutral", "Location is not clear", "kept because it is not clearly outside the US");
    } else if (j.location_status === "non_us") {
      add("problem", "Located outside the US", "");
    }

    const posted = parseTime(j.posted_at);
    const base = parseTime(j.company_baseline_at);
    if (j.backfilled) {
      add("good", "Recent posting that was already there at the app’s first look at this company", posted ? "counted as new · posted " + fmtPosted(j.posted_at) : "counted as new");
    } else if (posted && base && posted >= base) {
      add("good", "Posted after the app’s first look at this company", "first look " + when(j.company_baseline_at) + " · posted " + fmtPosted(j.posted_at));
    } else if (!posted && base) {
      add("neutral", "No posting date given", "Postings without a date are kept.");
    }

    const type = (f && f.job_type) || j.employment_type;
    if (!type) add("neutral", "Job type not stated", "Postings that do not state it are kept.");
    else add("good", "Job type: " + employmentName(type), st && Array.isArray(st.job_types_shown) && st.job_types_shown.includes(type) ? "one of the types you show" : "");

    if (!f) {
      add("pending", "Clearance, citizenship, experience and visa are checked once the full posting is read", "This happens on the next check.");
    } else {
      if (f.clearance === "required") add("problem", "Security clearance required", "");
      else if (f.clearance === "preferred") add("caution", "Security clearance preferred", "not required, so the job was kept");
      else add("good", "No security clearance required", "");

      if (f.citizen_only) add("problem", "Limited to US citizens", "");
      if (f.us_person_only) {
        add("caution", "Limited to US persons", j.shown ? "shown because “Show US-persons jobs” is on" : "hidden unless you turn on “Show US-persons jobs”");
      }
      if (!f.citizen_only && !f.us_person_only) add("good", "Not limited to US citizens or US persons", "");

      const exp = experienceLine(f, st);
      add(exp.tone, exp.text, exp.detail);

      if (f.sponsorship === "offered") add("good", "Sponsors visas", "");
      else if (f.sponsorship === "not_offered") {
        add("caution", "No visa sponsorship offered", st && !st.hide_no_sponsorship ? "you have not chosen to hide these" : "");
      }
    }
    return items;
  }

  function whyList(items) {
    const ul = el("ul", { class: "why-list" });
    for (const it of items) {
      ul.append(el("li", { class: "why-item why-item--" + it.tone },
        el("span", { class: "why-item__icon" }, icon(TONE_ICON[it.tone] || "info")),
        el("span", { class: "why-item__text" }, el("span", { class: "sr-only", text: TONE_WORD[it.tone] || "" }), it.text),
        it.detail ? el("span", { class: "why-item__detail", text: it.detail }) : null));
    }
    return ul;
  }

  /** Screening: what stopped it or needs a look first; the checks that passed fold into one line. */
  function screeningSection(j, st, hiddenOnlyUsPersons) {
    const sec = el("section", { class: "job-section", "aria-labelledby": "h-why" });
    const reasons = j.hidden_reasons || [];
    const notInFeed = !j.shown && reasons.length && !hiddenOnlyUsPersons;
    const outcome = notInFeed ? el("span", { class: "status status--problem", text: "Not in your feed" })
      : (j.shown ? el("span", { class: "status status--good", text: "Shown in your feed" }) : el("span", { class: "status status--caution", text: "Hidden from your feed" }));
    sec.append(el("div", { class: "sec-head" }, el("h2", { class: "sec-head__title", id: "h-why", text: "Screening" }), outcome));
    const card = el("div", { class: "card card--flush" });
    if (notInFeed) {
      card.append(whyList(reasons.map((r) => ({ tone: "problem", text: A.pretty(r), detail: "" }))));
    } else {
      const items = whyItems(j, st);
      const rank = { problem: 0, pending: 1, caution: 2, neutral: 2 };
      const loud = items.filter((i) => i.tone !== "good").sort((a, b) => rank[a.tone] - rank[b.tone]);
      const passed = items.filter((i) => i.tone === "good");
      if (loud.length) card.append(whyList(loud));
      if (passed.length) {
        card.append(disclosure(passed.length === 1 ? "1 check passed" : passed.length + " checks passed", whyList(passed), { class: "acc--flush" }));
      }
    }
    sec.append(card);
    const labels = (j.labels || []).filter((l) => !COVERED_LABELS.has(l));
    if (labels.length) {
      sec.append(el("div", { class: "cluster cluster--tight job-labels" },
        el("span", { class: "t-meta muted-2", text: "Labels" }), ...labels.map((l) => chip("quiet", A.pretty(l)))));
    }
    if (j.ai_state === "pending") {
      sec.append(el("p", { class: "t-meta muted job-note" }, el("span", { class: "status status--ai", text: "An AI model is still reading this posting, so some of the above can change." })));
    }
    return sec;
  }

  // ------------------------------------------------------------------------------------------ evidence

  function evidenceSection(j, fr, hasFacts) {
    const items = [];
    const addItem = (label, value, src, model, evidences, unsure, tone) => {
      const quotes = Array.from(new Set(evidences.filter((e) => typeof e === "string" && e.trim())));
      if (quotes.length) items.push({ label, value, src, model, quotes, unsure, tone });
    };
    const unsureSet = new Set((j.facts && j.facts.unsure) || []);
    const fMin = fr.min_years;
    const fMax = fr.max_years;
    const minV = fMin && fMin.value !== null && fMin.value !== undefined ? fMin.value : null;
    const maxV = fMax && fMax.value !== null && fMax.value !== undefined ? fMax.value : null;
    const expSrc = minV !== null ? fMin : (maxV !== null ? fMax : (fMin || fMax));
    addItem("Experience", experienceText(minV, maxV, true) + (j.facts && j.facts.years_preferred ? " preferred" : "") || "Not stated", expSrc ? expSrc.source : "", expSrc ? expSrc.model : null,
      [fMin && fMin.evidence, fMax && fMax.evidence], unsureSet.has("min_years") || unsureSet.has("max_years"), "");
    for (const field of ["sponsorship", "citizen_only", "us_person_only", "clearance", "job_type", "workplace"]) {
      const f = fr[field];
      if (!f) continue;
      const label = field === "workplace" ? "Workplace" : A.factName(field);
      const tone = field === "sponsorship" ? (f.value === "offered" ? "good" : (f.value === "not_offered" ? "problem" : "")) : "";
      addItem(label, factValue(field, f.value), f.source, f.model, [f.evidence], unsureSet.has(field), tone);
    }
    const sec = el("section", { class: "job-section", "aria-labelledby": "h-says" },
      el("div", { class: "sec-head" }, el("h2", { class: "sec-head__title", id: "h-says", text: "Evidence" })));
    if (!hasFacts) {
      sec.append(el("p", { class: "muted", text: j.details_fetched
        ? "Nothing was recorded from the posting text."
        : "Not read yet. The description is fetched on the next check." }));
      return j.state === "open" || j.details_fetched ? sec : null;   // a closed job that was never read has nothing to say
    }
    if (!items.length) return null;
    const card = el("div", { class: "card card--flush" });
    for (const it of items) {
      const srcTag = it.src === "ai"
        ? el("span", { class: "status status--ai", text: "AI" + (it.model ? " · " + it.model : "") })
        : el("span", { class: "ev__src", text: A.sourceName(it.src, null) });
      card.append(el("figure", { class: "ev" },
        el("figcaption", { class: "ev__head" },
          el("span", { class: "ev__label", text: it.label }),
          it.tone ? el("span", { class: "status status--" + it.tone, text: it.value }) : el("span", { class: "chip chip--quiet", text: it.value }),
          it.unsure ? el("span", { class: "status status--caution", text: "Unsure" }) : null,
          srcTag),
        ...it.quotes.map((q) => el("blockquote", { class: "quote", text: "“" + q + "”" }))));
    }
    sec.append(card);
    return sec;
  }

  // ------------------------------------------------------------------------------------------ side column

  const LOC_SHOWN = 6;

  function locationsCard(j) {
    const all = (j.all_locations && j.all_locations.length ? j.all_locations : j.locations) || [];
    const members = j.members || [];
    const sec = el("section", { class: "card side-card", id: "job-locations", tabindex: "-1", "aria-labelledby": "h-locs" },
      el("h2", { class: "side-card__title", id: "h-locs", text: "Locations" + (all.length ? " (" + all.length + ")" : "") }));
    if (j.location_status) sec.append(el("p", { class: "side-note", text: "Judged as: " + locationStatusName(j.location_status) }));
    const rows = [];
    const perPosting = members.length > 1 && members.some((m) => m.locations && m.locations.length);
    if (perPosting) {
      for (const m of members) {
        const text = (m.locations && m.locations.length) ? m.locations.join("; ") : "No location listed";
        rows.push(el("li", { class: "loc-item" },
          el("span", { class: "loc-item__text", text }),
          m.id === j.id ? el("span", { class: "chip chip--quiet", text: "This posting" }) : null,
          extLink(m.url, "", { class: "loc-item__link btn btn--quiet btn--icon btn--sm", children: [icon("arrow-up-right"), el("span", { class: "sr-only", text: "Open this posting" })] })));
      }
    } else if (all.length) {
      for (const l of all) rows.push(el("li", { class: "loc-item" }, el("span", { class: "loc-item__text", text: l })));
    } else {
      rows.push(el("li", { class: "loc-item" }, el("span", { class: "muted-2", text: "No location listed" })));
    }
    const ul = el("ul", { class: "loc-list" }, ...rows.slice(0, LOC_SHOWN));
    sec.append(ul);
    if (rows.length > LOC_SHOWN) {
      sec.append(disclosure("Show all " + rows.length, el("ul", { class: "loc-list" }, ...rows.slice(LOC_SHOWN)), { class: "acc--plain" }));
    }
    if (members.length > 1) {
      sec.append(el("p", { class: "side-note", text: "The company posted this job " + members.length + " times, once for each place. They are shown as one job." }));
    }
    return sec;
  }

  function recordCard(j) {
    const kv = el("dl", { class: "kv job-record__kv" });
    const row = (k, v) => {
      if (v === null || v === undefined || v === "") return;
      kv.append(el("dt", { text: k }), el("dd", {}, v));
    };
    const idButton = (value) => el("button", {
      type: "button", class: "link-btn mono id-copy", text: String(value), "data-tip": "Copy", "data-tip-pos": "left",
      onclick: () => A.copyText(String(value), { message: "Copied." }),
    });
    const source = atsName(j.company_ats_type) + (j.source_family && j.source_family !== j.company_ats_type ? " (" + j.source_family + ")" : "");
    row("First seen", when(j.first_seen_at));
    row("Posted", j.posted_at ? fmtPosted(j.posted_at) : "Not stated");
    row("Applicant system", source);
    row("Source job id", j.job_id ? idButton(j.job_id) : null);
    row("Internal id", j.id ? idButton(j.id) : null);
    row("Department", j.department || null);
    row("Role and phrase", j.role ? roleName(j.role) + (j.role_keyword ? " · “" + j.role_keyword + "”" : "") : null);
    row("Location judgement", j.location_status ? locationStatusName(j.location_status) : null);
    row("Last seen", when(j.last_seen_at));
    row("Page last re-checked", j.last_checked_at ? when(j.last_checked_at) : null);
    row("Closed", j.closed_at ? when(j.closed_at) : null);
    row("Details fetched", j.details_fetched ? "Yes" : "Not yet");
    row("AI reading", aiStateName(j.ai_state) + (j.ai_model ? " (" + j.ai_model + ")" : ""));
    row("Shown in the feed", j.shown ? "Yes" : "No" + ((j.hidden_reasons || []).length ? ": " + j.hidden_reasons.join("; ") : ""));
    row("Delayed source", j.company_is_delayed ? "Yes: this source lists jobs late" : null);
    row("Company lists", (j.company_groups || []).length ? j.company_groups.map(groupName).join(", ") : null);
    return el("section", { class: "card side-card", "aria-labelledby": "h-rec" },
      el("h2", { class: "side-card__title", id: "h-rec", text: "Record" }), kv);
  }

  function keyHint() {
    const hint = el("p", { class: "job-keys" });
    const k = (t) => el("kbd", { class: "kbd", text: t });
    hint.append(k("Esc"), " back");
    if (prevId || nextId) hint.append(k("←"), k("→"), " previous / next");
    if (postingHref) hint.append(k("Enter"), " open posting");
    return hint;
  }

  // ------------------------------------------------------------------------------------------ states

  function notFound(message) {
    clear(page);
    page.append(topRow(), el("div", { class: "empty card" },
      icon("search", { size: 20 }),
      el("div", { class: "empty__title", text: "This job is not in the app" }),
      el("p", { class: "empty__text", text: message || "It may have closed, or it no longer matches your settings." }),
      el("a", { class: "btn", href: "/", onclick: (ev) => { if (plainClick(ev)) { ev.preventDefault(); goBack(); } } }, "Back to the feed")));
  }

  function loadError(err, retry) {
    clear(page);
    page.append(topRow(), el("div", { class: "empty card" },
      icon("alert", { size: 20 }),
      el("div", { class: "empty__title", text: "Could not load this job" }),
      el("p", { class: "empty__text", text: A.errorText(err) }),
      el("button", { type: "button", class: "btn", onclick: retry }, "Try again")));
  }

  // ------------------------------------------------------------------------------------------ render

  let stuckObserver = null;

  function render(j, st) {
    const fr = factIndex(j);
    const f = j.facts || null;
    const hasFacts = !!f;
    postingHref = safeUrl(j.url);
    const reasons = j.hidden_reasons || [];
    const hiddenOnlyUsPersons = !j.shown && reasons.length > 0 && reasons.every((r) => r === "US persons only");

    A.setTitle(j.title + " · Jobs");
    shownJob = j;
    if (stuckObserver) { stuckObserver.disconnect(); stuckObserver = null; }
    for (const old of document.querySelectorAll(".job-compact")) old.remove();
    clear(page);

    const head = headBlock(j);
    const compact = compactBar(j);
    const ev = evidenceSection(j, fr, hasFacts);
    const main = el("div", { class: "job-main stack stack--loose" }, summaryStrip(j, fr, hasFacts),
      el("div", { class: ["job-duo", !ev && "job-duo--one"] }, screeningSection(j, st, hiddenOnlyUsPersons), ev));

    zyLine = el("section", { class: "card side-card", "aria-labelledby": "h-sent", hidden: true },
      el("h2", { class: "side-card__title", id: "h-sent", text: "Sent to" }), el("div", { class: "side-list", role: "status" }));
    const side = el("aside", { class: "job-side", "aria-label": "Locations and record" }, zyLine, locationsCard(j), recordCard(j));

    page.append(topRow(), head, ...banners(j, f, hiddenOnlyUsPersons).map((b) => el("div", { class: "job-banner" }, b)),
      el("div", { class: "job-grid" }, main, side), keyHint());
    document.body.append(compact);
    paintZy(j);

    if ("IntersectionObserver" in window) {
      stuckObserver = new IntersectionObserver(([e]) => {
        const stuck = !e.isIntersecting && e.boundingClientRect.top < 0;
        compact.classList.toggle("is-shown", stuck);
        if (stuck) compact.removeAttribute("inert"); else compact.setAttribute("inert", "");
        compact.setAttribute("aria-hidden", stuck ? "false" : "true");
      }, { rootMargin: "-" + parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--appbar-h")) + "px 0px 0px 0px" });
      stuckObserver.observe(head);
    }
  }

  async function load(id) {
    clear(page);
    page.setAttribute("aria-busy", "true");
    page.append(topRow(), skeletonPage());
    let job = null;
    let st = null;
    try {
      const [jobRes, settingsRes] = await Promise.all([
        api("/api/job/" + encodeURIComponent(id)),
        api("/api/settings").then((s) => (s && s.settings) || null).catch(() => null),
        Z ? Z.init({ job: Number(id) }) : null,          // never rejects
        A.logos.load(),                                  // never rejects
      ]);
      job = jobRes;
      st = settingsRes;
    } catch (e) {
      page.removeAttribute("aria-busy");
      if (e && e.status === 404) notFound();
      else loadError(e, () => load(id));
      return;
    }
    page.removeAttribute("aria-busy");
    if (!job) { notFound(); return; }
    try { await A.visit.init(); } catch (e) { /* the NEW mark is optional */ }
    render(job, st);
  }

  A.ready(async () => {
    cameFromFeed = detectCameFromFeed();
    const id = new URLSearchParams(location.search).get("id");
    if (!id || !/^\d+$/.test(id)) {
      notFound("No job was chosen. Open one from the feed.");
      document.addEventListener("keydown", onKey);
      return;
    }
    orderIds = readOrder();
    orderIdx = orderIds.indexOf(Number(id));
    if (orderIdx < 0) { orderIds = []; } else {
      prevId = orderIdx > 0 ? orderIds[orderIdx - 1] : null;
      nextId = orderIdx < orderIds.length - 1 ? orderIds[orderIdx + 1] : null;
    }
    document.addEventListener("keydown", onKey);
    if (Z) Z.onChange(() => { if (shownJob) paintZy(shownJob); });
    await load(id);
  });
})();
