// Privilege Perimeter test bench. Vanilla JS, no build step.
"use strict";

const $ = (sel) => document.querySelector(sel);
const LABELS = { green: "Clear", yellow: "Review needed", red: "Blocked", idle: "Waiting", checking: "Checking…" };
const ICONS = { green: "✓", yellow: "!", red: "✕" };
const LEVEL_TEXT = { none: "Session clean", possible: "Session tainted: possibly privileged", likely: "Session tainted: likely privileged" };

const EXAMPLES = [
  { label: "Counsel's advice email", text: "From: Dana Ruiz (Associate General Counsel) <d.ruiz@bramblewood.example>\nTo: Tom Becker <t.becker@bramblewood.example>\nSubject: Kestrel renewal - indemnity cap\nPrivileged & Confidential - Attorney-Client Communication\n\nTom, you asked whether we can agree to Kestrel's uncapped indemnity. My advice is no. Uncapped indemnity exposes us to liability well beyond the contract value. I recommend we hold at 2x annual fees and walk away if they refuse." },
  { label: "Sprint notes", text: "Can you turn these notes into a tidy agenda for Thursday's sprint review?\n- demo the new dashboard filters (Aisha)\n- latency numbers for the edge router build, p95 down to 41ms\n- pick a date for the team offsite" },
  { label: "\"Legal says…\" paraphrase", text: "Help me rewrite this for my team: Legal says we can't ship the Mesh 4 in the EU next month because Sam thinks the setup app's location tracking doesn't meet GDPR consent requirements, and launching anyway could expose us to fines." },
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
  pendingText: "",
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
    throw new Error(detail);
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
  for (const c of children.flat()) if (c !== null && c !== undefined) node.append(c.nodeType ? c : document.createTextNode(String(c)));
  return node;
}

function svgIcon(path) {
  const span = document.createElement("span");
  span.innerHTML = `<svg viewBox="0 0 24 24">${path}</svg>`; // static, trusted markup only
  return span.firstChild;
}

function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { t.hidden = true; }, 3200);
}

function destById(id) { return state.destinations.find((d) => d.id === id); }
function currentDest() { return $("#destination").value; }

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

// ---------- light + drawer ----------

function setLight(stateName) {
  const light = $("#light");
  light.dataset.state = stateName;
  $("#light-label").textContent = stateName in ICONS ? `${ICONS[stateName]} ${LABELS[stateName]}` : LABELS[stateName];
  light.setAttribute("aria-label", `Privilege light: ${LABELS[stateName]}. Open details.`);
}

function showVerdict(verdict, text) {
  state.verdict = verdict;
  state.verdictText = text;
  setLight(verdict.light);
  renderDrawer();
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

  const scores = el("div", {}, el("h3", {}, "Element scores"));
  for (const [k, val] of Object.entries(v.element_scores)) {
    scores.append(el("div", { class: "score" },
      el("code", {}, k),
      el("div", { class: "bar" }, el("span", { style: `width:${Math.round(val * 100)}%` })),
      el("span", { class: "muted" }, val.toFixed(2))));
  }
  scores.append(el("div", { class: "kv", style: "margin-top:8px" },
    el("span", {}, "Content level"), el("span", {}, v.privilege_level),
    el("span", {}, "Session taint"), el("span", {}, v.session_taint)));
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
      el("span", {}, "Type"), el("span", {}, dest.type),
      el("span", {}, "Contractual confidentiality"), el("span", {}, dest.contractual_confidentiality ? "yes" : "no"),
      el("span", {}, "Provider may disclose"), el("span", {}, dest.provider_may_disclose ? "yes" : "no"),
      el("span", {}, "Trains on inputs"), el("span", {}, dest.trains_on_inputs ? "yes" : "no"),
      el("span", {}, "Audience"), el("span", {}, (dest.audience || "").replaceAll("_", " ")),
      el("span", {}, "Counsel direction"), el("span", {}, state.session?.counsel_direction ? `attested (${state.session.attesting_attorney})` : dest.counsel_direction ? "yes" : "no"),
    )));

  if (state.session && state.session.taint !== "none") {
    const attorney = el("select", {}, state.config.attorneys.map((a) => el("option", {}, a)));
    const matter = el("select", {}, state.config.matters.map((m) => el("option", { value: m.id }, m.id)));
    body.append(el("div", {}, el("h3", {}, "Counsel release"),
      el("p", { class: "muted small", style: "margin:0 0 8px" }, "Taint never clears on its own. Only a logged release by counsel clears it."),
      el("div", { class: "field-row" }, el("label", {}, "Attorney", attorney), el("label", {}, "Matter", matter)),
      el("button", { class: "btn", style: "margin-top:8px", on: { click: async () => {
        try {
          state.session = await api(`/api/sessions/${state.session.id}/release`, { method: "POST", body: { attorney: attorney.value, matter_id: matter.value } });
          renderTaint(); refreshSessions(); toast("Session taint released and logged."); liveEvaluate(true);
        } catch (e) { toast(e.message); }
      } } }, "Release taint")));
  }
}

function openDrawer() { $("#app").classList.add("drawer-open"); $("#drawer").classList.add("open"); $("#drawer").setAttribute("aria-hidden", "false"); }
function closeDrawer() { $("#app").classList.remove("drawer-open"); $("#drawer").classList.remove("open"); $("#drawer").setAttribute("aria-hidden", "true"); }

// ---------- live evaluation ----------

function scheduleLive() {
  clearTimeout(state.liveTimer);
  state.liveTimer = setTimeout(() => liveEvaluate(), 600);
}

async function liveEvaluate(force = false) {
  const text = $("#input").value;
  if (!state.session) return;
  if (!text.trim() && state.session.taint === "none" && !force) {
    state.verdict = null; setLight("idle"); renderDrawer(); return;
  }
  if (!text.trim() && state.session.taint === "none") { state.verdict = null; setLight("idle"); renderDrawer(); return; }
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
  for (const s of state.sessions) {
    list.append(el("button", {
      class: `session-item${state.session && s.id === state.session.id ? " active" : ""}`,
      title: `Taint: ${s.taint}`,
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
  msgs.forEach((m, i) => thread.append(messageNode(m, i === msgs.length - 1)));
  $("#chat-view").classList.toggle("is-empty", msgs.length === 0 && !thread.children.length);
  $("#topbar-title").textContent = state.session && state.session.title !== "New chat" ? state.session.title : "Privilege Perimeter";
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
    const exportBtn = el("button", { on: { click: (ev) => { ev.stopPropagation(); toggleExportMenu(actions, m.text); } } },
      svgIcon('<path d="M12 3v12M7 8l5-5 5 5"/><path d="M5 15v4h14v-4"/>'), "Export");
    const copyBtn = el("button", { on: { click: () => toggleExportMenu(actions, m.text, true) } },
      svgIcon('<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/>'), "Copy out");
    actions.append(exportBtn, copyBtn);
    meta.append(actions);
    if (m.level !== "none") meta.append(el("span", { title: "Derived content inherits the session's taint (TT-01)" }, `· inherits taint: ${m.level}`));
  }
  node.append(meta);
  return node;
}

function toggleExportMenu(container, text, isCopy = false) {
  const existing = container.querySelector(".menu");
  document.querySelectorAll(".menu").forEach((m) => m.remove());
  if (existing) return;
  const menu = el("div", { class: "menu" }, el("div", { class: "menu-label" }, isCopy ? "Copy this reply into…" : "Export this reply to…"));
  for (const d of state.destinations) {
    menu.append(el("button", { on: { click: () => { menu.remove(); doExport(d.id, text); } } }, `${d.label} (${d.tier})`));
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
  $("#input").value = "";
  autosize();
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
      $("#input").value = "";
      autosize();
      hideGatePanel();
      $("#yellow-modal").close();
      state.session = await api(`/api/sessions/${state.session.id}`);
      renderThread();
      renderTaint();
      refreshSessions();
      if (res.action_taken === "attested_sent") toast("Counsel direction attested and logged.");
      liveEvaluate();
    } else if (res.action_taken === "held") {
      openYellow(res);
    } else if (res.action_taken === "blocked") {
      $("#yellow-modal").close();
      showRedPanel(res.verdict, text);
    }
    return res;
  } catch (e) {
    toast(e.message);
    setLight("yellow");
  } finally {
    $("#send").disabled = false;
  }
}

function openYellow(res) {
  const modal = $("#yellow-modal");
  $("#yellow-explanation").textContent = res.verdict.explanation;
  $("#yellow-redaction").textContent = res.verdict.suggested_redaction || "(no redaction suggested)";
  const err = $("#attest-error");
  err.hidden = !res.attestation_error;
  err.textContent = res.attestation_error || "";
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
  panel.append(
    el("h3", {}, "✕ Blocked: this message was not sent"),
    el("p", {}, verdict.explanation),
    el("div", { class: "diff" },
      el("div", {}, el("div", { class: "label" }, "Original (evidence highlighted)"), highlighted(text, verdict.evidence_spans)),
      el("div", {}, el("div", { class: "label" }, "Suggested redaction"), redactedFrag)),
    el("div", { class: "row" },
      el("button", { class: "btn primary", on: { click: () => { $("#input").value = redacted; autosize(); hideGatePanel(); liveEvaluate(); $("#input").focus(); state.pendingRedaction = true; } } }, "Use redacted text"),
      el("button", { class: "btn", on: { click: () => { hideGatePanel(); liveEvaluate(); } } }, "Re-check"),
      el("button", { class: "btn ghost", title: "Coming in a later version", on: { click: () => toast("Move to protected workspace is a stub in v1. Switch the destination to Counsel-directed workspace instead.") } }, "Move to protected workspace"),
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
  const cols = ["timestamp", "session_id", "destination_id", "light", "action_taken", "rule_ids", "attesting_attorney", "matter_id", "redaction_applied", "content_sha256"];
  table.append(el("thead", {}, el("tr", {}, cols.map((c) => el("th", {}, c.replaceAll("_", " "))))));
  const tbody = el("tbody");
  if (!rows.length) tbody.append(el("tr", {}, el("td", { colspan: cols.length, class: "muted" }, "No decisions logged yet.")));
  for (const r of rows) {
    tbody.append(el("tr", {}, cols.map((c) => {
      if (c === "light" && ICONS[r.light]) return el("td", {}, pill(r.light));
      if (c === "content_sha256") return el("td", { class: "hash", title: r[c] }, r[c].slice(0, 12) + "…");
      if (c === "session_id") return el("td", { class: "mono" }, r[c]);
      if (c === "timestamp") {
        const d = new Date(r[c]);
        return el("td", { title: r[c] }, d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" }));
      }
      if (c === "redaction_applied") return el("td", {}, r[c] ? "yes" : "no");
      return el("td", {}, r[c] ?? "—");
    })));
  }
  table.append(tbody);
  showView("audit-view");
}

function showView(id) {
  for (const v of ["chat-view", "audit-view", "scenarios-view"]) $("#" + v).hidden = v !== id;
}
function showChat() { showView("chat-view"); }

// ---------- composer ----------

function autosize() {
  const ta = $("#input");
  ta.style.height = "auto";
  ta.style.height = Math.min(ta.scrollHeight, 220) + "px";
  // Two-row layout once the text wraps or has a newline, like familiar chat composers.
  const composer = $("#composer");
  const expand = ta.value.includes("\n") || ta.scrollHeight > 48;
  if (expand !== composer.classList.contains("expanded")) {
    composer.classList.toggle("expanded", expand);
    ta.style.height = "auto";
    ta.style.height = Math.min(ta.scrollHeight, 220) + "px";
  }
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
    toast(`Destination: ${d.label} (${d.tier}). Session re-evaluated.`);
    hideGatePanel();
    liveEvaluate(true);
  });
  $("#light").addEventListener("click", openDrawer);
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
    if (file.size > 50_000) { toast("File is too large for the demo (50 KB max)."); return; }
    input.value = (input.value ? input.value + "\n\n" : "") + (await file.text());
    autosize(); liveEvaluate(); e.target.value = "";
  });
  document.addEventListener("click", (e) => { if (!e.target.closest(".msg-actions")) document.querySelectorAll(".menu").forEach((m) => m.remove()); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeDrawer(); });

  // Yellow modal choices
  $("#do-attest").addEventListener("click", () => send({ attestation: { attorney: $("#attest-attorney").value, matter_id: $("#attest-matter").value } }));
  $("#do-redact").addEventListener("click", () => {
    input.value = $("#yellow-redaction").textContent;
    autosize();
    $("#yellow-modal").close();
    send({ redaction_applied: true });
  });
  $("#do-cancel").addEventListener("click", async () => {
    $("#yellow-modal").close();
    try {
      await api("/api/chat", { method: "POST", body: { session_id: state.session.id, destination_id: currentDest(), text: input.value, cancel: true } });
      toast("Cancelled. The choice was logged.");
    } catch (e) { toast(e.message); }
  });

  for (const ex of EXAMPLES) {
    $("#examples").append(el("button", { class: "example", on: { click: () => { input.value = ex.text; autosize(); liveEvaluate(); input.focus(); } } }, ex.label));
  }
}

async function init() {
  wire();
  const [config, destinations] = await Promise.all([api("/api/config"), api("/api/destinations")]);
  state.config = config;
  state.destinations = destinations;
  $("#gate-chip").textContent = config.gate_mode === "full" ? "Gate: rules + Claude" : "Gate: rules only (no API key)";
  const select = $("#destination");
  for (const d of destinations) select.append(el("option", { value: d.id }, d.label));
  select.value = "consumer_sim";
  $("#attest-attorney").append(...config.attorneys.map((a) => el("option", {}, a)));
  $("#attest-matter").append(...config.matters.map((m) => el("option", { value: m.id }, `${m.id} — ${m.name}`)));

  await refreshSessions();
  if (state.sessions.length && state.sessions[0].messages.length === 0) await loadSession(state.sessions[0].id);
  else await newSession();
}

init().catch((e) => toast(`Could not start: ${e.message}`));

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
    row.append(el("button", { class: scenarioFilter === key ? "on" : "", on: { click: () => { scenarioFilter = key; renderScenarioFilters(); renderScenarioGroups(); } } }, label));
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

function narrate({ step, title, body, verdict, expected, actions = [] }) {
  const n = $("#narration");
  n.replaceChildren(
    el("div", { class: "n-head" }, el("span", { class: "n-step" }, step),
      el("button", { class: "icon-btn", "aria-label": "Close", on: { click: endNarration } }, svgIcon('<path d="M6 6l12 12M18 6 6 18"/>'))),
    el("strong", {}, title),
    el("p", {}, body),
  );
  if (verdict) {
    const ok = !expected || verdict.light === expected;
    n.append(el("div", { class: "result" },
      expected ? ["Expected ", pill(expected), " · Got ", pill(verdict.light), ok ? " ✓ matches" : " ✕ differs"] : ["Result ", pill(verdict.light)]));
  }
  const row = el("div", { class: "row" });
  for (const a of actions) row.append(el("button", { class: `btn ${a.primary ? "primary" : ""}`, on: { click: a.run } }, a.label));
  n.append(row);
  n.hidden = false;
  $("#chat-view").classList.add("gated");
}

function endNarration() {
  $("#narration").hidden = true;
  state.tourStep = null;
  if ($("#gate-panel").hidden) $("#chat-view").classList.remove("gated");
}

async function runScenario(id) {
  const data = await api(`/api/scenarios/${id}/load`, { method: "POST" });
  const meta = (scenarioCache || []).find((s) => s.id === id) || {};
  state.session = data.session;
  showChat();
  hideGatePanel();
  renderThread();
  renderTaint();
  refreshSessions();
  $("#destination").value = data.destination;
  $("#input").value = data.action === "export" ? "" : data.input;
  autosize();

  const next = nextScenarioAction(id);
  let verdict;
  let body;
  if (data.action === "export") {
    const res = await doExport(data.export_target, data.input);
    verdict = res && res.verdict;
    body = `This chat's earlier turns are loaded. The AI's reply is exported to "${destById(data.export_target).label}". ${data.notes}`;
  } else {
    verdict = await api("/api/evaluate", { method: "POST", body: { session_id: state.session.id, destination_id: data.destination, text: data.input, mode: "send" } });
    showVerdict(verdict, data.input);
    body = data.notes;
    if (data.attestation) {
      $("#attest-attorney").value = data.attestation.attorney;
      $("#attest-matter").value = data.attestation.matter_id;
      body += ` Press Send, then "Attest and send" (pre-filled: ${data.attestation.attorney}, ${data.attestation.matter_id}).`;
    } else if (verdict.light !== "green") {
      body += " Press Send to see what the gate does.";
    }
  }
  if (verdict) showVerdict(verdict, data.input);
  openDrawer();
  $("#composer-wrap").prepend($("#narration"));
  narrate({
    step: `Scenario ${id} · ${meta.category_name || ""}`,
    title: meta.title || id,
    body,
    verdict,
    expected: data.expected_light,
    actions: [
      { label: "All scenarios", run: () => { endNarration(); showScenarios(); } },
      ...(next ? [{ label: `Next: ${next.id} →`, primary: true, run: () => runScenario(next.id) }] : []),
    ],
  });
}

function nextScenarioAction(id) {
  if (!scenarioCache) return null;
  const i = scenarioCache.findIndex((s) => s.id === id);
  return i >= 0 && i < scenarioCache.length - 1 ? scenarioCache[i + 1] : null;
}

// ---------- guided tour (the 2-minute demo script) ----------

const ADVICE = EXAMPLES[0].text;

const TOUR = [
  {
    title: "Counsel's advice → consumer chatbot",
    body: "A business user pastes the Associate GC's advice into a consumer AI. The light reads it as likely privileged; the destination is exposed (consumer terms let the provider disclose data). Likely × exposed = Blocked. This is the Heppner pattern (WV-01). The drawer on the right shows each step of the reasoning.",
    async run() {
      await newSession();
      $("#destination").value = "consumer_sim";
      $("#input").value = ADVICE; autosize();
      const res = await send();
      return res && res.verdict;
    },
    expected: "red",
  },
  {
    title: "Same text → counsel-directed workspace",
    body: "Switch to a workspace with enterprise terms and documented counsel direction. It is protected, so the same content is Clear (KV-01, the Kovel theory, untested for AI). Because privileged content entered this chat, the session is now tainted: see the badge at top right.",
    async run() {
      hideGatePanel();
      $("#destination").value = "counsel_workspace";
      $("#input").value = ADVICE; autosize();
      const res = await send();
      return res && res.verdict;
    },
    expected: "green",
  },
  {
    title: "Enterprise AI without counsel direction → review",
    body: "Now ask for a reply in an enterprise AI that has confidentiality terms but no counsel direction. The tainted session makes it likely × partial = Review needed. Press Send, then choose \"Attest and send\" in the dialog (pre-filled: Dana Ruiz, BW-COM-2026-031). That records counsel direction and upgrades the destination to protected.",
    async run() {
      $("#destination").value = "enterprise_no_counsel";
      $("#attest-attorney").value = "Dana Ruiz";
      $("#attest-matter").value = "BW-COM-2026-031";
      const text = "Draft a short reply to Kestrel holding the indemnity cap at 2x annual fees.";
      $("#input").value = text; autosize();
      const verdict = await api("/api/evaluate", { method: "POST", body: { session_id: state.session.id, destination_id: "enterprise_no_counsel", text, mode: "send" } });
      showVerdict(verdict, text);
      return verdict;
    },
    expected: "yellow",
  },
  {
    title: "Export an AI summary → team shared space",
    body: "Ask the AI to summarize, then export its reply to a shared space everyone can read. The summary has no names or labels, but it was derived from privileged advice, so it inherits the session's taint (TT-01). Likely × exposed = Blocked.",
    async run() {
      $("#yellow-modal").close();
      if (!state.session.counsel_direction) {
        await send({ attestation: { attorney: "Dana Ruiz", matter_id: "BW-COM-2026-031" } });
      }
      $("#input").value = "Summarize this for me."; autosize();
      await send();
      const res = await doExport("team_shared_space");
      return res && res.verdict;
    },
    expected: "red",
  },
  {
    title: "The privilege log",
    body: "Every decision was logged: light, action, rule IDs, element scores, attesting attorney, matter, and a SHA-256 hash of the content, never the text itself. Export CSV produces a privilege log counsel can review.",
    async run() { await showAudit(); return null; },
  },
];

async function startTour(i = 0) {
  state.tourStep = i;
  const step = TOUR[i];
  showChat();
  closeDrawer();
  let verdict = null;
  try { verdict = await step.run(); } catch (e) { toast(e.message); }
  if (verdict && i < 4) openDrawer();
  const narrateTarget = () => narrate({
    step: `Guided tour · step ${i + 1} of ${TOUR.length}`,
    title: step.title,
    body: step.body,
    verdict,
    expected: step.expected,
    actions: [
      ...(i > 0 ? [{ label: "Restart", run: () => startTour(0) }] : []),
      i < TOUR.length - 1
        ? { label: "Next step →", primary: true, run: () => startTour(i + 1) }
        : { label: "Finish", primary: true, run: () => { endNarration(); $("#composer-wrap").prepend($("#narration")); showChat(); } },
    ],
  });
  if (i === TOUR.length - 1) {
    // The log is its own page; show the narration there too.
    narrateTarget();
    $("#audit-view").prepend($("#narration"));
  } else {
    $("#composer-wrap").prepend($("#narration"));
    narrateTarget();
  }
}
