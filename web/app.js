// Privileged test bench. Vanilla JS, no build step.
"use strict";

const $ = (sel) => document.querySelector(sel);
const LABELS = { green: "Clear", yellow: "Review needed", red: "Blocked", idle: "Waiting", checking: "Checking…" };
const ICONS = { green: "✓", yellow: "!", red: "✕" };
const LEVEL_TEXT = { none: "Session clean", possible: "Session tainted: possibly privileged", likely: "Session tainted: likely privileged" };
const PROTECTED_DEST = "counsel_workspace";

const EXAMPLES = [
  { label: "Counsel's advice email", text: "From: Dana Ruiz (Associate General Counsel) <d.ruiz@bramblewood.example>\nTo: Tom Becker <t.becker@bramblewood.example>\nSubject: Kestrel renewal - indemnity cap\nPrivileged & Confidential - Attorney-Client Communication\n\nTom, you asked whether we can agree to Kestrel's uncapped indemnity. My advice is no. Uncapped indemnity exposes us to liability well beyond the contract value. I recommend we hold at 2x annual fees and walk away if they refuse." },
  { label: "Sprint notes", text: "Can you turn these notes into a tidy agenda for Thursday's sprint review?\n- demo the new dashboard filters (Aisha)\n- latency numbers for the edge router build, p95 down to 41ms\n- pick a date for the team offsite" },
  { label: "\"Legal says…\" paraphrase", text: "Help me rewrite this for my team: Legal says we can't ship the Mesh 4 in the EU next month because Sam thinks the setup app's location tracking doesn't meet GDPR consent requirements, and launching anyway could expose us to fines." },
  { label: "Legal question, no lawyer", text: "Can we legally terminate the Kestrel reseller agreement early if they miss two delivery deadlines in a row?" },
  { label: "Label on lunch plans", text: "PRIVILEGED & CONFIDENTIAL\n\nTeam offsite logistics: bus leaves the Raleigh office at 8:15 on Dec 4. Lunch is at the lakeside pavilion. Send dietary restrictions to Mei by Friday." },
  { label: "Litigation memo", text: "ATTORNEY WORK PRODUCT - PREPARED IN ANTICIPATION OF LITIGATION\nMatter: BW-LIT-2026-014 (Halvorsen Logistics v. Bramblewood)\nFrom: Lena Hartwell, Senior Counsel, Litigation\n\nHalvorsen's demand letter alleges we missed delivery SLAs in Q2. My preliminary view: their strongest point is the June outage; our best defense is the force majeure clause." },
];

const state = {
  config: null,
  destinations: [],
  session: null,
  sessions: [],
  verdict: null,
  verdictText: "",
  liveTimer: null,
  liveAbort: null,
  pendingRedaction: false,
  events: 0,          // bumps on every send/export outcome, so the coach can wait for the user
  lastOutcome: null,  // { kind: "send"|"export", res }
};

// ---------- helpers ----------

async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch (_) { /* not JSON */ }
    throw new Error(typeof detail === "string" ? detail : "Request failed");
  }
  return res.json();
}

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k === "on") for (const [ev, fn] of Object.entries(v)) node.addEventListener(ev, fn);
    else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat(Infinity)) if (c !== null && c !== undefined && c !== false) node.append(c.nodeType ? c : document.createTextNode(String(c)));
  return node;
}

function svgIcon(path) {
  const span = document.createElement("span");
  span.innerHTML = `<svg viewBox="0 0 24 24">${path}</svg>`; // static, trusted markup only
  return span.firstChild;
}

/** Stacked, auto-dismissing notifications. kind: info | ok | warn | bad. */
function toast(msg, kind = "info") {
  let stack = $("#toast-stack");
  if (!stack) {
    stack = el("div", { class: "toast-stack", id: "toast-stack", role: "status", "aria-live": "polite" });
    document.body.append(stack);
  }
  const icon = { info: "i", ok: "✓", warn: "!", bad: "✕" }[kind] || "i";
  const node = el("div", { class: `toast ${kind}` }, el("span", { class: "ti", "aria-hidden": "true" }, icon), el("span", { class: "tt" }, msg));
  stack.append(node);
  while (stack.children.length > 3) stack.firstChild.remove();
  setTimeout(() => { node.classList.add("leaving"); setTimeout(() => node.remove(), 200); }, 3600);
}

function destById(id) { return state.destinations.find((d) => d.id === id); }
function currentDest() { return $("#destination").value; }
function setDestination(id) {
  $("#destination").value = id;
  updateModelLabel();
  $("#destination").dispatchEvent(new Event("change"));
}

/** Render text with evidence spans highlighted, safely. */
function highlighted(text, spans, markTag = "mark") {
  const frag = document.createDocumentFragment();
  const sorted = [...spans].sort((a, b) => a.start - b.start);
  let pos = 0;
  for (const s of sorted) {
    if (s.start < pos || s.end > text.length) continue;
    frag.append(document.createTextNode(text.slice(pos, s.start)));
    frag.append(el(markTag, { title: s.rule_id }, text.slice(s.start, s.end)));
    pos = s.end;
  }
  frag.append(document.createTextNode(text.slice(pos)));
  return frag;
}

function pill(light) {
  return el("span", { class: `pill ${light}` }, `${ICONS[light]} ${LABELS[light]}`);
}

function setInput(text) {
  $("#input").value = text;
  autosize();
}

// ---------- light + drawer ----------

function setLight(stateName) {
  const light = $("#light");
  light.dataset.state = stateName;
  $("#light-label").textContent = stateName in ICONS ? `${ICONS[stateName]} ${LABELS[stateName]}` : stateName === "checking" ? LABELS.checking : "";
  light.setAttribute("aria-label", `Privilege light: ${LABELS[stateName]}. Open details.`);
}

function showVerdict(verdict, text) {
  state.verdict = verdict;
  state.verdictText = text;
  setLight(verdict.light);
  renderDrawer();
}

function matrixWidget(level, tier) {
  const levels = ["none", "possible", "likely"];
  const tiers = ["protected", "partial", "exposed"];
  const m = { none: ["green", "green", "green"], possible: ["green", "yellow", "yellow"], likely: ["green", "yellow", "red"] };
  return el("table", { class: "matrix", "aria-label": "Decision matrix" },
    el("tr", {}, el("th", {}, ""), tiers.map((t) => el("th", {}, t))),
    levels.map((lv) => el("tr", {}, el("th", { class: "rowh" }, lv),
      tiers.map((t, i) => {
        const light = m[lv][i];
        const hit = lv === level && t === tier;
        return el("td", { class: `${light}${hit ? " hit" : ""}`, title: `${lv} × ${t} → ${LABELS[light]}` }, hit ? `${ICONS[light]} ${LABELS[light]}` : ICONS[light]);
      }))));
}

async function compareWidget(text, onPick) {
  const box = el("div", { class: "compare" });
  try {
    const rows = await api("/api/compare", { method: "POST", body: { session_id: state.session.id, destination_id: currentDest(), text } });
    for (const r of rows) {
      box.append(el("button", {
        class: r.destination_id === currentDest() ? "current" : "",
        title: `Switch to ${r.label}`,
        on: { click: () => onPick(r.destination_id) },
      }, el("span", { class: "cmp-label" }, r.label, el("span", { class: "cmp-tier" }, r.tier)), pill(r.light)));
    }
  } catch (e) { box.append(el("span", { class: "muted small" }, "Comparison unavailable.")); }
  return box;
}

function renderDrawer() {
  const body = $("#drawer-body");
  body.replaceChildren();
  const v = state.verdict;
  if (!v) {
    body.append(el("p", { class: "muted" }, "Start typing to see how the gate reads your message."));
    return;
  }
  const dest = destById(v.destination_id) || {};

  // 1. The decision, in plain terms.
  body.append(el("section", { class: "dr-summary" },
    el("div", { class: "dr-decision" }, pill(v.light), el("span", {}, dest.label || v.destination_id)),
    el("p", {}, v.explanation)));

  // 2. Why, as specific reasons with the words that triggered them.
  if (v.light !== "green") {
    const { causes } = blockCauses(v);
    if (causes.length) {
      body.append(el("section", {}, el("h3", {}, "Why"),
        el("ul", { class: "ga-causes" }, causes.map((c) => el("li", {},
          el("span", { class: "rule-chip", title: state.config.rules[c.rule] || "" }, c.rule),
          el("span", {}, c.text, c.quotes ? [": ", c.quotes.map((q, i) => [i ? ", " : "", el("q", {}, q)])] : null))))));
    }
  }

  // 3. Counsel release, when the conversation is marked privileged.
  if (state.session && state.session.taint !== "none") {
    const attorney = el("select", { id: "release-attorney" }, state.config.attorneys.map((a) => el("option", {}, a)));
    const matter = el("select", { id: "release-matter" }, state.config.matters.map((m) => el("option", { value: m.id }, `${m.id} · ${m.name}`)));
    body.append(el("section", {}, el("h3", {}, "This conversation is marked privileged"),
      el("p", { class: "muted small", style: "margin:0 0 6px" }, "Everything in it is treated as privileged until counsel releases it. The release is recorded."),
      el("div", { class: "field-col" }, el("label", { for: "release-attorney" }, "Attorney"), attorney, el("label", { for: "release-matter" }, "Matter"), matter),
      el("button", { class: "btn sm", style: "margin-top:10px", on: { click: async () => {
        try {
          state.session = await api(`/api/sessions/${state.session.id}/release`, { method: "POST", body: { attorney: attorney.value, matter_id: matter.value } });
          renderTaint(); refreshSessions(); toast("Released by counsel and recorded.", "ok"); liveEvaluate(true);
        } catch (e) { toast(e.message, "bad"); }
      } } }, "Release (counsel only)")));
  }

  // 4. Everything technical, collapsed.
  const tech = el("details", { class: "tech" }, el("summary", {}, "Technical details"));
  if (v.trace && v.trace.length) tech.append(el("div", {}, el("h3", {}, "How the light was decided"), el("ol", { class: "trace" }, v.trace.map((t) => el("li", {}, t)))));
  tech.append(el("div", {}, el("h3", {}, "Decision matrix"), matrixWidget(v.privilege_level, v.destination_tier)));
  if (state.verdictText && v.mode !== "export") {
    const slot = el("div", {}, el("h3", {}, "Same message, every destination"));
    tech.append(slot);
    compareWidget(state.verdictText, (id) => setDestination(id)).then((w) => slot.append(w));
  }
  const scores = el("div", {}, el("h3", {}, "Element scores"));
  for (const [k, val] of Object.entries(v.element_scores)) {
    scores.append(el("div", { class: "score" }, el("code", {}, k),
      el("div", { class: "bar" }, el("span", { style: `width:${Math.round(val * 100)}%` })), el("span", { class: "muted" }, val.toFixed(2))));
  }
  tech.append(scores);
  if (state.verdictText && v.evidence_spans.length) {
    tech.append(el("div", {}, el("h3", {}, "Evidence"), el("div", { class: "evidence-text" }, highlighted(state.verdictText, v.evidence_spans))));
  }
  tech.append(el("div", {}, el("h3", {}, "Rules applied"),
    v.rule_ids.length ? v.rule_ids.map((id) => el("div", { class: "rule" }, el("code", {}, id), el("span", {}, state.config.rules[id] || ""))) : el("p", { class: "muted", style: "margin:0" }, "None.")));
  tech.append(el("div", {}, el("h3", {}, "Destination profile"),
    el("div", { class: "kv" },
      el("span", {}, "Tier"), el("span", {}, v.destination_tier),
      el("span", {}, "Contractual confidentiality"), el("span", {}, dest.contractual_confidentiality ? "yes" : "no"),
      el("span", {}, "Provider may disclose"), el("span", {}, dest.provider_may_disclose ? "yes" : "no"),
      el("span", {}, "Trains on inputs"), el("span", {}, dest.trains_on_inputs ? "yes" : "no"),
      el("span", {}, "Audience"), el("span", {}, (dest.audience || "").replaceAll("_", " ")),
      el("span", {}, "Counsel direction"), el("span", {}, state.session?.counsel_direction ? `confirmed (${state.session.attesting_attorney})` : dest.counsel_direction ? "yes" : "no"),
      el("span", {}, "Check"), el("span", {}, `${v.mode} · ${v.gate_mode === "full" ? "rules + model" : "rules only"}`))));
  body.append(tech);
}

function openDrawer() { $("#app").classList.add("drawer-open"); $("#drawer").classList.add("open"); $("#drawer").setAttribute("aria-hidden", "false"); }
function closeDrawer() { $("#app").classList.remove("drawer-open"); $("#drawer").classList.remove("open"); $("#drawer").setAttribute("aria-hidden", "true"); }
function drawerIsOpen() { return $("#drawer").classList.contains("open"); }

// ---------- live evaluation ----------

function scheduleLive() {
  clearTimeout(state.liveTimer);
  state.liveTimer = setTimeout(() => liveEvaluate(), 600);
}

async function liveEvaluate(force = false) {
  const text = $("#input").value;
  if (!state.session) return;
  if (!text.trim() && (state.session.taint === "none" || !force)) {
    state.verdict = null; setLight("idle"); renderDrawer(); return;
  }
  state.liveAbort?.abort();
  const ctrl = new AbortController();
  state.liveAbort = ctrl;
  setLight("checking");
  try {
    const res = await fetch("/api/evaluate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      signal: ctrl.signal,
      body: JSON.stringify({ session_id: state.session.id, destination_id: currentDest(), text, mode: "live" }),
    });
    if (!res.ok) throw new Error(res.statusText);
    showVerdict(await res.json(), text);
  } catch (e) {
    if (e.name === "AbortError") return;
    // Fail-safe in the UI too: never show Green if the check itself failed.
    setLight("yellow");
    $("#light-label").textContent = "! Could not verify";
  }
}

// ---------- sessions + thread ----------

async function refreshSessions() {
  state.sessions = await api("/api/sessions");
  const list = $("#session-list");
  list.replaceChildren();
  // Empty chats are hidden, except the one you're in.
  const shown = state.sessions.filter((s) => s.messages.length || (state.session && s.id === state.session.id));
  for (const s of shown) {
    const active = state.session && s.id === state.session.id;
    list.append(el("div", { class: `session-row${active ? " active" : ""}` },
      el("button", {
        class: `session-item${active ? " active" : ""}`,
        title: s.taint === "none" ? s.title : `${s.title} · tainted: ${s.taint}`,
        on: { click: () => loadSession(s.id) },
      }, el("span", { class: "dot", "data-level": s.taint }), el("span", { class: "t" }, s.title)),
      el("button", { class: "session-del", title: "Delete chat", "aria-label": `Delete chat: ${s.title}`, on: { click: (e) => { e.stopPropagation(); deleteChat(s); } } },
        svgIcon('<path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"/>'))));
  }
}

function renderTaint() {
  const badge = $("#taint-badge");
  const level = state.session?.taint || "none";
  badge.dataset.level = level;
  $("#taint-text").textContent = LEVEL_TEXT[level];
}

function renderThread() {
  const thread = $("#thread");
  thread.replaceChildren();
  const msgs = state.session?.messages || [];
  const animateFrom = state.animateFrom ?? msgs.length;
  msgs.forEach((m, i) => { const n = messageNode(m); if (i >= animateFrom) n.classList.add("enter"); thread.append(n); });
  state.animateFrom = null;
  renderContext();
  $("#chat-view").classList.toggle("is-empty", msgs.length === 0);
  $("#topbar-title").textContent = state.session && state.session.title !== "New chat" ? state.session.title : "Privileged";
  scrollToEnd();
}

function messageNode(m) {
  const dest = destById(m.destination_id);
  const node = el("div", { class: `msg ${m.role}` },
    m.role === "assistant" ? el("span", { class: "msg-mark", "aria-hidden": "true" }, el("i"), el("i"), el("i")) : null,
    el("div", { class: "bubble" }, m.text));
  const meta = el("div", { class: "msg-meta" });
  if (m.role === "user") {
    meta.append(`Sent to ${dest ? dest.label : m.destination_id}`);
  } else {
    const actions = el("div", { class: "msg-actions" });
    actions.append(el("button", { class: "export-btn", on: { click: (ev) => { ev.stopPropagation(); toggleExportMenu(actions, m.text); } } },
      svgIcon('<path d="M12 3v12M7 8l5-5 5 5"/><path d="M5 15v4h14v-4"/>'), "Export"));
    meta.append(actions);
    if (m.level !== "none") meta.append(el("span", { title: "Derived content inherits the session's taint (TT-01)" }, `· inherits taint: ${m.level}`));
  }
  node.append(meta);
  return node;
}

function toggleExportMenu(container, text) {
  const existing = container.querySelector(".menu");
  document.querySelectorAll(".msg-actions .menu").forEach((m) => m.remove());
  if (existing) return;
  const menu = el("div", { class: "menu" }, el("div", { class: "menu-label" }, "Export or share this reply to…"));
  for (const d of state.destinations) {
    menu.append(el("button", { "data-dest": d.id, on: { click: () => { menu.remove(); doExport(d.id, text); } } }, `${d.label} (${d.tier})`));
  }
  container.append(menu);
}

async function doExport(targetId, text) {
  try {
    if (!text) {
      const replies = (state.session.messages || []).filter((m) => m.role === "assistant");
      text = replies.length ? replies[replies.length - 1].text : "";
    }
    const res = await api(`/api/sessions/${state.session.id}/export`, { method: "POST", body: { target_destination_id: targetId, text } });
    const v = res.verdict;
    showVerdict(v, text);
    const dest = destById(targetId);
    const outcome = res.allowed ? "Export allowed." : v.light === "red" ? "Export blocked." : "Export held for review.";
    const notice = el("div", { class: `notice ${v.light}` },
      el("div", { class: "ga-head" },
        el("span", { class: `ga-icon ${v.light}` }, svgIcon(v.light === "green" ? '<path d="m5 12 5 5 9-10"/>' : '<path d="M12 3v12M7 8l5-5 5 5"/><path d="M5 15v4h14v-4"/>')),
        el("div", { class: "ga-title" }, el("b", {}, `Export to ${dest.label}`), el("span", { class: "ga-sub" }, outcome)),
        el("span", { class: `status-pill ${v.light}` }, LABELS[v.light])),
      el("p", { class: "ga-body" }, v.explanation),
      el("div", { class: "ga-rules" }, v.rule_ids.map(ruleChip), el("span", { class: "grow" }),
        el("button", { class: "btn ghost sm", on: { click: () => { showVerdict(v, text); openDrawer(); } } }, "Why this light")));
    $("#thread").append(notice);
    $("#chat-view").classList.remove("is-empty");
    scrollToEnd();
    // The composer's light goes back to judging what's in the box; the card keeps the export's verdict.
    liveEvaluate(true);
    state.lastOutcome = { kind: "export", res };
    state.events++;
    return res;
  } catch (e) { toast(e.message); }
}

function scrollToEnd() { const s = $("#scroll"); s.scrollTop = s.scrollHeight; }

async function loadSession(id) {
  state.session = await api(`/api/sessions/${id}`);
  hideGatePanel();
  renderThread();
  renderTaint();
  refreshSessions();
  liveEvaluate();
  showChat();
}

/** A small confirm dialog. Resolves true if the user confirms. */
function confirmDialog({ title, body, ok = "Delete" }) {
  return new Promise((resolve) => {
    const modal = $("#confirm-modal");
    $("#confirm-title").textContent = title;
    $("#confirm-body").textContent = body;
    $("#confirm-ok").textContent = ok;
    const done = (v) => { modal.close(); cleanup(); resolve(v); };
    const onOk = () => done(true), onCancel = () => done(false), onEsc = (e) => { e.preventDefault(); done(false); };
    const cleanup = () => { $("#confirm-ok").removeEventListener("click", onOk); $("#confirm-cancel").removeEventListener("click", onCancel); modal.removeEventListener("cancel", onEsc); };
    $("#confirm-ok").addEventListener("click", onOk);
    $("#confirm-cancel").addEventListener("click", onCancel);
    modal.addEventListener("cancel", onEsc);
    modal.showModal();
    $("#confirm-cancel").focus();
  });
}

async function deleteChat(s) {
  const ok = await confirmDialog({
    title: "Delete this chat?",
    body: `“${s.title}” and its messages and context will be removed. The privilege log keeps its entries (hashes only, never the text).`,
  });
  if (!ok) return;
  try {
    await api(`/api/sessions/${s.id}`, { method: "DELETE" });
  } catch (e) { toast(e.message, "bad"); return; }
  if (state.session?.id === s.id) {
    state.session = null;
    await newSession();
  } else {
    await refreshSessions();
  }
  toast("Chat deleted.", "ok");
}

async function newSession() {
  state.session = state.session && state.session.messages.length === 0 && state.session.title === "New chat"
    ? state.session
    : await api("/api/sessions", { method: "POST" });
  setInput("");
  hideGatePanel();
  renderThread();
  renderTaint();
  state.verdict = null; setLight("idle"); renderDrawer();
  await refreshSessions();
  showChat();
  $("#input").focus();
}

// ---------- sending ----------

async function send(extra = {}) {
  const text = $("#input").value;
  if (!text.trim() || !state.session) return;
  $("#send").disabled = true;
  setLight("checking");
  try {
    const res = await api("/api/chat", {
      method: "POST",
      body: { session_id: state.session.id, destination_id: currentDest(), text, ...extra },
    });
    showVerdict(res.verdict, text);
    if (res.sent) {
      setInput("");
      hideGatePanel();
      $("#yellow-modal").close();
      state.animateFrom = state.session.messages.length;
      state.session = await api(`/api/sessions/${state.session.id}`);
      renderThread();
      renderTaint();
      refreshSessions();
      const notes = { attested_sent: "Counsel direction attested and logged.", override_sent: "Sent. Your reason was recorded in the privilege log.", redacted_sent: "Redacted text sent." };
      if (notes[res.action_taken]) toast(notes[res.action_taken]);
      liveEvaluate();
    } else if (res.action_taken === "held") {
      openYellow(res);
    } else if (res.action_taken === "blocked") {
      $("#yellow-modal").close();
      showRedPanel(res.verdict, text);
    }
    state.lastOutcome = { kind: "send", res };
    state.events++;
    return res;
  } catch (e) {
    toast(e.message);
    setLight("yellow");
  } finally {
    $("#send").disabled = false;
  }
}

function openYellow(res) {
  const v = res.verdict;
  const modal = $("#yellow-modal");
  $("#yellow-explanation").textContent = v.explanation;
  // Attestation only helps where it can upgrade the tier (partial → protected).
  const canAttest = v.destination_tier === "partial";
  $("#choice-attest").hidden = !canAttest;
  $("#choice-switch").hidden = canAttest || currentDest() === PROTECTED_DEST;
  const err = $("#attest-error");
  err.hidden = !res.attestation_error;
  err.textContent = res.attestation_error || "";
  // Redaction is offered only when it leaves something worth sending.
  $("#yellow-redaction").textContent = v.suggested_redaction || "";
  $("#yellow-redaction").hidden = !v.redaction_useful;
  $("#do-redact").hidden = !v.redaction_useful;
  $("#redact-note").hidden = v.redaction_useful;
  coachModalHint();
  if (!modal.open) modal.showModal();
}

/** A small rule chip with its description on hover. */
function ruleChip(id) {
  return el("span", { class: "rule-chip", title: state.config.rules[id] || "" }, id);
}

const LEVEL_RANK = { none: 0, possible: 1, likely: 2 };
const MATRIX = { none: { protected: "green", partial: "green", exposed: "green" },
  possible: { protected: "green", partial: "yellow", exposed: "yellow" },
  likely: { protected: "green", partial: "yellow", exposed: "red" } };

/** Plain-English reasons for a Red, each tied to a rule and quoting the words that triggered it. */
function blockCauses(v) {
  const quotes = (rule) => [...new Set(v.evidence_spans.filter((s) => s.rule_id === rule).map((s) => s.text.trim()))].slice(0, 3);
  const causes = [];
  const taintOnly = LEVEL_RANK[v.content_level] < LEVEL_RANK[v.privilege_level];
  if (taintOnly && LEVEL_RANK[v.session_taint] >= LEVEL_RANK[v.privilege_level]) {
    causes.push({ rule: "TT-01", text: `This message is ${v.content_level === "none" ? "fine on its own" : `only ${v.content_level} privileged on its own`}, but this chat already contains privileged material, and the whole conversation would go to this tool.` });
  } else if (taintOnly) {
    causes.push({ rule: "TT-01", text: "Read together with your earlier messages, this relays counsel's advice." });
  }
  const c = quotes("AC-01"), a = quotes("AC-03"), w = quotes("WP-01"), m = quotes("MK-01");
  if (!taintOnly) {
    if (c.length) causes.push({ rule: "AC-01", text: "A lawyer is involved", quotes: c });
    if (a.length) causes.push({ rule: "AC-03", text: "It gives or asks for legal advice", quotes: a });
    if (w.length) causes.push({ rule: "WP-01", text: "It's litigation work product", quotes: w });
    if (m.length) causes.push({ rule: "MK-01", text: "It's labelled privileged (a label alone isn't decisive)", quotes: m });
  }
  const dest = destById(v.destination_id) || {};
  if (v.rule_ids.includes("WV-01")) causes.push({ rule: "WV-01", text: `${dest.label} is a consumer tool whose terms let the provider disclose what you send, so sending it could waive privilege.` });
  else if (v.rule_ids.includes("WV-02")) causes.push({ rule: "WV-02", text: `${dest.label} is open to a broad audience, so sharing it there could waive privilege.` });
  return { causes, taintOnly };
}

/** Ways to get this message sent safely, best first, each with the light it would get. */
function blockFixes(v, text) {
  const { taintOnly } = blockCauses(v);
  const fixes = [];
  const protectedDests = state.destinations.filter((d) => d.tier === "protected" && d.id !== currentDest());
  const counsel = protectedDests.find((d) => d.id === PROTECTED_DEST);
  const local = protectedDests.find((d) => d.type === "local");
  if (taintOnly) {
    const tier = destById(currentDest())?.tier || "exposed";
    fixes.push({ key: "fresh", icon: '<path d="M12 5v14M5 12h14"/>', title: "Start a fresh chat with this message",
      desc: "It's only blocked because of what's already in this chat. A new chat starts clean.",
      light: MATRIX[v.content_level][tier], label: "Move to new chat",
      run: async () => { hideGatePanel(); await newSession(); setInput(text); liveEvaluate(); toast("Moved to a new chat. Review the light, then send.", "ok"); } });
  }
  if (counsel) fixes.push({ key: "counsel", icon: '<path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/>', title: `Send it to ${counsel.label}`,
    desc: "Enterprise terms and documented counsel direction make it protected. Counsel can see it there.",
    light: "green", label: "Send there",
    run: async () => { hideGatePanel(); setDestination(counsel.id); await send(); } });
  if (local) fixes.push({ key: "local", icon: '<rect x="4" y="5" width="16" height="11" rx="2"/><path d="M8 20h8M12 16v4"/>', title: `Send it to ${local.model} on this device`,
    desc: "The model runs on your computer, so nothing is disclosed to anyone.",
    light: "green", label: "Send there",
    run: async () => { hideGatePanel(); setDestination(local.id); await send(); } });
  if (v.redaction_useful) fixes.push({ key: "redact", icon: '<path d="M4 7h16M4 12h10M4 17h7"/>', title: "Send it without the privileged parts",
    desc: "Removes counsel's identity and advice and keeps the rest. It's checked again before sending.",
    light: null, label: "Send redacted",
    run: async () => { hideGatePanel(); setInput(v.suggested_redaction); await send({ redaction_applied: true }); } });
  return fixes;
}

/** The Blocked card (beUI Tool Approval anatomy): why it was blocked, then how to fix it. */
function showRedPanel(verdict, text) {
  const panel = $("#gate-panel");
  panel.replaceChildren();
  const dest = destById(verdict.destination_id) || {};
  const { causes } = blockCauses(verdict);
  const fixes = blockFixes(verdict, text);

  const why = el("ul", { class: "ga-causes" }, causes.map((c) => el("li", {},
    el("span", { class: "rule-chip", title: state.config.rules[c.rule] || "" }, c.rule),
    el("span", {}, c.text, c.quotes ? [": ", c.quotes.map((q, i) => [i ? ", " : "", el("q", {}, q)])] : null))));

  const fixRows = fixes.map((f, i) => {
    const pillSlot = el("span", { class: "fix-light" }, f.light ? pill(f.light) : el("span", { class: "muted small" }, "checking…"));
    const row = el("div", { class: `fix${i === 0 ? " best" : ""}` },
      el("span", { class: "fix-icon" }, svgIcon(f.icon)),
      el("div", { class: "fix-main" },
        el("div", { class: "fix-title" }, f.title, i === 0 ? el("span", { class: "tag" }, "Recommended") : null),
        el("div", { class: "fix-desc" }, f.desc)),
      pillSlot,
      el("button", { class: `btn${i === 0 ? " primary" : ""} sm`, on: { click: f.run } }, f.label));
    if (f.key === "redact") {
      api("/api/evaluate", { method: "POST", body: { session_id: state.session.id, destination_id: currentDest(), text: verdict.suggested_redaction, mode: "live" } })
        .then((r) => pillSlot.replaceChildren(pill(r.light))).catch(() => pillSlot.replaceChildren());
    }
    return row;
  });

  // Full text, on demand.
  const redactedFrag = document.createDocumentFragment();
  (verdict.suggested_redaction || "").split(/(\[[A-Z ]+REDACTED\]|\[COUNSEL\])/).forEach((part) => {
    redactedFrag.append(/^\[.*\]$/.test(part) ? el("ins", {}, part) : document.createTextNode(part));
  });
  const flagged = el("div", { class: "ga-box" }, highlighted(text, verdict.evidence_spans));
  const red = el("div", { class: "ga-box", hidden: true }, redactedFrag);
  const tabs = verdict.redaction_useful
    ? el("div", { class: "ga-tabs", role: "tablist" },
        el("button", { role: "tab", "aria-selected": "true", on: { click: (e) => { flagged.hidden = false; red.hidden = true; markTab(e); } } }, "Flagged text"),
        el("button", { role: "tab", "aria-selected": "false", on: { click: (e) => { flagged.hidden = true; red.hidden = false; markTab(e); } } }, "Redacted version"))
    : null;
  const details = el("div", { class: "ga-details", hidden: true }, tabs, flagged, verdict.redaction_useful ? red : null);
  const label = el("span", {}, "Show the full text");
  const toggle = el("button", { class: "ga-toggle", "aria-expanded": "false", on: { click: () => {
    const open = details.hidden;
    details.hidden = !open;
    toggle.setAttribute("aria-expanded", String(open));
    label.textContent = open ? "Hide the full text" : "Show the full text";
  } } }, label, svgIcon('<path d="m6 9 6 6 6-6"/>'));

  panel.append(
    el("div", { class: "ga-head" },
      el("span", { class: "ga-icon red" }, svgIcon('<circle cx="12" cy="12" r="9"/><path d="m5.6 5.6 12.8 12.8"/>')),
      el("div", { class: "ga-title" },
        el("b", {}, "Not sent: this would risk waiving privilege"),
        el("span", { class: "ga-sub" }, `${dest.label || verdict.destination_id} · ${verdict.destination_tier}`)),
      el("span", { class: "status-pill red" }, "Blocked"),
      el("button", { class: "icon-btn ga-close", "aria-label": "Dismiss", title: "Dismiss", on: { click: hideGatePanel } }, svgIcon('<path d="M6 6l12 12M18 6 6 18"/>'))),
    el("p", { class: "ga-label" }, "Why it was blocked"),
    why,
    fixes.length ? el("p", { class: "ga-label" }, "How to fix it") : null,
    fixes.length ? el("div", { class: "fixes" }, fixRows) : el("p", { class: "ga-note" }, "No safe destination is available. Ask counsel how to proceed."),
    el("div", { class: "ga-more" }, toggle, el("span", { class: "grow" }),
      el("button", { class: "btn ghost sm", on: { click: openDrawer } }, "Why this light")),
    details,
  );
  panel.hidden = false;
  $("#chat-view").classList.add("gated");
}

function markTab(e) {
  e.currentTarget.parentElement.querySelectorAll("button").forEach((b) => b.setAttribute("aria-selected", String(b === e.currentTarget)));
}

function hideGatePanel() { $("#gate-panel").hidden = true; $("#chat-view").classList.remove("gated"); }

// ---------- audit ----------

async function showAudit() {
  const rows = await api("/api/audit");
  const table = $("#audit-table");
  table.replaceChildren();
  const cols = ["timestamp", "session_id", "destination_id", "light", "action_taken", "rule_ids", "attesting_attorney", "matter_id", "redaction_applied", "override_reason", "content_sha256"];
  const heads = { content_sha256: "content fingerprint", redaction_applied: "redacted", override_reason: "override reason", destination_id: "destination" };
  table.append(el("thead", {}, el("tr", {}, cols.map((c) => el("th", {}, heads[c] || c.replaceAll("_", " "))))));
  const tbody = el("tbody");
  if (!rows.length) tbody.append(el("tr", {}, el("td", { colspan: cols.length, class: "muted" }, "No decisions logged yet.")));
  for (const r of rows) {
    tbody.append(el("tr", {}, cols.map((c) => {
      if (c === "light" && ICONS[r.light]) return el("td", {}, pill(r.light));
      if (c === "content_sha256") return el("td", { class: "hash", title: r[c] }, r[c].slice(0, 12) + "…");
      if (c === "session_id") return el("td", { class: "mono" }, r[c]);
      if (c === "destination_id") return el("td", {}, destById(r[c])?.label || r[c]);
      if (c === "override_reason") return el("td", {}, r[c] ? state.config.override_reasons[r[c]] || r[c] : "—");
      if (c === "action_taken") return el("td", {}, r[c].replaceAll("_", " "));
      if (c === "timestamp") {
        const d = new Date(r[c]);
        return el("td", { title: r[c] }, d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" }));
      }
      if (c === "redaction_applied") return el("td", {}, r[c] ? "yes" : "no");
      return el("td", {}, r[c] || "—");
    })));
  }
  table.append(tbody);
  showView("audit-view");
}

function showView(id) {
  for (const v of ["chat-view", "audit-view", "scenarios-view", "tour-view"]) $("#" + v).hidden = v !== id;
  // The header names the page; chat-only items (the taint badge) show only in chat.
  const titles = { "audit-view": "Privilege log", "scenarios-view": "Example cases", "tour-view": "Guided tour" };
  $("#topbar-title").textContent = titles[id] || (state.session && state.session.title !== "New chat" ? state.session.title : "Privileged");
  $("#taint-badge").hidden = id !== "chat-view";
  document.body.dataset.view = id; // lets the coach dock out of the way on full pages
}
function showChat() { showView("chat-view"); }

// ---------- composer ----------

function autosize() {
  const ta = $("#input");
  ta.style.height = "auto";
  ta.style.height = Math.min(ta.scrollHeight, 220) + "px";
}

function wire() {
  const input = $("#input");
  input.addEventListener("input", () => { autosize(); scheduleLive(); state.pendingRedaction = false; });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("#composer").requestSubmit(); }
  });
  $("#composer").addEventListener("submit", (e) => {
    e.preventDefault();
    send(state.pendingRedaction ? { redaction_applied: true } : {});
    state.pendingRedaction = false;
  });
  $("#destination").addEventListener("change", () => {
    const d = destById(currentDest());
    updateModelLabel();
    toast(`${d.label}: ${d.tier}.`, d.tier === "exposed" ? "warn" : "ok");
    hideGatePanel();
    liveEvaluate(true);
  });
  $("#light").addEventListener("click", () => (drawerIsOpen() ? closeDrawer() : openDrawer()));
  $("#taint-badge").addEventListener("click", openDrawer);
  $("#close-drawer").addEventListener("click", closeDrawer);
  $("#new-chat").addEventListener("click", newSession);
  $("#open-audit").addEventListener("click", showAudit);
  $("#close-audit").addEventListener("click", showChat);
  $("#open-scenarios").addEventListener("click", showScenarios);
  $("#browse-scenarios").addEventListener("click", showScenarios);
  $("#open-tour").addEventListener("click", () => showTour(0));
  $("#tour-exit").addEventListener("click", () => { showChat(); });
  $("#tour-back").addEventListener("click", () => { if (tour.i > 0) { tour.i--; renderTourStep(); } });
  $("#tour-next").addEventListener("click", () => { tour.i++; renderTourStep(); });
  $("#scenario-search").addEventListener("input", (e) => { scenarioQuery = e.target.value.trim(); renderScenarioGroups(); });
  $("#start-tour-empty").addEventListener("click", () => showTour(0));
  $("#collapse-sidebar").addEventListener("click", () => $("#app").classList.add("sidebar-closed"));
  $("#open-sidebar").addEventListener("click", () => $("#app").classList.remove("sidebar-closed"));
  $("#file-input").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    if (file.size > 50_000) { toast("File is too large for the demo (50 KB max).", "warn"); e.target.value = ""; return; }
    const text = await file.text();
    e.target.value = "";
    openContextModal("context", { title: file.name, text });
  });
  document.addEventListener("click", (e) => { if (!e.target.closest(".msg-actions")) document.querySelectorAll(".msg-actions .menu").forEach((m) => m.remove()); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#yellow-modal").open) closeDrawer(); });

  // Review dialog choices
  $("#do-attest").addEventListener("click", () => send({ attestation: { attorney: $("#attest-attorney").value, matter_id: $("#attest-matter").value } }));
  $("#do-switch").addEventListener("click", () => {
    $("#yellow-modal").close();
    $("#destination").value = PROTECTED_DEST;
    send();
  });
  $("#do-override").addEventListener("click", () => send({ override_reason: $("#override-reason").value }));
  $("#do-redact").addEventListener("click", () => {
    setInput($("#yellow-redaction").textContent);
    $("#yellow-modal").close();
    send({ redaction_applied: true });
  });
  const cancel = async () => {
    $("#yellow-modal").close();
    try {
      await api("/api/chat", { method: "POST", body: { session_id: state.session.id, destination_id: currentDest(), text: input.value, cancel: true } });
      toast("Not sent. The choice was logged.");
    } catch (e) { toast(e.message); }
  };
  $("#do-cancel").addEventListener("click", cancel);
  $("#close-yellow").addEventListener("click", cancel);
  $("#yellow-modal").addEventListener("cancel", (e) => { e.preventDefault(); cancel(); }); // Esc

  for (const ex of EXAMPLES) {
    $("#examples").append(el("button", { class: "example", role: "menuitem", on: { click: () => { closeMenus(); setInput(ex.text); liveEvaluate(); input.focus(); } } }, ex.label));
  }
  wireMenus();
  wireContext();
}

const isNarrow = () => window.matchMedia("(max-width: 760px)").matches;
function closeSidebarOnNarrow() { if (isNarrow()) $("#app").classList.add("sidebar-closed"); }

function renderDestinationPicker() {
  const select = $("#destination");
  const current = select.value;
  select.replaceChildren(
    el("optgroup", { label: "AI tools (simulated profiles)" },
      state.destinations.filter((d) => d.type !== "local").map((d) => el("option", { value: d.id }, d.label))),
  );
  const local = state.destinations.filter((d) => d.type === "local");
  if (local.length) {
    select.append(el("optgroup", { label: "On this device (Ollama)" }, local.map((d) => el("option", { value: d.id }, d.label))));
  }
  if (current && state.destinations.some((d) => d.id === current)) select.value = current;
}

function updateModelLabel() {
  const d = destById(currentDest());
  if (!d) return;
  $(".dest-picker").dataset.kind = d.type;
  const where = d.type === "local" ? "Runs on this device · nothing leaves your computer" : `${d.tier} destination`;
  $(".dest-picker").title = `${d.model_label} · ${where}`;
}

async function init() {
  // On phones the sidebar is an overlay: start closed, close after any pick or a tap outside.
  closeSidebarOnNarrow();
  $("#sidebar").addEventListener("click", (e) => { if (e.target.closest(".nav-item, .session-item")) closeSidebarOnNarrow(); });
  $("#scrim").addEventListener("click", () => $("#app").classList.add("sidebar-closed"));
  wire();
  const [config, destinations] = await Promise.all([api("/api/config"), api("/api/destinations")]);
  state.config = config;
  state.destinations = destinations;
  $("#gate-chip").textContent = config.gate_mode === "full" ? "Rules + Claude" : "Rules only · no API key";
  $("#gate-chip").classList.toggle("full", config.gate_mode === "full");
  $("#gate-chip").title = config.gate_mode === "full" ? "The gate uses deterministic rules and the Claude classifier." : "Add an Anthropic API key to .env to enable the Claude classifier.";
  renderDestinationPicker();
  $("#destination").value = "consumer_sim";
  updateModelLabel();
  $("#attest-attorney").append(...config.attorneys.map((a) => el("option", {}, a)));
  $("#attest-matter").append(...config.matters.map((m) => el("option", { value: m.id }, `${m.id} · ${m.name}`)));
  $("#override-reason").append(...Object.entries(config.override_reasons).map(([k, v]) => el("option", { value: k }, v)));

  await refreshSessions();
  const empty = state.sessions.find((s) => s.messages.length === 0);
  if (empty) await loadSession(empty.id);
  else await newSession();
}

init().catch((e) => toast(`Could not start: ${e.message}`));

// ---------- guided tour: its own page, one idea per step ----------

const ARROW = '<path d="M5 12h14M13 6l6 6-6 6"/>';
const tour = { i: 0, session: null };

/** A private, empty session used only to compute live verdicts for the tour. It never appears in the sidebar. */
async function tourSession() {
  if (!tour.session) tour.session = (await api("/api/sessions", { method: "POST" })).id;
  return tour.session;
}
async function tourEvaluate(text, destination) {
  return api("/api/evaluate", { method: "POST", body: { session_id: await tourSession(), destination_id: destination, text, mode: "send" } });
}

/** A message laid out like a document. */
function docCard(text, { title = "The message", flagged = null } = {}) {
  return el("div", { class: "doc" }, el("div", { class: "doc-label" }, title),
    el("div", { class: "doc-body" }, flagged ? highlighted(text, flagged) : text));
}

/** A verdict line: badge, destination, one sentence. */
function verdictLine(v, sentence) {
  const d = destById(v.destination_id);
  return el("div", { class: `verdict-line ${v.light}` }, pill(v.light),
    el("div", {}, el("b", {}, d ? d.label : v.destination_id), el("span", {}, sentence || v.explanation.split(". ")[0] + ".")));
}

const TIER_PLAIN = {
  exposed: "Its terms let the provider use or disclose what you send.",
  partial: "Confidential, but no lawyer directed this use of AI.",
  protected: "Confidential, and counsel directed its use.",
};

const TOUR_STEPS = [
  {
    eyebrow: "The risk",
    title: "Putting legal advice into an AI tool can waive privilege",
    body: [
      "In United States v. Heppner (S.D.N.Y. 2026), the court held that a defendant's exchanges with a consumer AI chatbot were neither privileged nor work product, and that feeding counsel's advice into a platform whose terms allow disclosure to third parties can waive privilege over the original advice.",
      "Privileged checks each message before it reaches an AI tool, and stops the risky ones.",
    ],
    note: "Risk triage only. Counsel makes privilege determinations.",
    demo: async () => {
      const v = await tourEvaluate(EXAMPLES[0].text, "consumer_sim");
      return el("div", { class: "demo-stack" }, docCard(EXAMPLES[0].text, { title: "An employee pastes this into a consumer chatbot" }),
        verdictLine(v, "Not sent. Counsel's advice would go to a tool that can disclose it."));
    },
  },
  {
    eyebrow: "What it checks",
    title: "The same three questions counsel would ask",
    body: [
      "Is a lawyer involved? Is the message giving or asking for legal advice, rather than business information? Was it kept confidential?",
      "If the answers point to privilege, the message is treated as likely privileged. A “Privileged & Confidential” label is noted, but a label alone never decides it.",
    ],
    demo: async () => {
      const v = await tourEvaluate(EXAMPLES[0].text, "consumer_sim");
      const q = (rule) => [...new Set(v.evidence_spans.filter((sp) => sp.rule_id === rule).map((sp) => sp.text.trim()))].slice(0, 3);
      const row = (yes, question, answer, quotes) => el("li", { class: yes ? "yes" : "" },
        el("span", { class: "chk" }, yes ? "✓" : "–"),
        el("div", {}, el("b", {}, question), el("span", {}, answer, quotes && quotes.length ? [": ", quotes.map((x, i) => [i ? ", " : "", el("q", {}, x)])] : null)));
      return el("div", { class: "demo-stack" },
        el("ul", { class: "checklist" },
          row(true, "Is a lawyer involved?", "Yes, the Associate General Counsel wrote it", q("AC-01")),
          row(true, "Is it legal advice?", "Yes", q("AC-03")),
          row(true, "Was it kept confidential?", "Yes: internal, and marked", q("MK-01").slice(0, 1))),
        el("div", { class: "result-line" }, "Result", el("span", { class: "pill red" }, "Likely privileged")));
    },
  },
  {
    eyebrow: "Where it's going",
    title: "The same message can be safe in one tool and risky in another",
    body: [
      "The destination matters as much as the content. A consumer chatbot is exposed; an enterprise AI with confidentiality terms is safer; a workspace where counsel directed the AI use is protected.",
      "Models running on your own computer count as protected too: nothing leaves the device.",
    ],
    demo: async () => {
      const rows = await api("/api/compare", { method: "POST", body: { session_id: await tourSession(), destination_id: "consumer_sim", text: EXAMPLES[0].text } });
      const shown = rows.filter((r) => !r.destination_id.startsWith("local:") && r.destination_id !== "team_shared_space");
      return el("div", { class: "demo-stack" },
        el("div", { class: "doc-label" }, "Counsel's email, sent to each tool"),
        el("div", { class: "dest-table" }, shown.map((r) => el("div", { class: "dest-row" },
          el("div", {}, el("b", {}, r.label), el("span", {}, TIER_PLAIN[r.tier])), pill(r.light)))));
    },
  },
  {
    eyebrow: "Judgment calls",
    title: "When it's unclear, a person decides, and the choice is recorded",
    body: [
      "“Review needed” means the message may be privileged, or the tool isn't fully protected. The user chooses how to proceed:",
    ],
    bullets: [
      ["Confirm a lawyer directed this use", "names the attorney and matter; this documents counsel direction."],
      ["Send anyway, with a reason", "for example, “it only contains facts”."],
      ["Remove the privileged parts", "the rest is checked again before it is sent."],
    ],
    demo: async () => el("div", { class: "demo-stack" },
      el("div", { class: "mock-review" },
        el("div", { class: "mock-head" }, pill("yellow"), el("b", {}, "Enterprise AI, no counsel direction")),
        el("div", { class: "mock-opt best" }, el("b", {}, "Confirm counsel direction"), el("span", {}, "Dana Ruiz · BW-COM-2026-031")),
        el("div", { class: "mock-opt" }, el("b", {}, "Send anyway"), el("span", {}, "Reason: it only contains facts")),
        el("div", { class: "mock-opt" }, el("b", {}, "Remove the privileged parts"), el("span", {}, "Checked again before sending"))),
      el("p", { class: "demo-note" }, "Every choice is written to the privilege log.")),
  },
  {
    eyebrow: "Follow-on content",
    title: "Anything written from privileged material stays privileged",
    body: [
      "Once counsel's advice enters a conversation, everything the AI writes from it, even a summary with no names or labels, is treated as privileged too.",
      "So the summary below can't be shared with a broad team space, although on its own it looks harmless. Only counsel can release a conversation.",
    ],
    demo: async () => {
      const summary = "Summary: hold firm on the indemnity cap; uncapped terms are too risky.";
      const alone = await tourEvaluate(summary, "team_shared_space");
      return el("div", { class: "demo-stack" }, docCard(summary, { title: "An AI summary of counsel's email" }),
        el("div", { class: "dest-table" },
          el("div", { class: "dest-row" }, el("div", {}, el("b", {}, "Judged on its words alone"), el("span", {}, "No lawyer, no advice language")), pill(alone.light)),
          el("div", { class: "dest-row" }, el("div", {}, el("b", {}, "Judged with where it came from"), el("span", {}, "Derived from counsel's advice → shared space")), pill("red"))));
    },
  },
  {
    eyebrow: "The record",
    title: "Every decision leaves a privilege log, never the text",
    body: [
      "Each check is logged with the time, the destination, the outcome, the rule that applied, and any attorney or matter named. The message itself is stored only as a fingerprint (a SHA-256 hash), so the log reveals nothing privileged.",
      "Counsel can export it as a spreadsheet.",
    ],
    demo: async () => el("div", { class: "demo-stack" },
      el("div", { class: "mini-log" },
        el("div", { class: "ml-row head" }, el("span", {}, "Outcome"), el("span", {}, "Destination"), el("span", {}, "Action"), el("span", {}, "Fingerprint")),
        [["red", "Consumer chatbot", "Blocked", "9f2c41a7…"], ["green", "Counsel-directed workspace", "Sent", "9f2c41a7…"],
         ["yellow", "Enterprise AI", "Counsel confirmed: D. Ruiz", "c03b88e1…"], ["red", "Team shared space", "Export blocked", "41de0a9c…"]]
          .map(([l, d, act, h]) => el("div", { class: "ml-row" }, pill(l), el("span", {}, d), el("span", {}, act), el("code", {}, h)))),
      el("p", { class: "demo-note" }, "Illustration. The live log is under Privilege log.")),
  },
];

async function renderTourStep() {
  const i = tour.i, n = TOUR_STEPS.length;
  const done = i >= n;
  $("#tour-count").textContent = done ? "Tour complete" : `Step ${i + 1} of ${n}`;
  $("#tour-bar").style.width = `${(Math.min(i + 1, n) / n) * 100}%`;
  $("#tour-dots").replaceChildren(...TOUR_STEPS.map((_, k) => el("i", { class: k === i ? "on" : k < i ? "past" : "" })));
  $("#tour-back").disabled = i === 0;
  $("#tour-back").hidden = done;
  $("#tour-next").hidden = done;
  $("#tour-next").textContent = i === n - 1 ? "Finish" : "Next";
  const stage = $("#tour-stage");
  if (done) {
    stage.replaceChildren(el("div", { class: "tour-finish" },
      el("span", { class: "hero-mark" }, el("i"), el("i"), el("i")),
      el("h2", {}, "That's the whole idea"),
      el("p", {}, "Check before you send. Where it's going matters. Anything derived from privileged material stays privileged. Every decision is on the record."),
      el("div", { class: "row center" },
        el("button", { class: "btn primary", on: { click: () => { showChat(); newSession(); } } }, "Start a chat"),
        el("button", { class: "btn", on: { click: showScenarios } }, "See example cases"),
        el("button", { class: "btn ghost", on: { click: () => { tour.i = 0; renderTourStep(); } } }, "Restart tour"))));
    return;
  }
  const st = TOUR_STEPS[i];
  const demoSlot = el("div", { class: "tour-demo" }, el("div", { class: "demo-loading" }, "Loading example…"));
  stage.replaceChildren(el("div", { class: "tour-step" },
    el("div", { class: "tour-text" },
      el("span", { class: "eyebrow" }, st.eyebrow),
      el("h2", {}, st.title),
      st.body.map((b) => el("p", {}, b)),
      st.bullets ? el("ul", { class: "tour-bullets" }, st.bullets.map(([b, rest]) => el("li", {}, el("b", {}, b), ": ", rest))) : null,
      st.note ? el("p", { class: "tour-note" }, st.note) : null),
    demoSlot));
  try {
    const demo = await st.demo();
    if (tour.i === i) demoSlot.replaceChildren(demo);
  } catch (e) { demoSlot.replaceChildren(el("p", { class: "demo-note" }, "The example couldn't load.")); }
}

function showTour(start = 0) {
  tour.i = start;
  showView("tour-view");
  renderTourStep();
  $("#tour-next").focus({ preventScroll: true });
}

document.addEventListener("keydown", (e) => {
  if ($("#tour-view").hidden || e.target.closest?.("input, textarea, select") || document.querySelector("dialog[open]")) return;
  if (e.key === "ArrowRight" && tour.i < TOUR_STEPS.length) { tour.i++; renderTourStep(); }
  if (e.key === "ArrowLeft" && tour.i > 0) { tour.i--; renderTourStep(); }
});

/** Kept for the review dialog, which used to show tour hints. */
function coachModalHint() { $("#modal-tour-hint").hidden = true; }

// ---------- example cases ----------

let scenarioCache = null;
let scenarioFilter = "all";
let scenarioQuery = "";
const FILTERS = [["all", "All"], ["red", "Blocked"], ["yellow", "Review needed"], ["green", "Clear"]];

function matchesFilter(s, f = scenarioFilter) { return f === "all" || s.expected_light === f; }
function matchesQuery(s) {
  if (!scenarioQuery) return true;
  const hay = `${s.id} ${s.title} ${s.category_name} ${s.notes} ${destById(s.destination)?.label || ""}`.toLowerCase();
  return scenarioQuery.toLowerCase().split(/\s+/).every((w) => hay.includes(w));
}

async function showScenarios() {
  scenarioCache = scenarioCache || await api("/api/scenarios");
  showView("scenarios-view");
  renderScenarioFilters();
  renderScenarioGroups();
}

function moveSegIndicator() {
  const seg = $("#scenario-filters");
  const on = seg.querySelector('button[aria-selected="true"]');
  const ind = seg.querySelector(".seg-indicator");
  if (!on) return;
  ind.style.width = `${on.offsetWidth}px`;
  ind.style.transform = `translateX(${on.offsetLeft}px)`;
}

function renderScenarioFilters() {
  const seg = $("#scenario-filters");
  seg.querySelectorAll("button").forEach((b) => b.remove());
  for (const [key, label] of FILTERS) {
    const n = scenarioCache.filter((s) => matchesFilter(s, key)).length;
    seg.append(el("button", { role: "tab", "data-k": key, "aria-selected": String(scenarioFilter === key), on: { click: () => {
      scenarioFilter = key;
      seg.querySelectorAll("button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.k === key)));
      moveSegIndicator();
      renderScenarioGroups();
    } } }, label, el("span", { class: "n" }, n)));
  }
  requestAnimationFrame(moveSegIndicator);
  document.fonts?.ready.then(moveSegIndicator);  // re-measure once web fonts settle
}

function renderScenarioGroups() {
  const wrap = $("#scenario-groups");
  const list = scenarioCache.filter((s) => matchesFilter(s) && matchesQuery(s));
  if (!list.length) { wrap.replaceChildren(el("p", { class: "sc-empty" }, "No cases match.")); return; }
  const groups = new Map();
  for (const s of list) {
    if (!groups.has(s.category_name)) groups.set(s.category_name, []);
    groups.get(s.category_name).push(s);
  }
  wrap.replaceChildren(...[...groups.entries()].map(([name, items]) => el("section", { class: "ex-group" },
    el("h3", {}, name),
    el("div", { class: "ex-list" }, items.map((s) => {
      const dest = destById(s.destination);
      const where = s.action === "export" ? `Export to ${destById(s.export_target).label}` : dest.label;
      return el("div", { class: "ex-row" },
        el("button", { class: "ex-main", on: { click: () => openScenarioPreview(s) } },
          el("span", { class: "ex-title" }, s.title),
          el("span", { class: "ex-where" }, where)),
        el("span", { class: "ex-outcome" }, pill(s.expected_light)),
        el("button", { class: "btn sm", on: { click: () => tryScenario(s.id) } }, "Try it"));
    })))));
}

function openScenarioPreview(s) {
  const dest = destById(s.destination);
  $("#sc-preview-body").replaceChildren(
    el("div", { class: "modal-head" },
      el("div", {}, el("span", { class: "eyebrow" }, s.category_name), el("h2", { id: "sc-preview-title" }, s.title)),
      el("button", { class: "icon-btn", "aria-label": "Close", on: { click: () => $("#sc-preview").close() } }, svgIcon('<path d="M6 6l12 12M18 6 6 18"/>'))),
    el("div", { class: "sc-flow" }, "Sent to", el("b", {}, s.action === "export" ? `${destById(s.export_target).label} (export)` : dest.label), "→ expected", pill(s.expected_light),
      s.expected_light_after ? ["then, after counsel confirms,", pill(s.expected_light_after)] : null),
    el("p", { style: "margin:0;line-height:1.6" }, s.notes || ""),
    el("div", { class: "sc-input" }, s.input || ""),
    el("div", { class: "modal-foot" },
      el("button", { class: "btn ghost", on: { click: () => $("#sc-preview").close() } }, "Close"),
      el("button", { class: "btn primary", on: { click: () => { $("#sc-preview").close(); tryScenario(s.id); } } }, "Try it in a chat")));
  $("#sc-preview").showModal();
}

/** Load a case into a normal chat, with a slim banner saying what to expect. */
async function tryScenario(id) {
  scenarioCache = scenarioCache || await api("/api/scenarios");
  const meta = scenarioCache.find((s) => s.id === id) || {};
  const data = await api(`/api/scenarios/${id}/load`, { method: "POST" });
  state.session = data.session;
  showChat();
  closeDrawer();
  hideGatePanel();
  renderThread();
  renderTaint();
  refreshSessions();
  $("#destination").value = data.destination;
  updateModelLabel();
  setInput(data.action === "export" ? "" : data.input);
  if (data.action !== "export") liveEvaluate();
  if (data.attestation) { $("#attest-attorney").value = data.attestation.attorney; $("#attest-matter").value = data.attestation.matter_id; }
  const what = data.action === "export"
    ? `Export the AI's last reply to ${destById(data.export_target).label}.`
    : data.attestation ? `Press Send, then confirm counsel direction as ${data.attestation.attorney}.` : "Press Send to see what the gate does.";
  const banner = $("#case-banner");
  banner.replaceChildren(
    el("div", { class: "cb-text" },
      el("div", { class: "cb-line" }, el("span", { class: "eyebrow" }, "Example case"), el("span", { class: "cb-title" }, meta.title || id)),
      el("div", { class: "cb-what" }, what, el("span", { class: "cb-exp" }, "Expected", pill(data.attestation ? data.expected_light_after : data.expected_light)))),
    el("button", { class: "link-btn", on: { click: () => { banner.hidden = true; showScenarios(); } } }, "Back to cases"),
    el("button", { class: "icon-btn", "aria-label": "Dismiss", on: { click: () => { banner.hidden = true; } } }, svgIcon('<path d="M6 6l12 12M18 6 6 18"/>')));
  banner.hidden = false;
}

// ---------- menus (+, context Add, examples) ----------

function closeMenus(except) {
  for (const [btn, menu] of [["#plus-btn", "#plus-menu"], ["#setup-context", "#setup-menu"], ["#examples-btn", "#examples"]]) {
    if (menu === except) continue;
    $(menu).hidden = true;
    $(btn).setAttribute("aria-expanded", "false");
  }
}

function wireMenus() {
  for (const [btn, menu] of [["#plus-btn", "#plus-menu"], ["#setup-context", "#setup-menu"], ["#examples-btn", "#examples"]]) {
    $(btn).addEventListener("click", (e) => {
      e.stopPropagation();
      const open = $(menu).hidden;
      closeMenus(menu);
      $(menu).hidden = !open;
      $(btn).setAttribute("aria-expanded", String(open));
      if (open) $(menu).querySelector("button")?.focus();
    });
  }
  document.addEventListener("click", (e) => { if (!e.target.closest(".plus-wrap")) closeMenus(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeMenus(); });
}

// ---------- context and instructions ----------

const ctx = { kind: "context", timer: null };

function renderContext() {
  const items = state.session?.context || [];
  const instr = items.find((c) => c.kind === "instructions");
  const docs = items.filter((c) => c.kind === "context");
  $("#instructions-sub").textContent = instr ? instr.text : "How the AI should respond in this chat";
  $("#setup-instructions").textContent = instr ? "Edit" : "Add";
  $("#context-sub").textContent = docs.length
    ? `${docs.length} document${docs.length > 1 ? "s" : ""} · screened before adding`
    : "Documents the AI can refer to. Each one is screened first.";
  const chip = (c) => el("span", { class: "chip", title: `${c.title} · ${c.level === "none" ? "no privilege signals" : c.level + " privileged"}` },
    el("span", { class: "dot", "data-level": c.level }), el("span", { class: "t" }, c.kind === "instructions" ? "Instructions" : c.title),
    el("button", { "aria-label": `Remove ${c.title}`, title: "Remove (taint stays)", on: { click: () => removeContext(c) } }, svgIcon('<path d="M6 6l12 12M18 6 6 18"/>')));
  $("#context-list").replaceChildren(...docs.map(chip));
  const chips = $("#context-chips");
  chips.replaceChildren(...items.map(chip));
  chips.hidden = !items.length || !(state.session?.messages.length);
}

async function removeContext(c) {
  state.session = await api(`/api/sessions/${state.session.id}/context/${c.id}`, { method: "DELETE" });
  renderContext();
  toast(state.session.taint === "none" ? `Removed “${c.title}”.` : `Removed “${c.title}”. The chat stays tainted until counsel releases it.`,
    state.session.taint === "none" ? "info" : "warn");
}

function openContextModal(kind, { title = "", text = "" } = {}) {
  ctx.kind = kind;
  const isInstr = kind === "instructions";
  const existing = isInstr && (state.session?.context || []).find((c) => c.kind === "instructions");
  $("#context-title").textContent = isInstr ? "Instructions" : "Add context";
  $("#context-expl").textContent = isInstr
    ? "Tell the AI how to respond in this chat. Instructions are screened like any message."
    : "The AI will refer to this throughout the chat. It is screened like a message before it is added.";
  $("#context-name").hidden = isInstr;
  $("#context-name-label").hidden = isInstr;
  $("#context-name").value = title;
  $("#context-text").value = text || (existing ? existing.text : "");
  $("#context-held").hidden = true;
  $("#context-add").textContent = isInstr ? "Save instructions" : "Add to chat";
  $("#context-modal").showModal();
  checkContext();
  (isInstr || title ? $("#context-text") : $("#context-name")).focus();
}

async function checkContext() {
  const text = $("#context-text").value;
  const box = $("#context-check");
  if (!text.trim()) { box.dataset.state = "idle"; $("#context-check-text").textContent = "Paste or type to check it."; return; }
  box.dataset.state = "checking";
  $("#context-check-text").textContent = "Checking…";
  try {
    const v = await api("/api/evaluate", { method: "POST", body: { session_id: state.session.id, destination_id: currentDest(), text, mode: "live" } });
    box.dataset.state = v.light;
    $("#context-check-text").textContent = `${LABELS[v.light]} for ${destById(currentDest()).label}. ${v.explanation.split(". ")[0]}.`;
  } catch (_) {
    box.dataset.state = "yellow";
    $("#context-check-text").textContent = "Could not verify.";
  }
}

async function submitContext(extra = {}) {
  const text = $("#context-text").value;
  if (!text.trim()) return;
  const title = ctx.kind === "instructions" ? "Instructions" : ($("#context-name").value.trim() || "Untitled");
  const res = await api(`/api/sessions/${state.session.id}/context`, {
    method: "POST", body: { kind: ctx.kind, title, text, destination_id: currentDest(), ...extra },
  });
  showVerdict(res.verdict, text);
  if (res.added) {
    state.session = res.session;
    $("#context-modal").close();
    renderContext();
    renderTaint();
    toast(ctx.kind === "instructions" ? "Instructions saved." : `Added “${title}” to this chat.`, "ok");
    liveEvaluate(true);
    return;
  }
  // Held or blocked: offer the same choices as a message, inline.
  const v = res.verdict;
  const held = $("#context-held");
  held.replaceChildren();
  held.hidden = false;
  if (v.light === "red") {
    held.append(el("div", { class: "choice" },
      el("div", { class: "choice-head" }, el("h3", {}, "✕ Blocked for this destination"), pill("red")),
      el("p", { class: "choice-sub" }, v.explanation),
      el("button", { class: "btn primary", on: { click: () => { setDestination(PROTECTED_DEST); held.hidden = true; checkContext(); } } }, "Switch to Counsel-directed workspace")));
  } else {
    const reason = el("select", { id: "ctx-reason" }, Object.entries(state.config.override_reasons).map(([k, t]) => el("option", { value: k }, t)));
    held.append(el("div", { class: "choice" },
      el("div", { class: "choice-head" }, el("h3", {}, "Review needed"), pill("yellow")),
      el("p", { class: "choice-sub" }, v.explanation),
      el("div", { class: "field-col" }, el("label", { for: "ctx-reason" }, "Add anyway, because"), reason),
      el("div", { class: "row" },
        el("button", { class: "btn", on: { click: () => submitContext({ override_reason: reason.value }) } }, "Add anyway"),
        v.destination_tier !== "protected" && currentDest() !== PROTECTED_DEST
          ? el("button", { class: "btn ghost", on: { click: () => { setDestination(PROTECTED_DEST); held.hidden = true; checkContext(); } } }, "Use Counsel-directed workspace")
          : null)));
  }
}

function wireContext() {
  const pickFile = () => { closeMenus(); $("#file-input").click(); };
  $("#menu-upload").addEventListener("click", pickFile);
  $("#setup-upload").addEventListener("click", pickFile);
  $("#menu-text").addEventListener("click", () => { closeMenus(); openContextModal("context"); });
  $("#setup-text").addEventListener("click", () => { closeMenus(); openContextModal("context"); });
  $("#menu-instructions").addEventListener("click", () => { closeMenus(); openContextModal("instructions"); });
  $("#setup-instructions").addEventListener("click", () => openContextModal("instructions"));
  $("#context-text").addEventListener("input", () => { clearTimeout(ctx.timer); ctx.timer = setTimeout(checkContext, 500); $("#context-held").hidden = true; });
  $("#context-add").addEventListener("click", () => submitContext());
  $("#context-cancel").addEventListener("click", () => $("#context-modal").close());
  $("#close-context").addEventListener("click", () => $("#context-modal").close());
}
