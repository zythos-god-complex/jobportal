"use strict";
// Job detail page (docs/UI_PLAN.md section 7). Loaded after common.js. Plain ES2020, no build step.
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

  /** "from rules", "from AI (model)", "from job board"; "" when the source is unknown. */
  function sourceText(source, model) {
    if (source === "rules") return "from rules";
    if (source === "ats") return "from job board";
    if (source === "ai") return model ? "from AI (" + model + ")" : "from AI";
    return "";
  }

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

  function skeletonPage() {
    const line = (w, cls) => {
      const s = el("span", { class: "skeleton " + (cls || "skeleton--line") });
      if (w) s.style.width = w + "%";
      return s;
    };
    const cards = el("div", { class: "job-facts" });
    for (let i = 0; i < 4; i += 1) cards.append(A.skeletonBlock(96));
    return el("div", { class: "stack stack--loose", "aria-hidden": "true" },
      line(18), line(70, "skeleton--title"), line(46), line(30),
      el("div", { class: "cluster" }, line(0, "skeleton--chip"), line(0, "skeleton--chip")),
      cards, A.skeletonBlock(220), A.skeletonBlock(120));
  }

  // ------------------------------------------------------------------------------------------ top bar

  function navBar() {
    const back = el("a", {
      class: "btn btn--quiet job-back", href: "/", title: "Back to feed (Esc)",
      onclick: (ev) => { if (plainClick(ev)) { ev.preventDefault(); goBack(); } },
    }, icon("arrow-left"), "Back to feed");
    const bar = el("div", { class: "job-bar" }, back);
    if (orderIdx < 0) return bar;
    const step = (id, label, ic, first) => {
      if (!id) {
        return el("button", { type: "button", class: "btn btn--sm", disabled: true },
          first ? icon(ic) : null, label, first ? null : icon(ic));
      }
      return el("a", {
        class: "btn btn--sm", href: "/job.html?id=" + encodeURIComponent(String(id)),
        title: first ? "Previous job (left arrow)" : "Next job (right arrow)",
        onclick: (ev) => { if (plainClick(ev)) { ev.preventDefault(); goToJob(id); } },
      }, first ? icon(ic) : null, label, first ? null : icon(ic));
    };
    bar.append(el("div", { class: "cluster", role: "group", "aria-label": "Step through the feed" },
      el("span", { class: "t-meta muted-2 num", text: (orderIdx + 1) + " of " + orderIds.length }),
      step(prevId, "Previous", "chevron-left", true),
      step(nextId, "Next", "chevron-right", false)));
    return bar;
  }

  // ------------------------------------------------------------------------------------------ zytheq

  /** Who this job was sent for, and how far that got (empty when it never was). */
  function paintZy(j) {
    if (!zyLine || !Z) return;
    clear(zyLine);
    const entries = Z.entriesFor(j);
    if (!entries.length) return;
    zyLine.append(el("span", { text: "Zytheq" }));
    for (const e of entries) {
      const text = e.name + " · " + Z.describe(e);
      if (e.status === "waiting") zyLine.append(chip("quiet", text, { icon: "clock" }));
      else zyLine.append(chip("meaning", text, { tone: e.status === "failed" ? "problem" : (e.unassigned ? "caution" : "good"), icon: "send" }));
    }
  }

  function sendToZytheq(j) {
    if (!Z) return;
    Z.openSend([{ id: j.id, title: j.title, company: j.company_name, entries: Z.entriesFor(j) }], {});
  }

  // ------------------------------------------------------------------------------------------ head

  function headBlock(j, f) {
    const head = el("header", { class: "job-head", dataset: j.role ? { role: j.role } : {} });
    const idText = el("div", { class: "job-id__text" });
    if (j.role) {
      idText.append(el("div", { class: "job-role role-tag", dataset: { role: j.role } },
        el("span", { class: "role-dot", "aria-hidden": "true" }), roleName(j.role)));
    }

    const locs = (j.all_locations && j.all_locations.length ? j.all_locations : j.locations) || [];
    const company = el("div", { class: "job-company" },
      el("span", { class: "job-company__name", text: j.company_name }),
      ...(j.company_groups || []).map((g) => chips.group(g)),
      j.company_is_delayed ? chips.delayed() : null);
    company.append(el("span", { class: "job-sep", "aria-hidden": "true", text: "·" }));
    const where = el("span", { class: "job-where" }, icon("pin", { size: 14 }));
    if (locs.length) {
      where.append(el("span", { text: locs[0] }));
      if (locs.length > 1) {
        where.append(el("button", {
          type: "button", class: "link-btn t-meta", text: "+" + (locs.length - 1) + " more",
          onclick: () => {
            const sec = document.getElementById("job-locations");
            if (sec) { sec.scrollIntoView({ block: "start" }); sec.focus({ preventScroll: true }); }
          },
        }));
      }
    } else {
      where.append(dash("No location listed"));
    }
    company.append(where);
    idText.append(company);
    head.append(el("div", { class: "job-id" }, A.monogram(j.company_name, { large: true, companyId: j.company_id }), idText));
    head.append(el("h1", { class: "job-title", id: "job-title", text: j.title }));

    const flagChips = chips.flags({
      us_person_hidden: !!(f && f.us_person_only), labels: j.labels || [], is_delayed_source: false,
    });
    const meta = el("div", { class: "job-meta" });
    if (isNewJob(j)) meta.append(chips.newMark(), " ");
    const lag = lagText(j.posted_at, j.first_seen_at);
    meta.append(el("span", { text: j.posted_at ? "Posted " + fmtPosted(j.posted_at) : "Posting date not stated" }),
      el("span", { class: "job-sep", "aria-hidden": "true", text: "·" }),
      el("span", { class: lag ? "job-lag" : "", text: lag || "first seen " + when(j.first_seen_at) }));
    if (j.ai_state === "pending") meta.append(" ", chips.aiChecking());
    head.append(meta);
    if (flagChips.length) head.append(el("div", { class: "cluster cluster--tight" }, ...flagChips));

    const actions = el("div", { class: "job-actions" });
    if (postingHref) {
      actions.append(
        extLink(j.url, "Open the posting", { class: "btn btn--primary", children: [icon("external")] }),
        el("button", {
          type: "button", class: "btn", onclick: () => A.copyText(postingHref, { message: "Posting link copied." }),
        }, icon("copy"), "Copy link"));
      if (Z && j.state === "open") {
        actions.append(el("button", { type: "button", class: "btn", onclick: () => sendToZytheq(j) }, icon("send"), "Send to Zytheq"));
      }
    } else {
      actions.append(el("span", { class: "t-meta muted-2", text: "This job has no usable posting address." }));
    }
    head.append(actions);
    zyLine = el("p", { class: "job-zy", role: "status" });
    head.append(zyLine);
    paintZy(j);
    return head;
  }

  function banners(j, f, hiddenOnlyUsPersons) {
    const out = [];
    if (j.state && j.state !== "open") {
      out.push(el("div", { class: "banner banner--caution", role: "status" }, icon("clock"),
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

  // ------------------------------------------------------------------------------------------ fact cards

  function factCard(label, value, opts) {
    const o = opts || {};
    const aiBusy = o.aiBusy && (o.empty || o.unsure);
    const valueNode = o.empty
      ? el("div", { class: "fact-card__value fact-card__value--empty", text: value })
      : el("div", { class: ["fact-card__value", o.tone && "fact-card__value--" + o.tone], text: value });
    const sub = el("div", { class: "fact-card__sub" });
    if (o.source) sub.append(el("span", { text: o.source }));
    if (o.unsure && !(o.sourceKind === "ai")) {
      sub.append(chip("meaning", "Unsure", { tone: "caution", icon: "alert", title: "The rules could not settle this one." }));
    }
    if (aiBusy) sub.append(chips.aiChecking());
    if (!sub.childNodes.length) sub.append(el("span", { class: "sr-only", text: "No source" }));
    return el("div", { class: "fact-card" }, el("div", { class: "fact-card__label", text: label }), valueNode, sub);
  }

  function factCards(j, fr, hasFacts) {
    const busy = j.ai_state === "pending";
    const unsureSet = new Set((j.facts && j.facts.unsure) || []);
    const notRead = "Not read yet";
    const notStated = "Not stated";

    // Arrangement and job type: the stored row value (from the job board) backs up the extracted fact.
    const simple = (label, field, rowValue, nameFn) => {
      const f = fr[field];
      const v = (f && f.value) || rowValue || null;
      if (!v) {
        return factCard(label, hasFacts ? notStated : notRead, {
          empty: true, aiBusy: busy, unsure: unsureSet.has(field), source: hasFacts ? "" : "read on the next check",
        });
      }
      const fromFact = !!(f && f.value);
      const kind = fromFact ? f.source : "ats";
      return factCard(label, nameFn(v), {
        source: sourceText(kind, fromFact ? f.model : null), sourceKind: kind, unsure: unsureSet.has(field), aiBusy: busy,
      });
    };
    const arrangement = simple("Arrangement", "workplace", j.workplace, workplaceName);
    const jobType = simple("Job type", "job_type", j.employment_type, employmentName);

    // Experience: the minimum and maximum are two facts, shown as one value.
    let experience;
    const fMin = fr.min_years;
    const fMax = fr.max_years;
    const minV = fMin && fMin.value !== null && fMin.value !== undefined ? fMin.value : null;
    const maxV = fMax && fMax.value !== null && fMax.value !== undefined ? fMax.value : null;
    const expUnsure = unsureSet.has("min_years") || unsureSet.has("max_years");
    if (minV === null && maxV === null) {
      experience = factCard("Experience", hasFacts ? notStated : notRead, {
        empty: true, aiBusy: busy, unsure: expUnsure, source: hasFacts ? "" : "read on the next check",
      });
    } else {
      const src = minV !== null ? fMin : fMax;
      experience = factCard("Experience", experienceText(minV, maxV, true), {
        source: sourceText(src.source, src.model), sourceKind: src.source, unsure: expUnsure, aiBusy: busy,
      });
    }

    // Visa
    let visa;
    const fs = fr.sponsorship;
    if (!hasFacts || !fs) {
      visa = factCard("Visa", notRead, { empty: true, aiBusy: busy, source: "read on the next check" });
    } else if (fs.value === "offered" || fs.value === "not_offered") {
      visa = factCard("Visa", sponsorshipName(fs.value), {
        tone: fs.value === "offered" ? "good" : "problem", source: sourceText(fs.source, fs.model),
        sourceKind: fs.source, unsure: unsureSet.has("sponsorship"), aiBusy: busy,
      });
    } else {
      visa = factCard("Visa", "Not mentioned", {
        empty: true, aiBusy: busy, unsure: unsureSet.has("sponsorship"), source: "the posting says nothing about it",
      });
    }
    return el("section", { class: "job-facts", "aria-label": "Key facts" }, arrangement, jobType, experience, visa);
  }

  // ------------------------------------------------------------------------------------------ why you are seeing this

  const TONE_ICON = { good: "check-circle", caution: "alert", problem: "block", neutral: "info", pending: "clock" };
  const TONE_WORD = { good: "Passed: ", caution: "Note: ", problem: "Failed: ", neutral: "Note: ", pending: "Waiting: " };
  const COVERED_LABELS = new Set(["experience not stated", "type not stated", "clearance preferred",
    "visa sponsorship not offered", "visa sponsorship offered", "part-time", "contract", "contract-to-hire", "temporary"]);

  function experienceLine(f, st) {
    const min = f.min_years;
    const max = f.max_years;
    const has = (x) => x !== null && x !== undefined;
    if (!has(min) && !has(max)) return { tone: "neutral", text: "Experience not stated", detail: "Postings that do not state it are kept." };
    const asks = experienceText(min, max, true);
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

  function whySection(j, st, hiddenOnlyUsPersons) {
    const sec = el("section", { class: "job-section", "aria-labelledby": "h-why" });
    const reasons = j.hidden_reasons || [];
    if (!j.shown && reasons.length && !hiddenOnlyUsPersons) {
      sec.append(el("h2", { class: "t-h2", id: "h-why", text: "Why this is not in your feed" }));
      sec.append(whyList(reasons.map((r) => ({ tone: "problem", text: A.pretty(r), detail: "" }))));
      return sec;
    }
    sec.append(el("h2", { class: "t-h2", id: "h-why", text: "Why you are seeing this" }));
    const card = el("div", { class: "card card--flush" }, whyList(whyItems(j, st)));
    sec.append(card);
    const labels = (j.labels || []).filter((l) => !COVERED_LABELS.has(l));
    if (labels.length) {
      sec.append(el("div", { class: "cluster cluster--tight job-labels" },
        el("span", { class: "t-meta muted-2", text: "Labels" }), ...labels.map((l) => chip("quiet", A.pretty(l)))));
    }
    if (j.ai_state === "pending") {
      sec.append(el("p", { class: "t-meta muted" }, chips.aiChecking(), " An AI model is still reading this posting, so some of the above can change."));
    }
    return sec;
  }

  // ------------------------------------------------------------------------------------------ what the posting says

  function sayingsSection(j, fr, hasFacts) {
    const items = [];
    const addItem = (label, value, src, evidences) => {
      const quotes = Array.from(new Set(evidences.filter((e) => typeof e === "string" && e.trim())));
      if (quotes.length) items.push({ label, value, src, quotes });
    };
    const fMin = fr.min_years;
    const fMax = fr.max_years;
    const minV = fMin && fMin.value !== null && fMin.value !== undefined ? fMin.value : null;
    const maxV = fMax && fMax.value !== null && fMax.value !== undefined ? fMax.value : null;
    const expSrc = minV !== null ? fMin : (maxV !== null ? fMax : (fMin || fMax));
    addItem("Experience", experienceText(minV, maxV, true) || "Not stated", expSrc ? A.sourceName(expSrc.source, expSrc.model) : "",
      [fMin && fMin.evidence, fMax && fMax.evidence]);
    for (const field of ["sponsorship", "citizen_only", "us_person_only", "clearance", "job_type", "workplace"]) {
      const f = fr[field];
      if (!f) continue;
      const label = field === "workplace" ? "Arrangement" : A.factName(field);
      addItem(label, factValue(field, f.value), A.sourceName(f.source, f.model), [f.evidence]);
    }
    const sec = el("section", { class: "job-section", "aria-labelledby": "h-says" },
      el("h2", { class: "t-h2", id: "h-says", text: "What the posting says" }));
    if (!hasFacts) {
      sec.append(el("p", { class: "muted", text: j.details_fetched
        ? "Nothing was recorded from the posting text."
        : "Not read yet. The description is fetched on the next check." }));
      return j.state === "open" || j.details_fetched ? sec : null;   // a closed job that was never read has nothing to say
    }
    if (!items.length) return null;
    const list = el("div", { class: "stack" });
    for (const it of items) {
      list.append(el("figure", { class: "says-item" },
        el("figcaption", { class: "says-item__head" },
          el("span", { class: "says-item__label", text: it.label }),
          el("span", { class: "says-item__value", text: it.value }),
          it.src ? el("span", { class: "says-item__src", text: it.src }) : null),
        ...it.quotes.map((q) => el("blockquote", { class: "quote", text: "“" + q + "”" }))));
    }
    sec.append(list);
    return sec;
  }

  // ------------------------------------------------------------------------------------------ locations

  function locationsSection(j) {
    const all = (j.all_locations && j.all_locations.length ? j.all_locations : j.locations) || [];
    const members = j.members || [];
    const sec = el("section", { class: "job-section", id: "job-locations", tabindex: "-1", "aria-labelledby": "h-locs" },
      el("h2", { class: "t-h2", id: "h-locs", text: "Locations" + (all.length ? " (" + all.length + ")" : "") }));
    if (j.location_status) {
      sec.append(el("p", { class: "t-meta muted", text: "Judged as: " + locationStatusName(j.location_status) }));
    }
    const ul = el("ul", { class: "loc-list" });
    const perPosting = members.length > 1 && members.some((m) => m.locations && m.locations.length);
    if (perPosting) {
      for (const m of members) {
        const text = (m.locations && m.locations.length) ? m.locations.join("; ") : "No location listed";
        ul.append(el("li", { class: "loc-item" },
          el("span", { class: "loc-item__text", text }),
          m.id === j.id ? chip("quiet", "This posting") : null,
          extLink(m.url, "Open this posting", { class: "loc-item__link", children: [icon("external", { size: 14 })] })));
      }
    } else if (all.length) {
      for (const l of all) ul.append(el("li", { class: "loc-item" }, el("span", { class: "loc-item__text", text: l })));
    } else {
      ul.append(el("li", { class: "loc-item" }, dash("No location listed"), el("span", { class: "muted-2", text: " No location listed" })));
    }
    sec.append(el("div", { class: "card card--flush" }, ul));
    if (members.length > 1) {
      sec.append(el("p", { class: "t-meta muted", text: "The company posted this job " + members.length + " times, once for each place. They are shown as one job." }));
    }
    return sec;
  }

  // ------------------------------------------------------------------------------------------ record

  function recordSection(j) {
    const kv = el("dl", { class: "kv job-record__kv" });
    const row = (k, v) => {
      if (v === null || v === undefined || v === "") return;
      kv.append(el("dt", { text: k }), el("dd", {}, v));
    };
    const source = atsName(j.company_ats_type) + (j.source_family && j.source_family !== j.company_ats_type ? " (" + j.source_family + ")" : "");
    row("Source system", source);
    row("Posting id at the source", el("span", { class: "mono", text: j.job_id }));
    row("Department", j.department || null);
    row("Role and phrase", j.role ? roleName(j.role) + (j.role_keyword ? " · “" + j.role_keyword + "”" : "") : null);
    row("Location judgement", j.location_status ? locationStatusName(j.location_status) : null);
    row("Posted", j.posted_at ? fmtPosted(j.posted_at) : "Not stated");
    row("First seen", when(j.first_seen_at));
    row("Last seen", when(j.last_seen_at));
    row("Page last re-checked", j.last_checked_at ? when(j.last_checked_at) : null);
    row("Closed", j.closed_at ? when(j.closed_at) : null);
    row("Details fetched", j.details_fetched ? "Yes" : "Not yet");
    row("AI reading", aiStateName(j.ai_state) + (j.ai_model ? " (" + j.ai_model + ")" : ""));
    row("Shown in the feed", j.shown ? "Yes" : "No" + ((j.hidden_reasons || []).length ? ": " + j.hidden_reasons.join("; ") : ""));
    row("Delayed source", j.company_is_delayed ? "Yes: this source lists jobs late" : null);
    row("Company groups", (j.company_groups || []).length ? j.company_groups.map(groupName).join(", ") : null);
    return el("details", { class: "job-record card" },
      el("summary", { class: "job-record__summary" },
        icon("chevron-down", { class: "job-record__chev" }),
        el("span", { class: "t-h2", text: "Record" }),
        el("span", { class: "muted-2 t-meta", text: "source, dates, AI reading" })),
      kv);
  }

  function keyHint() {
    const hint = el("p", { class: "job-keys t-small muted-2" });
    const k = (t) => el("kbd", { class: "kbd", text: t });
    hint.append(k("Esc"), " back");
    if (prevId || nextId) hint.append(" · ", k("←"), " ", k("→"), " previous and next");
    if (postingHref) hint.append(" · ", k("Enter"), " opens the posting");
    return hint;
  }

  // ------------------------------------------------------------------------------------------ states

  function notFound(message) {
    clear(page);
    page.append(navBar(), el("div", { class: "empty card" },
      icon("search", { size: 24 }),
      el("div", { class: "empty__title", text: "Job not found" }),
      el("p", { class: "empty__text", text: message || "This job is no longer open or no longer matches your filters." }),
      el("a", { class: "btn btn--primary", href: "/",
        onclick: (ev) => { if (plainClick(ev)) { ev.preventDefault(); goBack(); } } }, icon("arrow-left"), "Back to feed")));
  }

  function loadError(err, retry) {
    clear(page);
    page.append(navBar(), el("div", { class: "banner banner--problem", role: "alert" }, icon("alert"),
      el("span", { class: "grow", text: "Could not load this job. " + A.errorText(err) }),
      el("button", { type: "button", class: "btn btn--sm", onclick: retry }, icon("refresh"), "Try again")));
  }

  // ------------------------------------------------------------------------------------------ render

  function render(j, st) {
    const fr = factIndex(j);
    const f = j.facts || null;
    const hasFacts = !!f;
    postingHref = safeUrl(j.url);
    const reasons = j.hidden_reasons || [];
    const hiddenOnlyUsPersons = !j.shown && reasons.length > 0 && reasons.every((r) => r === "US persons only");

    A.setTitle(j.title + " · Jobs");
    shownJob = j;
    clear(page);
    const article = el("article", { class: "stack stack--loose job-article", "aria-labelledby": "job-title" });
    article.append(headBlock(j, f), ...banners(j, f, hiddenOnlyUsPersons), factCards(j, fr, hasFacts), whySection(j, st, hiddenOnlyUsPersons));
    const says = sayingsSection(j, fr, hasFacts);
    if (says) article.append(says);
    article.append(locationsSection(j), recordSection(j), keyHint());
    page.append(navBar(), article);
  }

  async function load(id) {
    clear(page);
    page.setAttribute("aria-busy", "true");
    page.append(navBar(), skeletonPage());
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
    try { await A.visit.init(); } catch (e) { /* the NEW chip is optional */ }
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
