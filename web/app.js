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
  for (const c of children.flat()) if (c !== null && c !== undefined && c !== false) node.append(c.nodeType ? c : document.createTextNode(String(c)));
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
  body.append(
    el("div", {}, pill(v.light), " ",
      el("span", { class: "muted small" }, `${v.mode} check · ${v.gate_mode === "full" ? "rules + model" : "rules only"}`)),
    el("p", { style: "margin:0" }, v.explanation),
  );
  if (v.trace && v.trace.length) {
    body.append(el("div", {}, el("h3", {}, "How the light was decided"),
      el("ol", { class: "trace" }, v.trace.map((t) => el("li", {}, t)))));
  }
  body.append(el("div", {}, el("h3", {}, "Where this lands in the matrix"), matrixWidget(v.privilege_level, v.destination_tier)));

  if (state.verdictText && v.mode !== "export") {
    const slot = el("div", {}, el("h3", {}, "Same message, every destination"),
      el("p", { class: "muted small", style: "margin:0" }, "Click one to switch to it."));
    body.append(slot);
    compareWidget(state.verdictText, (id) => setDestination(id)).then((w) => slot.append(w));
  }

  const scores = el("div", {}, el("h3", {}, "Element scores"));
  for (const [k, val] of Object.entries(v.element_scores)) {
    scores.append(el("div", { class: "score" },
      el("code", {}, k),
      el("div", { class: "bar" }, el("span", { style: `width:${Math.round(val * 100)}%` })),
      el("span", { class: "muted" }, val.toFixed(2))));
  }
  body.append(scores);

  if (state.verdictText && v.evidence_spans.length) {
    body.append(el("div", {}, el("h3", {}, "Evidence"),
      el("div", { class: "evidence-text" }, highlighted(state.verdictText, v.evidence_spans))));
  }

  const rules = el("div", {}, el("h3", {}, "Rules applied"));
  if (!v.rule_ids.length) rules.append(el("p", { class: "muted", style: "margin:0" }, "None."));
  for (const id of v.rule_ids) {
    rules.append(el("div", { class: "rule" }, el("code", {}, id), el("span", {}, state.config.rules[id] || "")));
  }
  body.append(rules);

  body.append(el("div", {}, el("h3", {}, "Destination profile"),
    el("div", { class: "kv" },
      el("span", {}, "Destination"), el("span", {}, dest.label || v.destination_id),
      el("span", {}, "Tier"), el("span", {}, v.destination_tier),
      el("span", {}, "Contractual confidentiality"), el("span", {}, dest.contractual_confidentiality ? "yes" : "no"),
      el("span", {}, "Provider may disclose"), el("span", {}, dest.provider_may_disclose ? "yes" : "no"),
      el("span", {}, "Trains on inputs"), el("span", {}, dest.trains_on_inputs ? "yes" : "no"),
      el("span", {}, "Audience"), el("span", {}, (dest.audience || "").replaceAll("_", " ")),
      el("span", {}, "Counsel direction"), el("span", {}, state.session?.counsel_direction ? `attested (${state.session.attesting_attorney})` : dest.counsel_direction ? "yes" : "no"),
    )));

  if (state.session && state.session.taint !== "none") {
    const attorney = el("select", { id: "release-attorney" }, state.config.attorneys.map((a) => el("option", {}, a)));
    const matter = el("select", { id: "release-matter" }, state.config.matters.map((m) => el("option", { value: m.id }, `${m.id} · ${m.name}`)));
    body.append(el("div", {}, el("h3", {}, "Counsel release"),
      el("p", { class: "muted small", style: "margin:0 0 4px" }, "Taint never clears on its own. Only a logged release by counsel clears it."),
      el("div", { class: "field-col" }, el("label", { for: "release-attorney" }, "Attorney"), attorney, el("label", { for: "release-matter" }, "Matter"), matter),
      el("button", { class: "btn", style: "margin-top:10px", on: { click: async () => {
        try {
          state.session = await api(`/api/sessions/${state.session.id}/release`, { method: "POST", body: { attorney: attorney.value, matter_id: matter.value } });
          renderTaint(); refreshSessions(); toast("Session taint released and logged."); liveEvaluate(true);
        } catch (e) { toast(e.message); }
      } } }, "Release taint")));
  }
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
    list.append(el("button", {
      class: `session-item${state.session && s.id === state.session.id ? " active" : ""}`,
      title: s.taint === "none" ? s.title : `${s.title} · tainted: ${s.taint}`,
      on: { click: () => loadSession(s.id) },
    }, el("span", { class: "dot", "data-level": s.taint }), el("span", { class: "t" }, s.title)));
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
  const node = el("div", { class: `msg ${m.role}` }, el("div", { class: "bubble" }, m.text));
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
      el("div", { style: "display:flex;gap:8px;align-items:center;margin-bottom:6px" }, pill(v.light), el("strong", {}, `Export to ${dest.label}`)),
      el("div", {}, `${outcome} ${v.explanation}`),
      el("button", { class: "btn ghost", style: "margin-top:8px", on: { click: openDrawer } }, "Why this light"));
    $("#thread").append(notice);
    $("#chat-view").classList.remove("is-empty");
    scrollToEnd();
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

function showRedPanel(verdict, text) {
  const panel = $("#gate-panel");
  panel.replaceChildren();
  const redacted = verdict.suggested_redaction || "";
  const redactedFrag = document.createDocumentFragment();
  redacted.split(/(\[[A-Z ]+REDACTED\]|\[COUNSEL\])/).forEach((part) => {
    redactedFrag.append(/^\[.*\]$/.test(part) ? el("ins", {}, part) : document.createTextNode(part));
  });
  const canMove = currentDest() !== PROTECTED_DEST;
  panel.append(
    el("h3", {}, "✕ Blocked: this message was not sent"),
    el("p", {}, verdict.explanation),
    el("div", { class: "diff" },
      el("div", {}, el("div", { class: "label" }, "Original (evidence highlighted)"), highlighted(text, verdict.evidence_spans)),
      el("div", {}, el("div", { class: "label" }, "Suggested redaction"),
        verdict.redaction_useful ? redactedFrag : el("span", { class: "muted" }, "Redaction would remove everything useful from this message."))),
    el("div", { class: "row" },
      canMove ? el("button", { class: "btn primary", id: "red-move", on: { click: () => { hideGatePanel(); setDestination(PROTECTED_DEST); toast("Switched to the Counsel-directed workspace. Press Send when ready."); } } }, "Move to Counsel-directed workspace") : null,
      verdict.redaction_useful ? el("button", { class: `btn${canMove ? "" : " primary"}`, on: { click: () => { setInput(redacted); hideGatePanel(); liveEvaluate(); $("#input").focus(); state.pendingRedaction = true; } } }, "Use redacted text") : null,
      el("button", { class: "btn ghost", on: { click: openDrawer } }, "Why this light")),
  );
  panel.hidden = false;
  $("#chat-view").classList.add("gated");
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
  for (const v of ["chat-view", "audit-view", "scenarios-view"]) $("#" + v).hidden = v !== id;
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
  $("#close-scenarios").addEventListener("click", showChat);
  $("#start-tour").addEventListener("click", () => startTour());
  $("#start-tour-empty").addEventListener("click", () => startTour());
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
  $("#gate-chip").textContent = config.gate_mode === "full" ? "Gate: rules + Claude" : "Gate: rules only (no API key)";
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

// ---------- coach: shared by the guided tour and the scenario guide ----------

const coach = { timer: null, target: null };

function clearTarget() {
  if (coach.target) coach.target.classList.remove("tour-target");
  coach.target = null;
}

function highlight(selector) {
  clearTarget();
  if (!selector) return;
  const node = typeof selector === "function" ? selector() : $(selector);
  if (node) {
    node.classList.add("tour-target");
    coach.target = node;
    node.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }
}

function stopCoach() {
  clearInterval(coach.timer);
  coach.timer = null;
  clearTarget();
  $("#coach").hidden = true;
  $("#modal-tour-hint").hidden = true;
  state.tour = null;
  state.scenario = null;
}

/** Poll until check() is true, then call done(). Polling keeps it robust to however the user acts. */
function waitFor(check, done) {
  clearInterval(coach.timer);
  coach.timer = setInterval(() => {
    let ok = false;
    try { ok = check(); } catch (_) { ok = false; }
    if (ok) { clearInterval(coach.timer); coach.timer = null; done(); }
  }, 300);
}

function coachCard({ step, progress, title, context, instruction, done, learn, result, extra, actions = [] }) {
  const c = $("#coach");
  const parts = [
    el("div", { class: "coach-head" }, el("span", { class: "coach-step" }, step),
      el("span", { class: "coach-tools" },
        el("button", { class: "icon-btn", "aria-label": "Minimize guide", title: "Minimize / expand", on: { click: () => c.classList.toggle("collapsed") } }, svgIcon('<path d="M5 12h14"/>')),
        el("button", { class: "icon-btn", "aria-label": "Close guide", title: "Close guide", on: { click: stopCoach } }, svgIcon('<path d="M6 6l12 12M18 6 6 18"/>')))),
    progress !== undefined ? el("div", { class: "coach-progress" }, el("span", { style: `width:${Math.round(progress * 100)}%` })) : null,
    el("h3", {}, title),
    context ? el("p", { class: "context" }, context) : null,
    instruction ? el("div", { class: `instruction${done ? " done" : ""}` }, el("span", { class: "num" }, done ? "✓" : "→"), el("span", {}, instruction)) : null,
    !done && instruction ? el("div", { class: "waiting" }, "Waiting for you… or use “Do it for me”.") : null,
    result || null,
    learn && done ? el("p", { class: "learn" }, learn) : null,
    extra || null,
    actions.length ? el("div", { class: "row" }, actions.map((a) => el("button", { class: `btn${a.primary ? " primary" : ""}${a.ghost ? " ghost" : ""}`, on: { click: a.run } }, a.label))) : null,
  ];
  c.replaceChildren(...parts.filter(Boolean));
  c.hidden = false;
}

function coachModalHint() {
  const hint = $("#modal-tour-hint");
  const a = state.scenario?.attestation;
  const text = (state.tour && TOUR[state.tour.i]?.modalHint)
    || (a && `Scenario guide: click “Attest and send”. ${a.attorney} and matter ${a.matter_id} are pre-selected.`);
  hint.hidden = !text;
  if (text) hint.textContent = text;
}

// ---------- guided tour ----------

const ADVICE = EXAMPLES[0].text;
const lastAssistantExport = () => [...document.querySelectorAll(".msg.assistant .export-btn")].pop();

const TOUR = [
  {
    title: "Paste counsel's advice",
    context: "You're a business user about to ask a consumer chatbot for help with an email from the Associate General Counsel.",
    instruction: "Below the message box, click “Try an example”, then “Counsel's advice email”.",
    target: "#examples-btn",
    setup: async () => { await newSession(); $("#destination").value = "consumer_sim"; },
    check: () => $("#input").value.includes("Dana Ruiz"),
    doIt: () => { setInput(ADVICE); liveEvaluate(); },
    learn: "Watch the light next to the destination: it reads the text as you type. Counsel is the sender (AC-01), the text gives legal advice (AC-03), and it is kept confidential (AC-02).",
  },
  {
    title: "Try to send it",
    instruction: "Press Send (the blue arrow), or hit Enter.",
    target: "#send",
    check: () => !$("#gate-panel").hidden,
    doIt: () => send(),
    learn: "Blocked. Likely privileged × an exposed consumer tool = Red. Consumer terms let the provider disclose data, so this is the Heppner pattern: putting counsel's advice into such a tool can waive privilege (WV-01).",
  },
  {
    title: "See the reasoning",
    instruction: "Click the light (✕ Blocked) to open “Why this light”.",
    target: "#light",
    check: () => drawerIsOpen(),
    doIt: () => openDrawer(),
    learn: "Read “How the light was decided”: scores → content level → destination tier → the matrix cell. “Same message, every destination” shows the same text would be Clear in a counsel-directed workspace.",
  },
  {
    title: "Move it somewhere protected",
    instruction: "Change the destination (the dropdown next to the light) to “Counsel-directed workspace”. The red panel's “Move” button does the same.",
    target: ".dest-picker",
    check: () => currentDest() === PROTECTED_DEST,
    doIt: () => { hideGatePanel(); setDestination(PROTECTED_DEST); },
    learn: "Clear, without changing a word. A workspace with enterprise confidentiality terms and documented counsel direction is protected (KV-01; the Kovel theory, untested for AI).",
  },
  {
    title: "Send it there",
    instruction: "Press Send.",
    target: "#send",
    check: () => (state.session?.messages.length || 0) >= 2,
    doIt: () => send(),
    learn: "Sent. Look at the badge at the top right: the chat is now tainted. Everything in it, including the AI's replies, is treated as likely privileged from here on (TT-01).",
    after: () => highlight("#taint-badge"),
  },
  {
    title: "Continue in a less protected tool",
    context: "We've typed a follow-up for you.",
    instruction: "Switch the destination to “Enterprise AI, no counsel direction”.",
    target: ".dest-picker",
    setup: async () => { setInput("Draft a short reply to Kestrel holding the indemnity cap at 2x annual fees."); },
    check: () => currentDest() === "enterprise_no_counsel" && state.verdict && state.verdict.destination_id === "enterprise_no_counsel",
    doIt: () => setDestination("enterprise_no_counsel"),
    learn: "Review needed. The request looks harmless, but the whole conversation, including counsel's advice, goes to a tool without counsel direction (likely × partial = Yellow).",
  },
  {
    title: "Resolve the review",
    instruction: "Press Send. In the dialog, click “Attest and send” (Dana Ruiz is selected).",
    modalHint: "Guided tour: click “Attest and send”. Dana Ruiz and a matter are pre-selected. (“Send anyway” would also work, with a logged reason.)",
    target: "#send",
    setup: async () => { $("#attest-attorney").value = "Dana Ruiz"; $("#attest-matter").value = "BW-COM-2026-031"; },
    check: () => (state.session?.messages.length || 0) >= 4,
    doIt: () => send({ attestation: { attorney: "Dana Ruiz", matter_id: "BW-COM-2026-031" } }),
    learn: "Attesting records the attorney and matter in the privilege log and upgrades this chat to protected. It documents counsel direction; it is not a guarantee of protection.",
  },
  {
    title: "Ask for a summary",
    context: "We've typed it for you.",
    instruction: "Press Send to get a summary of the advice.",
    target: "#send",
    setup: async () => { setInput("Summarize this for me."); liveEvaluate(); },
    check: () => (state.session?.messages.length || 0) >= 6,
    doIt: () => send(),
    learn: "The summary has no names, labels or emails. But it was derived from privileged advice, so it carries the chat's taint.",
  },
  {
    title: "Share the summary widely",
    instruction: "Under the AI's summary, click Export and choose “Team shared space”.",
    target: lastAssistantExport,
    check: () => state.lastOutcome?.kind === "export",
    doIt: () => doExport("team_shared_space"),
    learn: "Blocked by taint. Text that looks harmless can't leave a privileged chat for a space everyone can read (TT-01, WV-02). Content checks alone would have missed this.",
  },
  {
    title: "Review the privilege log",
    instruction: "Click “Privilege log” in the sidebar.",
    target: "#open-audit",
    setup: async () => closeDrawer(),
    check: () => !$("#audit-view").hidden,
    doIt: () => showAudit(),
    learn: "Every decision is here: light, action, rule IDs, attorney, matter and a SHA-256 fingerprint of the content. The text itself is never stored. Export CSV gives counsel a privilege log.",
  },
];

async function startTour(i = 0) {
  state.scenario = null;
  state.tour = { i };
  const step = TOUR[i];
  showChat();
  if (i === 0) { closeDrawer(); state.lastOutcome = null; }
  if (step.setup) await step.setup();
  const render = (done) => coachCard({
    step: `Guided tour · step ${i + 1} of ${TOUR.length}`,
    progress: (i + (done ? 1 : 0)) / TOUR.length,
    title: step.title,
    context: step.context,
    instruction: step.instruction,
    done,
    learn: step.learn,
    actions: done
      ? [i < TOUR.length - 1
          ? { label: "Next step →", primary: true, run: () => startTour(i + 1) }
          : { label: "Finish tour", primary: true, run: () => { stopCoach(); showScenarios(); toast("Tour complete. Try any scenario next."); } },
         ...(i > 0 ? [{ label: "Restart", ghost: true, run: () => startTour(0) }] : [])]
      : [{ label: "Do it for me", run: () => step.doIt() }, { label: "Exit tour", ghost: true, run: stopCoach }],
  });
  render(false);
  highlight(step.target);
  waitFor(step.check, () => {
    clearTarget();
    render(true);
    if (step.after) step.after();
  });
}

// ---------- scenarios ----------

let scenarioCache = null;
let scenarioFilter = "all";

async function showScenarios() {
  scenarioCache = scenarioCache || await api("/api/scenarios");
  renderScenarioFilters();
  renderScenarioGroups();
  showView("scenarios-view");
}

function renderScenarioFilters() {
  const row = $("#scenario-filters");
  row.replaceChildren();
  const opts = [["all", "All"], ["red", "✕ Blocked"], ["yellow", "! Review needed"], ["green", "✓ Clear"], ["taint", "Session taint"]];
  for (const [key, label] of opts) {
    row.append(el("button", { class: scenarioFilter === key ? "on" : "", "aria-pressed": String(scenarioFilter === key), on: { click: () => { scenarioFilter = key; renderScenarioFilters(); renderScenarioGroups(); } } }, label));
  }
}

function renderScenarioGroups() {
  const wrap = $("#scenario-groups");
  wrap.replaceChildren();
  const list = scenarioCache.filter((s) =>
    scenarioFilter === "all" ? true
      : scenarioFilter === "taint" ? s.history_turns > 0 || s.action === "export"
      : s.expected_light === scenarioFilter);
  const groups = new Map();
  for (const s of list) {
    const key = `${s.category}. ${s.category_name}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(s);
  }
  for (const [name, items] of [...groups.entries()].sort((a, b) => parseInt(a[0]) - parseInt(b[0]))) {
    const cards = el("div", { class: "cards" });
    for (const s of items) {
      const dest = destById(s.destination);
      const where = s.action === "export"
        ? `Export from ${dest.label} → ${destById(s.export_target).label}`
        : `${dest.label}${s.history_turns ? ` · ${s.history_turns} prior turns` : ""}`;
      cards.append(el("button", { class: "card", title: s.notes, on: { click: () => runScenario(s.id) } },
        el("div", { class: "card-top" }, el("span", { class: "sid" }, s.id),
          el("span", {}, pill(s.expected_light), s.expected_light_after ? el("span", { class: "muted small" }, " → ", pill(s.expected_light_after)) : null)),
        el("div", { class: "ct" }, s.title),
        el("div", { class: "cd" }, where)));
    }
    wrap.append(el("div", { class: "group" }, el("h3", {}, name), cards));
  }
}

function nextScenario(id) {
  const i = scenarioCache.findIndex((s) => s.id === id);
  return i >= 0 && i < scenarioCache.length - 1 ? scenarioCache[i + 1] : null;
}

async function runScenario(id) {
  stopCoach();
  scenarioCache = scenarioCache || await api("/api/scenarios");
  const data = await api(`/api/scenarios/${id}/load`, { method: "POST" });
  const meta = scenarioCache.find((s) => s.id === id) || {};
  state.scenario = { id, attestation: data.attestation };
  state.session = data.session;
  state.lastOutcome = null;
  showChat();
  closeDrawer();
  hideGatePanel();
  renderThread();
  renderTaint();
  refreshSessions();
  $("#destination").value = data.destination;
  setInput(data.action === "export" ? "" : data.input);
  if (data.action !== "export") liveEvaluate();
  if (data.attestation) {
    $("#attest-attorney").value = data.attestation.attorney;
    $("#attest-matter").value = data.attestation.matter_id;
  }

  const exportTarget = data.export_target && destById(data.export_target);
  const instruction = data.action === "export"
    ? `Under the AI's last reply, click Export and choose “${exportTarget.label}”.`
    : data.attestation
      ? `Press Send. In the dialog, attest as ${data.attestation.attorney} (pre-selected).`
      : "Look at the light, then press Send to see what the gate does.";
  const context = [
    meta.history_turns ? `${meta.history_turns} earlier turns of this chat are loaded above.` : null,
    `Destination: ${destById(data.destination).label}.`,
  ].filter(Boolean).join(" ");
  const steps = { step: `Scenario ${id} · ${meta.category_name || ""}`, title: meta.title || id, context, instruction };
  const doIt = () => data.action === "export"
    ? doExport(data.export_target, data.input)
    : send(data.attestation ? { attestation: data.attestation } : {});
  const next = nextScenario(id);
  const nav = [
    ...(next ? [{ label: `Next: ${next.id} →`, primary: true, run: () => runScenario(next.id) }] : []),
    { label: "All scenarios", ghost: true, run: () => { stopCoach(); showScenarios(); } },
  ];

  coachCard({ ...steps, done: false, actions: [{ label: "Do it for me", run: doIt }, ...nav.slice(-1)] });
  if (data.action === "export") {
    highlight(lastAssistantExport);
  } else {
    highlight("#send");
  }

  const startEvents = state.events;
  waitFor(() => state.events > startEvents && state.scenario?.id === id, async () => {
    clearTarget();
    const o = state.lastOutcome;
    const v = o.res.verdict;
    // For attestation scenarios, the first outcome is the Yellow hold; wait for the attested send.
    if (data.attestation && o.kind === "send" && !o.res.sent) {
      coachCard({ ...steps, instruction: `Now click “Attest and send” in the dialog (${data.attestation.attorney}).`, done: false,
        result: el("div", { class: "result" }, "So far: ", pill(v.light), " as expected"), actions: nav });
      const s2 = state.events;
      waitFor(() => state.events > s2, () => finishScenario(data, steps, nav, state.lastOutcome));
      return;
    }
    finishScenario(data, steps, nav, o);
  });
}

async function finishScenario(data, steps, nav, outcome) {
  const v = outcome.res.verdict;
  const expected = data.attestation ? data.expected_light_after : data.expected_light;
  const ok = v.light === expected;
  const result = el("div", { class: "result" },
    "Expected ", pill(expected), " · Got ", pill(v.light), ok ? " ✓ matches" : " ✕ differs");
  const extra = el("div", {});
  if (data.action !== "export") {
    extra.append(el("p", { class: "context", style: "margin-top:10px" }, "Same message, every destination (click to switch and try):"));
    extra.append(await compareWidget(data.input, (id) => setDestination(id)));
  }
  coachCard({
    ...steps,
    done: true,
    result,
    learn: data.notes || v.explanation,
    extra,
    actions: [{ label: "Open the reasoning", run: openDrawer }, ...nav],
  });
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
