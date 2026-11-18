// Privileged test bench. Vanilla JS, no build step.
"use strict";

const $ = (sel) => document.querySelector(sel);
const LABELS = { green: "Clear", yellow: "Review needed", red: "Blocked", idle: "Waiting", checking: "Checking…" };
const PROTECTED_DEST = "counsel_workspace";
// Button → popover pairs, opened and closed together by wireMenus().
const MENUS = [["#plus-btn", "#plus-menu"], ["#setup-context", "#setup-menu"], ["#examples-btn", "#examples"], ["#user-btn", "#user-menu"]];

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
  user: null,         // { name, title, role: "attorney" | "employee" }
};
const isAttorney = () => state.user?.role === "attorney";
// Online (D-056): everyone has their own account and is only themselves. No switching, no roster edits.
const isHosted = () => !!state.config?.hosted;

// ---------- helpers ----------

async function api(path, opts = {}) {
  let res;
  try {
    res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined,
    });
  } catch (_) {
    throw new Error("Can't reach the Privileged server. Is it running?");
  }
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch (_) { /* not JSON */ }
    // Online (D-056): an expired sign-in, or a removed account, goes back to the sign-in page.
    if (res.status === 401 && detail === "Sign in first.") location.href = "/signin";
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

/** Open a window and focus the window itself, so no button shows a focus ring on open. */
function openModal(dialog) {
  if (!dialog.open) dialog.showModal();
  dialog.tabIndex = -1;
  dialog.focus({ preventScroll: true });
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
  const node = el("div", { class: `toast ${kind}` }, el("span", { class: "ti", "aria-hidden": "true" }), el("span", { class: "tt" }, msg));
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
  return el("span", { class: `pill ${light}` }, LABELS[light]);
}

function setInput(text) {
  $("#input").value = text;
  autosize();
}

// ---------- light + drawer ----------

function setLight(stateName) {
  const light = $("#light");
  light.dataset.state = stateName;
  $("#light-label").textContent = ["green", "yellow", "red", "checking"].includes(stateName) ? LABELS[stateName] : "";
  light.setAttribute("aria-label", `Privilege light: ${LABELS[stateName]}. Open details.`);
}

function showVerdict(verdict, text) {
  state.verdict = verdict;
  state.verdictText = text;
  setLight(verdict.light);
  renderDrawer();
}

const SHORT = { green: "Clear", yellow: "Review", red: "Blocked" };
const ELEMENT_NAMES = { "AC-01": "Counsel involved", "AC-02": "Confidential", "AC-03": "Legal advice", "WP-01": "Work product" };

/** The decision matrix as a small framed grid; this message's cell is tinted and ringed. */
function matrixWidget(level, tier) {
  const levels = ["none", "possible", "likely"];
  const tiers = ["protected", "partial", "exposed"];
  const m = { none: ["green", "green", "green"], possible: ["green", "yellow", "yellow"], likely: ["green", "yellow", "red"] };
  const hitLight = m[level]?.[tiers.indexOf(tier)];
  return el("div", { class: "matrix-wrap" },
    el("table", { class: "matrix", "aria-label": "Decision matrix" },
      el("tr", {}, el("th", { class: "corner" }, "Content"), tiers.map((t) => el("th", { class: t === tier ? "on" : "" }, t))),
      levels.map((lv) => el("tr", {}, el("th", { class: `rowh${lv === level ? " on" : ""}` }, lv),
        tiers.map((t, i) => {
          const light = m[lv][i];
          const hit = lv === level && t === tier;
          return el("td", { class: `${light}${hit ? " hit" : ""}` }, el("i", { "aria-hidden": "true" }), SHORT[light]);
        })))),
    hitLight ? el("p", { class: "matrix-cap" }, "This message: ", el("b", {}, level), " content at a ", el("b", {}, tier), " destination → ", el("b", { class: hitLight }, LABELS[hitLight]), ".") : null);
}

async function compareWidget(text, onPick) {
  const box = el("div", { class: "compare" });
  try {
    const rows = await api("/api/compare", { method: "POST", body: { session_id: state.session.id, destination_id: currentDest(), text } });
    for (const r of rows) {
      const current = r.destination_id === currentDest();
      box.append(el("button", {
        class: current ? "current" : "",
        title: current ? r.label : `Switch to ${r.label}`,
        on: { click: () => onPick(r.destination_id) },
      }, el("span", { class: "cmp-label" }, el("b", {}, r.label), el("small", {}, current ? `${r.tier} · current` : r.tier)), pill(r.light)));
    }
  } catch (e) { box.append(el("span", { class: "muted small" }, "Comparison unavailable.")); }
  return box;
}

/** The verdict's explanation without rule IDs: those are under Technical details. */
function plainExplanation(v) {
  return v.explanation.replace(/\s*\((?:(?:[A-Z]{2}-\d{2})(?:, |; )?)+[^)]*\)/g, "");
}

/** The chat's matter, for the header (Harvey shows "Set client matter" here). */
function matterLabel() {
  const id = state.session?.matter_id;
  if (!id) return "No client matter";
  const m = state.config.matters.find((x) => x.id === id);
  return m ? `${m.short || m.name} · ${id}` : id;
}

function renderMatter() {
  $("#topbar-matter").textContent = $("#chat-view").hidden ? "" : matterLabel();
}

/** Key facts about this chat, as a small label/value list. */
function propertiesSection() {
  const dest = destById(currentDest()) || {};
  const rows = [
    ["Destination", dest.label || "—"],
    ["Model", dest.model_label || "—"],
    ["Protection", TIER_WORDS[dest.tier] ? TIER_WORDS[dest.tier][0].toUpperCase() + TIER_WORDS[dest.tier].slice(1) : "—"],
    ["Matter", matterLabel()],
    ["Counsel direction", state.session?.counsel_direction ? `Confirmed by ${state.session.attesting_attorney}` : "Not confirmed"],
    ["This chat", state.session && state.session.taint !== "none" ? "Contains privileged material" : "Nothing privileged yet"],
    ["Check", state.config.gate_mode === "full" ? "Rules and Claude" : "Rules only"],
  ];
  return el("section", { class: "props" }, el("h3", {}, "Properties"),
    el("dl", {}, rows.map(([k, val]) => [el("dt", {}, k), el("dd", {}, val)])));
}

function renderDrawer() {
  const body = $("#drawer-body");
  body.replaceChildren();
  const v = state.verdict;
  if (!v) {
    body.append(emptyState("light", "Nothing to explain yet", "Start typing and the reasoning behind the light appears here."), propertiesSection());
    return;
  }
  const dest = destById(v.destination_id) || {};

  // 1. The decision, in plain terms.
  body.append(el("section", { class: "dr-summary" },
    el("div", { class: "dr-decision" }, pill(v.light), el("span", {}, dest.label || v.destination_id)),
    el("p", {}, plainExplanation(v))));

  // 2. When it was just blocked: every way to send it safely.
  if (state.blocked && state.blocked.verdict === v && state.blocked.fixes.length) {
    body.append(el("section", {}, el("h3", {}, "What you can do"), fixList(state.blocked.fixes)));
  }

  // 3. Why, in plain sentences quoting the words that triggered each reason (rule IDs are under Technical details).
  if (v.light !== "green") {
    const { causes } = blockCauses(v);
    if (causes.length) {
      body.append(el("section", {}, el("h3", {}, "Why"),
        el("ul", { class: "ga-causes plain" }, causes.map((c) => el("li", { title: c.rule },
          c.text, c.quotes ? [": ", c.quotes.slice(0, 2).map((q, i) => [i ? ", " : "", el("q", {}, q)])] : (c.text.endsWith(".") ? "" : "."))))));
    }
  }

  // 3. Counsel release, when the conversation is marked privileged.
  if (state.session && state.session.taint !== "none") {
    const section = el("section", {}, el("h3", {}, "This conversation is marked privileged"),
      el("p", { class: "muted small", style: "margin:0 0 6px" }, "Everything in it is treated as privileged until a lawyer releases it. The release is recorded."));
    if (isAttorney()) {
      const matter = matterSelect("release-matter");
      section.append(el("div", { class: "field-col" }, el("label", { for: "release-matter" }, "Matter"), matter),
        el("button", { class: "btn sm", style: "margin-top:10px", on: { click: async () => {
          try {
            state.session = await api(`/api/sessions/${state.session.id}/release`, { method: "POST", body: { attorney: state.user.name, matter_id: matter.value } });
            renderTaint(); refreshSessions(); toast("Released and recorded.", "ok"); liveEvaluate(true);
          } catch (e) { toast(e.message, "bad"); }
        } } }, `Release as ${state.user.name}`));
    } else {
      section.append(el("button", { class: "btn sm", style: "margin-top:4px", on: { click: async (e) => {
        try {
          await api("/api/reviews", { method: "POST", body: { kind: "release", session_id: state.session.id } });
          e.target.disabled = true; e.target.textContent = "Asked. Waiting for a lawyer";
          toast("A lawyer will see your request in Reviews.", "ok"); refreshReviewCount();
        } catch (err) { toast(err.message, "bad"); }
      } } }, "Ask a lawyer to release it"));
    }
    body.append(section);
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
    scores.append(el("div", { class: "score" },
      el("span", { class: "score-name" }, el("b", {}, ELEMENT_NAMES[k] || k), el("code", {}, k)),
      el("div", { class: "bar" }, el("span", { style: `width:${Math.round(val * 100)}%` })), el("span", { class: "score-val" }, val.toFixed(2))));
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
  body.append(propertiesSection(), tech);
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
    $("#light-label").textContent = "Could not verify";
  }
}

// ---------- sessions + thread ----------

const RECENT_CHATS = 5;

function shortDate(iso) {
  const d = new Date(iso);
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

/** A chat's label. Privileged chats never show their title in shared spaces like the sidebar. */
function chatLabel(s, reveal = false) {
  return s.taint !== "none" && !reveal ? (s.safe_title || `Privileged chat · ${shortDate(s.created_at)}`) : s.title;
}

function sessionRow(s) {
  const active = state.session && s.id === state.session.id;
  const masked = s.taint !== "none";
  return el("div", { class: `session-row${active ? " active" : ""}` },
    el("button", {
      class: `session-item${active ? " active" : ""}${masked ? " masked" : ""}`,
      title: masked ? "Contains privileged material. Title hidden." : s.title,
      on: { click: () => loadSession(s.id) },
    }, el("span", { class: "dot", "data-level": s.taint }),
      masked && s.safe_title
        ? el("span", { class: "t2" },
            el("span", { class: "t" }, s.safe_title.split(" · ")[1] || s.safe_title),
            el("span", { class: "sub" }, `${s.safe_title.split(" · ")[0]} · ${shortDate(s.created_at)}`))
        : el("span", { class: "t" }, chatLabel(s))),
    el("button", { class: "session-del", title: "Delete chat", "aria-label": `Delete chat: ${chatLabel(s)}`, on: { click: (e) => { e.stopPropagation(); deleteChat(s); } } },
      svgIcon('<path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"/>')));
}

async function refreshSessions() {
  state.sessions = await api("/api/sessions");
  // Recent chats only: the open one plus the latest few with messages. The rest live on "All chats".
  const withMessages = state.sessions.filter((s) => s.messages.length);
  let shown = withMessages.slice(0, RECENT_CHATS);
  if (state.session && !shown.some((s) => s.id === state.session.id)) {
    const current = state.sessions.find((s) => s.id === state.session.id);
    if (current) shown = [current, ...shown.slice(0, RECENT_CHATS - 1)];
  }
  $("#session-list").replaceChildren(...shown.map(sessionRow));
  const more = withMessages.length - shown.filter((s) => s.messages.length).length;
  const link = $("#see-all-chats");
  link.hidden = withMessages.length === 0;
  link.textContent = more > 0 ? `See all chats (${withMessages.length})` : "See all chats";
  if (!$("#chats-view").hidden) renderAllChats();
}

/** The All chats page: searchable, privileged titles hidden unless revealed. */
let chatsTab = "all";
function renderAllChats() {
  const reveal = $("#chats-reveal").getAttribute("aria-pressed") === "true";
  const q = $("#chats-search").value.trim().toLowerCase();
  hvTabs($("#chats-tabs"), [["all", "All"], ["privileged", "Privileged"], ["other", "Other"]], chatsTab, (k) => { chatsTab = k; renderAllChats(); });
  const list = state.sessions.filter((s) => s.messages.length)
    .filter((s) => chatsTab === "all" || (chatsTab === "privileged") === (s.taint !== "none"))
    .filter((s) => !q || chatLabel(s, reveal).toLowerCase().includes(q));
  hvTable($("#chats-table"), [{ label: "Name" }, { label: "Messages", cls: "num" }, { label: "Created", cls: "nowrap" }],
    list.map((s) => ({
      cells: [nameCell(s.taint !== "none" && !reveal ? ICON.lock : ICON.chat, chatLabel(s, reveal)),
        String(s.messages.length), shortDate(s.created_at)],
      onOpen: () => loadSession(s.id),
      menu: [["Open", () => loadSession(s.id)], ["Delete", () => deleteChat(s), "danger"]],
    })), q ? emptyState("search", "No chats match", "Try a different search.") : emptyState("chat", "No chats yet", "Start a new chat and it will appear here."));
}
async function showAllChats() {
  $("#chats-reveal").setAttribute("aria-pressed", "false");  // titles are hidden again every time the page opens
  $("#chats-search").value = "";
  await refreshSessions();
  showView("chats-view");
  renderAllChats();
}

/** The chat badge: is this chat's privileged material protected where it's about to go?
 *  Shown only once the chat holds privileged material; it follows the destination. */
function renderTaint() {
  renderMatter();
  const badge = $("#taint-badge");
  const level = state.session?.taint || "none";
  const dest = destById(currentDest());
  // A lawyer's confirmed direction makes an enterprise tool protected for this chat (KV-01).
  let tier = dest?.tier || "exposed";
  if (tier === "partial" && state.session?.counsel_direction) tier = "protected";
  const [tone, text, why] =
    tier === "protected" ? ["protected", "Privileged · protected", `This chat holds privileged material, and ${dest?.label || "this tool"} keeps it protected.`]
    : tier === "partial" ? ["partial", "Privileged · partly protected", `This chat holds privileged material. ${dest?.label || "This tool"} is confidential, but no lawyer has directed its use.`]
    : level === "likely" ? ["exposed", "Not protected", `This chat holds privileged material, and ${dest?.label || "this tool"} can disclose what it's sent.`]
    : ["partial", "May not be protected", `This chat may hold privileged material, and ${dest?.label || "this tool"} can disclose what it's sent.`];
  badge.dataset.level = level;
  badge.dataset.tone = tone;
  badge.title = `${why} Click for details.`;
  $("#taint-text").textContent = text;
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
  $("#topbar-title").textContent = state.session && state.session.title !== "New chat" ? chatLabel(state.session, true) : "Privileged";
  scrollToEnd();
}

function messageNode(m) {
  const dest = destById(m.destination_id);
  const node = el("div", { class: `msg ${m.role}` },
    m.role === "assistant" ? el("span", { class: "msg-mark", "aria-hidden": "true" }, el("i"), el("i"), el("i")) : null,
    el("div", { class: "bubble" }, m.role === "assistant" ? renderMarkdown(m.text) : m.text));
  const meta = el("div", { class: "msg-meta" });
  if (m.role === "user") {
    meta.append(`Sent to ${dest ? dest.label : m.destination_id}`);
  } else {
    const actions = el("div", { class: "msg-actions" });
    actions.append(el("button", { class: "export-btn", on: { click: (ev) => { ev.stopPropagation(); toggleExportMenu(actions, m.text); } } },
      svgIcon('<path d="M12 3v12M7 8l5-5 5 5"/><path d="M5 15v4h14v-4"/>'), "Export"));
    meta.append(actions);
    if (m.level !== "none") meta.append(el("span", { title: "Written from privileged material in this chat, so it is treated as privileged too (TT-01)" },
      m.level === "likely" ? "· treated as privileged" : "· possibly privileged"));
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
  const dest = destById(targetId) || { label: targetId };
  // Show the card at once, in a checking state, so the click always gets an answer (D-053).
  const notice = el("div", { class: "notice xc checking", role: "status" },
    el("span", { class: "xc-icon", "aria-hidden": "true" }, el("span", { class: "xc-spin" })),
    el("p", { class: "xc-text" }, el("b", {}, `Export to ${dest.label}`), el("span", {}, " · checking…")));
  $("#thread").append(notice);
  $("#chat-view").classList.remove("is-empty");
  scrollToEnd();
  try {
    if (!text) {
      const replies = (state.session.messages || []).filter((m) => m.role === "assistant");
      text = replies.length ? replies[replies.length - 1].text : "";
    }
    const res = await api(`/api/sessions/${state.session.id}/export`, { method: "POST", body: { target_destination_id: targetId, text } });
    const v = res.verdict;
    showVerdict(v, text);
    const outcome = res.allowed ? "exported." : v.light === "red" ? "blocked. This could waive privilege." : "held for review.";
    const icon = v.light === "green" ? '<path d="m5 12 5 5 9-10"/>' : '<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5M12 16.5v.01"/>';
    notice.className = `notice xc ${v.light}`;
    notice.replaceChildren(
      el("span", { class: "xc-icon", "aria-hidden": "true" }, svgIcon(icon)),
      el("p", { class: "xc-text" }, el("b", {}, `Export to ${dest.label}`), " ", outcome),
      el("button", { class: "btn ghost sm", on: { click: () => { showVerdict(v, text); openDrawer(); } } }, "Why?"));
    // The composer's light goes back to judging what's in the box; the card keeps the export's verdict.
    liveEvaluate(true);
    state.lastOutcome = { kind: "export", res };
    state.events++;
    return res;
  } catch (e) { notice.remove(); toast(e.message); }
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
    openModal(modal);
    $("#confirm-cancel").focus();
  });
}

async function deleteChat(s) {
  const ok = await confirmDialog({
    title: "Delete this chat?",
    body: `“${chatLabel(s)}” and its messages and context will be removed. The privilege log keeps its entries (hashes only, never the text).`,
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

/** The "thinking" line under a sent message: soft shimmering words that step through the
 *  checks and then the reply. stop() resolves after a short minimum, so it never flickers. */
function thinking(dest, modelName = null) {
  const model = dest?.type === "local" ? `Asking ${dest.model} on this device` : modelName ? `Asking ${modelName}` : "Asking the model";
  const steps = ["Reading your message", "Checking who's involved", "Looking for legal advice", "Checking confidentiality",
    "Reviewing the destination's terms", "Checking what this chat already holds", model, "Drafting a reply", "Checking the reply"];
  const word = el("span", { class: "think-word" }, steps[0]);
  const node = el("div", { class: "msg assistant thinking", role: "status", "aria-live": "polite" }, el("div", { class: "think-line" }, word));
  const started = performance.now();
  let i = 0;
  const timer = setInterval(() => {
    if (i >= steps.length - 1) return;  // stay on the last step until the answer arrives
    i += 1;
    word.classList.add("out");
    setTimeout(() => { word.textContent = steps[i]; word.classList.remove("out"); }, 180);
  }, 950);
  const settle = async () => {
    const left = 1400 - (performance.now() - started);
    if (left > 0) await new Promise((r) => setTimeout(r, left));
    clearInterval(timer);
    node.classList.add("settling");  // fade out in place
    await new Promise((r) => setTimeout(r, 220));
  };
  return {
    node,
    settle,
    async stop() { await settle(); node.remove(); },
  };
}

/** Inline Markdown (code, bold, italics) as DOM nodes. Text is only ever text, never HTML. */
function mdInline(text) {
  const out = [];
  const re = /(`[^`\n]+`|\*\*[^*\n]+\*\*|__[^_\n]+__|\*[^*\s\n][^*\n]*\*|(?<![\w])_[^_\s\n][^_\n]*_(?![\w]))/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const t = m[0];
    if (t.startsWith("`")) out.push(el("code", {}, t.slice(1, -1)));
    else if (t.startsWith("**") || t.startsWith("__")) out.push(el("strong", {}, mdInline(t.slice(2, -2))));
    else out.push(el("em", {}, mdInline(t.slice(1, -1))));
    last = m.index + t.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

/** A model's reply rendered from basic Markdown: paragraphs, headings, bulleted and numbered
 *  lists, line breaks, bold, italics and inline code. Built from DOM nodes, so a reply can't
 *  inject markup; anything unsupported stays as plain text. */
function renderMarkdown(text) {
  const frag = document.createDocumentFragment();
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  let para = [], list = null;
  const flushPara = () => {
    if (!para.length) return;
    const p = el("p");
    para.forEach((line, i) => { if (i) p.append(el("br")); p.append(...mdInline(line)); });
    frag.append(p); para = [];
  };
  const flushList = () => { if (list) { frag.append(list); list = null; } };
  for (const raw of lines) {
    const line = raw.trimEnd();
    const bullet = line.match(/^\s*[-*•+]\s+(.*)$/);
    const numbered = line.match(/^\s*(\d+)[.)]\s+(.*)$/);
    const heading = line.match(/^\s*(#{1,4})\s+(.*)$/);
    if (bullet || numbered) {
      flushPara();
      const tag = bullet ? "ul" : "ol";
      if (!list || list.tagName.toLowerCase() !== tag) {
        flushList();
        list = el(tag, numbered && numbered[1] !== "1" ? { start: numbered[1] } : {});
      }
      list.append(el("li", {}, mdInline(bullet ? bullet[1] : numbered[2])));
    } else if (heading) {
      flushPara(); flushList();
      frag.append(el(heading[1].length <= 2 ? "h4" : "h5", { class: "md-h" }, mdInline(heading[2])));
    } else if (!line.trim()) {
      flushPara(); flushList();
    } else {
      // A wrapped line right after a list item continues that item.
      if (list && /^\s{2,}/.test(raw)) { list.lastChild.append(" ", ...mdInline(line.trim())); continue; }
      flushList();
      para.push(line);
    }
  }
  flushPara(); flushList();
  return frag;
}

/** Reveal an answer a few words at a time, finishing within ~1.8 s however long it is.
 *  The formatted answer is laid out first and its words revealed in order, so nothing reflows
 *  and no raw Markdown ever shows. */
async function streamInto(bubble, text) {
  bubble.replaceChildren(renderMarkdown(text));
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  // Wrap each run of words in a hidden span, in reading order.
  const chunks = [];
  const walker = document.createTreeWalker(bubble, NodeFilter.SHOW_TEXT);
  const texts = [];
  while (walker.nextNode()) texts.push(walker.currentNode);
  for (const node of texts) {
    const frag = document.createDocumentFragment();
    for (const part of node.textContent.split(/(\s+)/)) {
      if (!part) continue;
      if (/^\s+$/.test(part)) { frag.append(part); continue; }
      const span = el("span", { class: "sc" }, part);
      chunks.push(span);
      frag.append(span);
    }
    node.replaceWith(frag);
  }
  const perTick = Math.max(1, Math.ceil(chunks.length / 90));
  const scroller = $("#scroll");
  for (let i = 0; i < chunks.length; i += perTick) {
    if (!bubble.isConnected) return;  // the user moved to another chat
    chunks.slice(i, i + perTick).forEach((c) => c.classList.add("on"));
    const nearBottom = scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 120;
    if (nearBottom) scrollToEnd();
    await new Promise((r) => setTimeout(r, 20));
  }
}

/** Title and empty-state for the current chat (what renderThread sets besides the messages). */
function threadChrome() {
  $("#chat-view").classList.toggle("is-empty", !(state.session?.messages || []).length);
  $("#topbar-title").textContent = state.session && state.session.title !== "New chat" ? chatLabel(state.session, true) : "Privileged";
}

async function send(extra = {}) {
  const text = $("#input").value;
  if (!text.trim() || !state.session) return;
  $("#send").disabled = true;
  setLight("checking");
  // Show the message and the thinking stream straight away; both go if it isn't sent.
  const wasEmpty = $("#chat-view").classList.contains("is-empty");
  const pending = el("div", { class: "msg user enter pending-msg" }, el("div", { class: "bubble" }, text));
  const choice = destById(currentDest())?.type === "local" ? null : composerModel();
  const think = thinking(destById(currentDest()), choice ? shortModel(modelLabel(choice.provider, choice.id)) : null);
  $("#chat-view").classList.remove("is-empty");
  $("#thread").append(pending, think.node);
  setInput("");  // it's on its way; it comes back below if it's held or blocked
  scrollToEnd();
  const clearPending = async () => { await think.stop(); pending.remove(); $("#chat-view").classList.toggle("is-empty", wasEmpty && !state.session.messages.length); };
  try {
    let res;
    try {
      res = await api("/api/chat", {
        method: "POST",
        body: { session_id: state.session.id, destination_id: currentDest(), text,
          ...(choice ? { model: choice } : {}), effort: composer.effort, ...extra },
      });
    } catch (err) {
      await clearPending();
      setInput(text);  // nothing was sent: give the text back
      throw err;
    }
    if (!res.sent) {
      await clearPending();
      setInput(text);  // held or blocked: the text stays in the box for the fixes
    }
    showVerdict(res.verdict, text);
    if (res.sent) {
      hideGatePanel();
      $("#yellow-modal").close();
      // Online, a model on the visitor's computer answers here, in the browser (D-054); the
      // server already decided, and records the reply so the chat and its taint stay complete.
      if (res.reply_mode === "browser" && res.local_request) {
        const reply = await browserModelReply(res.local_request);
        await api(`/api/sessions/${state.session.id}/reply`, { method: "POST", body: { destination_id: currentDest(), text: reply } });
      }
      // Hand off: the thinking line fades out where it is, the answer streams in its place,
      // then its footer (Export, privilege note) fades in. Nothing else in the thread moves.
      const fresh = await api(`/api/sessions/${state.session.id}`);
      await think.settle();
      state.session = fresh;
      const [userMsg, botMsg] = fresh.messages.slice(-2);
      pending.replaceWith(messageNode(userMsg));
      const answer = messageNode(botMsg);
      const bubble = answer.querySelector(".bubble");
      const meta = answer.querySelector(".msg-meta");
      bubble.textContent = "";
      meta.classList.add("meta-hidden");
      answer.classList.add("answering");
      think.node.replaceWith(answer);
      threadChrome();
      renderTaint();
      refreshSessions();
      await streamInto(bubble, botMsg.text);
      answer.classList.remove("answering");
      meta.classList.remove("meta-hidden");
      const notes = { attested_sent: "Counsel direction confirmed and logged.", redacted_sent: "Redacted text sent.",
        override_sent: isAttorney() ? "Sent. Your reason was recorded in the privilege log." : "Sent. Your reason was recorded, and a lawyer will look at it." };
      if (res.action_taken === "override_sent") refreshReviewCount();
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
  $("#yellow-lead").textContent = v.destination_tier === "partial"
    ? "This may be privileged, and this tool isn't fully protected without counsel's direction."
    : "This may be privileged, and this tool can't keep it confidential.";
  $("#yellow-explanation").textContent = plainExplanation(v);
  $("#yellow-modal .modal-why").open = false;
  // Attestation only helps where it can upgrade the tier (partial → protected).
  const canAttest = v.destination_tier === "partial";
  $("#choice-attest").hidden = !canAttest || !isAttorney();
  $("#choice-ask").hidden = !canAttest || isAttorney();
  if (isAttorney()) $("#attest-sub").textContent = `As ${state.user.name}, you confirm this use of AI is at your direction. It's logged.`;
  $("#choice-switch").hidden = canAttest || currentDest() === PROTECTED_DEST;
  const err = $("#attest-error");
  err.hidden = !res.attestation_error;
  err.textContent = res.attestation_error || "";
  // Redaction is offered only when it leaves something worth sending.
  $("#yellow-redaction").textContent = v.suggested_redaction || "";
  $("#yellow-redaction").hidden = !v.redaction_useful;
  $("#do-redact").hidden = !v.redaction_useful;
  $("#choice-redact").hidden = !v.redaction_useful;  // nothing useful left: don't offer it at all
  coachModalHint();
  openModal(modal);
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
    if (m.length) causes.push({ rule: "MK-01", text: "It's labeled privileged (a label alone isn't decisive)", quotes: m });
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
      light: MATRIX[v.content_level][tier], label: "Move to new chat", short: "Move to a new chat",
      run: async () => { hideGatePanel(); await newSession(); setInput(text); liveEvaluate(); toast("Moved to a new chat. Review the light, then send.", "ok"); } });
  }
  if (counsel) fixes.push({ key: "counsel", icon: '<path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/>', title: `Send it to ${counsel.label}`,
    desc: "Enterprise terms and documented counsel direction make it protected. Counsel can see it there.",
    light: "green", label: "Send there", short: "Use legal matter workspace",
    run: async () => { hideGatePanel(); setDestination(counsel.id); await send(); } });
  if (local) fixes.push({ key: "local", icon: '<rect x="4" y="5" width="16" height="11" rx="2"/><path d="M8 20h8M12 16v4"/>', title: `Send it to ${local.model} on this device`,
    desc: "The model runs on your computer, so nothing is disclosed to anyone.",
    light: "green", label: "Send there", short: `Use ${local.model}`,
    run: async () => { hideGatePanel(); setDestination(local.id); await send(); } });
  if (v.redaction_useful) fixes.push({ key: "redact", icon: '<path d="M4 7h16M4 12h10M4 17h7"/>', title: "Send it without the privileged parts",
    desc: "Removes counsel's identity and advice and keeps the rest. It's checked again before sending.",
    light: null, label: "Send redacted", short: "Send without the privileged parts",
    run: async () => { hideGatePanel(); setInput(v.suggested_redaction); await send({ redaction_applied: true }); } });
  return fixes;
}

/** Blocked: one quiet line attached to the top of the composer (D-053): what happened, the best
 *  fix, and "Why?". The reasons, the quoted words and every other option live in the side panel. */
function showRedPanel(verdict, text) {
  const panel = $("#gate-panel");
  const fixes = blockFixes(verdict, text);
  state.blocked = { verdict, text, fixes };
  const best = fixes[0];
  panel.replaceChildren(
    el("span", { class: "bc-icon", "aria-hidden": "true" }, svgIcon('<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5M12 16.5v.01"/>')),
    el("p", { class: "bc-title" }, el("b", {}, "Not sent."), " This could waive privilege."),
    best ? el("button", { class: "btn primary sm", on: { click: best.run } }, best.short || best.label) : null,
    el("button", { class: "btn ghost sm", on: { click: () => { renderDrawer(); openDrawer(); } } }, "Why?"),
    el("button", { class: "icon-btn bc-close", "aria-label": "Dismiss", title: "Dismiss", on: { click: hideGatePanel } }, svgIcon('<path d="M6 6l12 12M18 6 6 18"/>')));
  panel.setAttribute("role", "alert");
  panel.classList.remove("leaving");
  panel.hidden = false;
  $("#chat-view").classList.add("gated");
  $("#composer-wrap").classList.add("blocked");
  if (drawerIsOpen()) renderDrawer();
}

/** Every way to send it safely, for the side panel. */
function fixList(fixes) {
  return el("div", { class: "fixes" }, fixes.map((f, i) => el("div", { class: "fix" },
    el("div", { class: "fix-main" }, el("div", { class: "fix-title" }, f.title), el("div", { class: "fix-desc" }, f.desc)),
    el("button", { class: `btn${i === 0 ? " primary" : ""} sm`, on: { click: f.run } }, f.label))));
}

const TIER_WORDS = { protected: "protected", partial: "partly protected", exposed: "not protected" };

function markTab(e) {
  e.currentTarget.parentElement.querySelectorAll("button").forEach((b) => b.setAttribute("aria-selected", String(b === e.currentTarget)));
}

/** Fades the line out before hiding it, so it never just blinks away. */
function hideGatePanel() {
  const panel = $("#gate-panel");
  state.blocked = null;
  $("#chat-view").classList.remove("gated");
  $("#composer-wrap").classList.remove("blocked");
  if (panel.hidden) return;
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) { panel.hidden = true; return; }
  panel.classList.add("leaving");
  panel.addEventListener("animationend", function done(e) {
    if (e.target !== panel) return;
    panel.removeEventListener("animationend", done);
    if (panel.classList.contains("leaving")) { panel.hidden = true; panel.classList.remove("leaving"); }
  });
}

// ---------- audit ----------

let auditTab = "all";
let auditRows = [];
async function showAudit() {
  auditRows = await api("/api/audit");
  $("#audit-search").value = "";
  showView("audit-view");
  renderAudit();
}

function renderAudit() {
  hvTabs($("#audit-tabs"), [["all", "All"], ["red", "Blocked"], ["yellow", "Review needed"], ["green", "Clear"]], auditTab, (k) => { auditTab = k; renderAudit(); });
  const q = $("#audit-search").value.trim().toLowerCase();
  const rows = auditRows.filter((r) => auditTab === "all" || r.light === auditTab).filter((r) => {
    if (!q) return true;
    const hay = `${r.action_taken} ${r.rule_ids} ${r.attesting_attorney || ""} ${r.matter_id || ""} ${destById(r.destination_id)?.label || r.destination_id} ${r.session_id}`.toLowerCase();
    return q.split(/\s+/).every((w) => hay.includes(w));
  });
  const time = (iso) => new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
  const rules = (ids) => { const list = (ids || "").split(" ").filter(Boolean); return list.length ? list.slice(0, 2).join(", ") + (list.length > 2 ? ` +${list.length - 2}` : "") : "—"; };
  hvTable($("#audit-table"), [{ label: "Decision" }, { label: "Light", cls: "nowrap" }, { label: "Rules", cls: "nowrap hide-md" }, { label: "When", cls: "nowrap" }],
    rows.map((r) => {
      const dest = destById(r.destination_id)?.label || (r.destination_id === "-" ? null : r.destination_id);
      const who = r.attesting_attorney ? `${r.attesting_attorney}${r.matter_id ? `, ${r.matter_id}` : ""}` : null;
      const why = r.override_reason ? state.config.override_reasons[r.override_reason] || r.override_reason : r.redaction_applied ? "Redacted" : null;
      return {
        cells: [nameCell(ICON.log, r.action_taken.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase()), [dest, who, why].filter(Boolean).join(" · ")),
          lightCell(r.light), el("span", { title: r.rule_ids }, rules(r.rule_ids)), el("span", { title: r.timestamp }, time(r.timestamp))],
        title: `Fingerprint ${r.content_sha256}`,
      };
    }), q || auditTab !== "all" ? emptyState("search", "No entries match", "Try a different search or filter.") : emptyState("log", "No decisions yet", "Every decision the gate makes is recorded here."));
}

function showView(id) {
  for (const v of ["chat-view", "audit-view", "scenarios-view", "tour-view", "learn-view", "chats-view", "reviews-view", "people-view"]) $("#" + v).hidden = v !== id;
  // The header names the page; chat-only items (the taint badge) show only in chat.
  // List pages carry their own serif title, so the bar stays empty there (as in Harvey).
  const titles = { "audit-view": "", "scenarios-view": "", "tour-view": "Guided tour", "learn-view": "", "chats-view": "", "reviews-view": "", "people-view": "" };
  $("#topbar-title").textContent = id in titles ? titles[id] : (state.session && state.session.title !== "New chat" ? state.session.title : "Privileged");
  $("#taint-badge").hidden = id !== "chat-view";
  $("#toggle-panel").hidden = id !== "chat-view";
  renderMatter();
  document.body.dataset.view = id; // lets the coach dock out of the way on full pages
}
function showChat() { showView("chat-view"); }

// ---------- pages: one pattern for every list (D-034) ----------

const EMPTY_ICON = {
  bell: '<path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15z"/><path d="M10 20a2 2 0 0 0 4 0"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  light: '<rect x="8" y="3" width="8" height="18" rx="4"/><circle cx="12" cy="8" r="1.4"/><circle cx="12" cy="12" r="1.4"/><circle cx="12" cy="16" r="1.4"/>',
  chat: '<path d="M5 5h14v10H9l-4 4z"/>',
  log: '<path d="M8 4h11v16H8zM5 4v16"/><path d="M11 9h5M11 13h5"/>',
};

/** Harvey-style empty state: an outline icon, a short title, one quiet sentence. */
function emptyState(icon, title, text) {
  return el("div", { class: "empty-note" }, svgIcon(EMPTY_ICON[icon] || EMPTY_ICON.bell), el("b", {}, title), text ? el("p", {}, text) : null);
}

/** Pill tabs (All / Private / Shared style). */
function hvTabs(container, items, current, onPick) {
  container.replaceChildren(...items.map(([key, label]) => el("button", {
    class: "hv-tab", role: "tab", type: "button", "aria-selected": String(key === current),
    on: { click: () => onPick(key) } }, label)));
}

/** A table with a soft header row and hairline rows. Each row: { cells: [...], onOpen?, menu? }. */
function hvTable(table, columns, rows, empty) {
  const head = el("thead", {}, el("tr", {}, columns.map((c) => el("th", { class: c.cls || "" }, c.label)), el("th", { class: "hv-menu-col" })));
  const body = el("tbody", {}, rows.length ? rows.map((r) => {
    const tr = el("tr", { class: r.onOpen ? "clickable" : "", tabindex: r.onOpen ? "0" : null, title: r.title || null,
      on: r.onOpen ? { click: (e) => { if (!e.target.closest("button, a, .menu")) r.onOpen(); },
                       keydown: (e) => { if (e.key === "Enter") r.onOpen(); } } : {} },
      r.cells.map((cell, i) => el("td", { class: columns[i].cls || "" }, cell)),
      el("td", { class: "hv-menu-col" }, r.menu ? rowMenu(r.menu) : null));
    return tr;
  }) : el("tr", { class: "hv-empty" }, el("td", { colspan: columns.length + 1 }, typeof empty === "string" ? emptyState("search", empty) : empty)));
  table.replaceChildren(head, body);
}

/** The light as a small dot and a word: quieter than a pill in a table. */
function lightCell(light) {
  if (!LABELS[light] || light === "idle") return el("span", { class: "muted" }, "—");
  return el("span", { class: `lt ${light}` }, el("i", { "aria-hidden": "true" }), LABELS[light]);
}

/** A name cell with a small leading icon. */
function nameCell(iconPath, title, sub) {
  return el("span", { class: "hv-name" }, svgIcon(iconPath), el("span", { class: "hv-name-text" }, el("b", {}, title), sub ? el("small", {}, sub) : null));
}

/** The "…" row menu. */
function rowMenu(items) {
  const wrap = el("span", { class: "row-menu" });
  const btn = el("button", { class: "hv-dots", type: "button", "aria-label": "More actions", "aria-haspopup": "menu", on: { click: (e) => {
    e.stopPropagation();
    const open = wrap.querySelector(".menu");
    document.querySelectorAll(".row-menu .menu").forEach((m) => m.remove());
    if (open) return;
    wrap.append(el("div", { class: "menu", role: "menu" }, items.map(([label, fn, cls]) =>
      el("button", { role: "menuitem", class: cls || "", on: { click: (ev) => { ev.stopPropagation(); wrap.querySelector(".menu")?.remove(); fn(); } } }, label))));
  } } }, svgIcon('<circle cx="5" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="19" cy="12" r="1.2"/>'));
  wrap.append(btn);
  return wrap;
}
document.addEventListener("click", (e) => { if (!e.target.closest(".row-menu")) document.querySelectorAll(".row-menu .menu").forEach((m) => m.remove()); });

const ICON = {
  doc: '<path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4M10 12h5M10 16h5"/>',
  chat: '<path d="M5 5h14v10H9l-4 4z"/>',
  lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
  shield: '<path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/>',
  log: '<path d="M8 4h11v16H8zM5 4v16"/><path d="M11 9h5M11 13h5"/>',
};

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
    updateModelLabel();
    hideGatePanel();
    liveEvaluate(true);
  });
  $("#light").addEventListener("click", () => (drawerIsOpen() ? closeDrawer() : openDrawer()));
  $("#taint-badge").addEventListener("click", openDrawer);
  $("#close-drawer").addEventListener("click", closeDrawer);
  $("#theme-toggle").addEventListener("click", toggleTheme);
  labelThemeToggle();
  // Follow the system setting until the user picks one.
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", (ev) => {
    let saved = null;
    try { saved = localStorage.getItem(THEME_KEY); } catch (_) { /* private window */ }
    if (!saved) { document.documentElement.dataset.theme = ev.matches ? "dark" : "light"; labelThemeToggle(); }
  });
  $("#toggle-panel").addEventListener("click", () => { if (drawerIsOpen()) closeDrawer(); else { renderDrawer(); openDrawer(); } });
  $("#new-chat").addEventListener("click", newSession);
  $("#open-audit").addEventListener("click", showAudit);
  $("#open-reviews").addEventListener("click", showReviews);
  $("#gate-chip").addEventListener("click", openKeyModal);
  $("#open-key").addEventListener("click", () => { closeMenus(); openKeyModal(); });
  $("#open-people").addEventListener("click", () => { closeMenus(); showPeople(); });
  $("#open-add-person").addEventListener("click", openAddPerson);
  $("#people-add").addEventListener("click", openAddPerson);
  $("#people-search").addEventListener("input", renderPeople);
  $("#person-form").addEventListener("submit", submitPerson);
  $("#person-cancel").addEventListener("click", () => $("#person-modal").close());
  $("#close-person").addEventListener("click", () => $("#person-modal").close());
  $("#sign-out").addEventListener("click", () => { closeMenus(); signOut(); });
  $("#signin-form").addEventListener("submit", submitSignIn);
  $("#signin-cancel").addEventListener("click", () => $("#signin-modal").close());
  $("#close-signin").addEventListener("click", () => $("#signin-modal").close());
  $("#close-key").addEventListener("click", () => $("#key-modal").close());
  $("#open-scenarios").addEventListener("click", showScenarios);
  $("#open-learn").addEventListener("click", () => showLearn("explainer"));
  for (const b of document.querySelectorAll("[data-hood]")) b.addEventListener("click", () => {
    showLearn("hood");
    document.getElementById(b.dataset.hood).scrollIntoView({ block: "start" });
  });
  setupLearnToc();
  setupFaq();
  $("#open-tour").addEventListener("click", () => showTour(0));
  // Start checking the tour's examples as soon as someone reaches for it.
  for (const ev of ["pointerenter", "focus"]) $("#open-tour").addEventListener(ev, prefetchTour, { once: true });
  $("#see-all-chats").addEventListener("click", showAllChats);
  $("#chats-search").addEventListener("input", renderAllChats);
  $("#chats-reveal").addEventListener("click", (e) => {
    const on = e.currentTarget.getAttribute("aria-pressed") !== "true";
    e.currentTarget.setAttribute("aria-pressed", String(on));
    renderAllChats();
  });
  $("#chats-new").addEventListener("click", () => { newSession(); showChat(); });
  $("#audit-search").addEventListener("input", renderAudit);
  $("#reviews-search").addEventListener("input", renderReviews);
  $("#tour-exit").addEventListener("click", () => { showChat(); });
  $("#tour-back").addEventListener("click", () => { if (tour.i > 0) { tour.i--; renderTourStep(); } });
  $("#tour-next").addEventListener("click", () => { tour.i++; renderTourStep(); });
  $("#scenario-search").addEventListener("input", (e) => { scenarioQuery = e.target.value.trim(); renderScenarioGroups(); });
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
  $("#do-attest").addEventListener("click", () => send({ attestation: { attorney: state.user.name, matter_id: $("#attest-matter").value } }));
  $("#do-ask").addEventListener("click", askLawyer);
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
    select.append(el("optgroup", { label: browserModelsMode() ? "On your computer (Ollama)" : "On this device (Ollama)" }, local.map((d) => el("option", { value: d.id }, d.label))));
  }
  if (current && state.destinations.some((d) => d.id === current)) select.value = current;
}

function updateModelLabel() {
  const d = destById(currentDest());
  if (!d) return;
  renderComposerModel();
  if (state.session) renderTaint();
  $(".dest-picker").dataset.kind = d.type;
  const where = d.type !== "local" ? `${d.tier} destination`
    : browserModelsMode() ? "Runs on your computer · this page talks to it directly" : "Runs on this device · nothing leaves your computer";
  $(".dest-picker").title = `${d.model_label} · ${where}`;
}

async function init() {
  // On phones the sidebar is an overlay: start closed, close after any pick or a tap outside.
  closeSidebarOnNarrow();
  $("#sidebar").addEventListener("click", (e) => { if (e.target.closest(".nav-item, .session-item")) closeSidebarOnNarrow(); });
  $("#scrim").addEventListener("click", () => $("#app").classList.add("sidebar-closed"));
  wire();
  await afterSignIn(await api("/api/me"));
}

async function finishInit() {
  const config = state.config;
  renderGateChip();
  renderDestinationPicker();
  $("#destination").value = "consumer_sim";
  updateModelLabel();
  $("#ask-attorney").append(...config.users.filter((u) => u.role === "attorney").map((u) => el("option", { value: u.name }, `${u.name} · ${u.title}`)));
  $("#attest-matter").append(...config.matters.map((m) => el("option", { value: m.id }, `${m.id} · ${m.name}`)));
  $("#override-reason").append(...Object.entries(config.override_reasons).map(([k, v]) => el("option", { value: k }, v)));

  await refreshSessions();
  if (await openHandoff()) return;
  const empty = state.sessions.find((s) => s.messages.length === 0);
  if (empty) await loadSession(empty.id);
  else await newSession();
}

/** "Open in Privileged" from the browser extension: the held message arrives in a new chat,
 *  set to the Legal matter workspace, ready to check and send. Nothing is sent until you do. */
async function openHandoff() {
  const id = new URLSearchParams(location.search).get("handoff");
  if (!id) return false;
  history.replaceState(null, "", location.pathname);
  try {
    const h = await api(`/api/extension/handoff/${encodeURIComponent(id)}`);
    await refreshSessions();
    await loadSession(h.session_id);
    if (destById(h.destination_id)) setDestination(h.destination_id);
    setInput(h.text);
    liveEvaluate();
    $("#input").focus();
    toast("Brought over from the browser extension. Nothing has been sent.");
    return true;
  } catch (e) {
    toast(e.message, "bad");
    return false;
  }
}

init().catch((e) => toast(`Could not start: ${e.message}`));

// ---------- who is signed in (D-038) ----------

function initials(name) { return name.split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase(); }

/** Show who is signed in. The server decides permissions from the session, never from this. */
function setUser(user, { quiet = true } = {}) {
  state.user = user;
  $("#user-avatar").textContent = initials(user.name);
  $("#user-avatar").dataset.role = user.role;
  $("#user-name").textContent = user.name;
  $("#user-role").textContent = isAttorney() ? "Attorney" : user.title;
  $("#greeting").textContent = `How can I help, ${user.name.split(" ")[0]}?`;
  $("#um-who").replaceChildren(el("b", {}, user.name),
    el("small", {}, isHosted() ? (user.owner ? `${user.email} · ${user.title}` : `${user.title} · on ${user.account}'s team`)
      : isAttorney() ? `${user.title} · Attorney` : user.title));
  // Online (D-057) anyone can add to their own team; locally only attorneys change the roster.
  $("#open-add-person").hidden = !isHosted() && !isAttorney();
  if (state.verdict) renderDrawer();
  refreshReviewCount();
  if (!$("#reviews-view").hidden) showReviews();
  if (!quiet) toast(`Signed in as ${user.name}.`, "ok");
}

const DEFAULT_ACCOUNT = "Tom Becker";  // who you are until you sign in as someone else (an employee)
let signInTarget = null;

/** The bottom-left account list: everyone current, attorneys first. */
function renderAccountList() {
  const users = state.config.users;
  $(".menu-label.switch-only").textContent = isHosted() ? "Switch to someone on your team" : "Switch account";
  $("#user-list").replaceChildren(...["attorney", "employee"].filter((role) => users.some((u) => u.role === role)).map((role) => [
    el("div", { class: "menu-label sub" }, role === "attorney" ? "Attorneys" : "Employees"),
    users.filter((u) => u.role === role).map((u) => el("button", { type: "button", role: "menuitemradio", "aria-checked": String(u.name === state.user.name),
      on: { click: () => { closeMenus(); switchTo(u.name); } } },
      el("span", { class: "avatar sm", "data-role": u.role }, initials(u.name)),
      el("span", {}, el("b", {}, u.name), el("small", {}, u.title)))),
  ]).flat(Infinity));
  $("#sign-out").hidden = !isHosted() && state.user.name === DEFAULT_ACCOUNT;
}

/** Switch to someone: the default account needs no password; anyone else does. */
async function switchTo(name) {
  if (name === state.user?.name) return;
  if (isHosted()) {  // your own team: no password (D-057)
    try {
      await afterSignIn(await api("/api/account/act", { method: "POST", body: { name } }));
      toast(`You're now ${name}.`, "ok");
    } catch (err) { toast(err.message, "bad"); }
    return;
  }
  if (name === DEFAULT_ACCOUNT) { await signOut(); return; }
  const u = state.config.users.find((x) => x.name === name);
  if (!u) return;
  signInTarget = u;
  $("#signin-title").textContent = `Sign in as ${u.name}`;
  $("#signin-role").textContent = u.role === "attorney" ? `${u.title} · Attorney` : u.title;
  $("#signin-avatar").textContent = initials(u.name);
  $("#signin-avatar").dataset.role = u.role;
  $("#signin-password").value = "";
  $("#signin-error").hidden = true;
  openModal($("#signin-modal"));
  setTimeout(() => $("#signin-password").focus(), 0);
}

async function submitSignIn(e) {
  e.preventDefault();
  const password = $("#signin-password").value;
  const error = $("#signin-error");
  if (!password) { error.textContent = "Enter the password."; error.hidden = false; $("#signin-password").focus(); return; }
  $("#signin-go").disabled = true;
  try {
    const user = await api("/api/login", { method: "POST", body: { login: signInTarget.name, password } });
    $("#signin-modal").close();
    await afterSignIn(user);
    toast(`Signed in as ${user.name}.`, "ok");
  } catch (err) {
    // The account is already chosen, so a refusal here means the password.
    error.textContent = /isn't right/.test(err.message) ? "That password isn't right." : err.message;
    error.hidden = false;
    $("#signin-password").select();
  } finally { $("#signin-go").disabled = false; }
}

/** Sign out: back to the default account. */
async function signOut() {
  if (isHosted()) {
    try { await api("/api/account/signout", { method: "POST" }); } catch (_) { /* already signed out */ }
    location.href = "/signin";
    return;
  }
  try { await api("/api/logout", { method: "POST" }); } catch (_) { /* already signed out */ }
  const user = await api("/api/me");
  await afterSignIn(user);
  toast(`Signed out. You're ${user.name}.`, "ok");
}

// ---------- demo mode (D-051): the recording instance, scripts/demo.sh ----------
// Hidden keys, so nothing extra shows on camera. Option on a Mac (Alt elsewhere):
//   Option+1  the counsel's advice email (beats 1 and 4)
//   Option+2  the beat 3 request
//   Option+0  reset: wipe the demo chats, log and sign-in, back to light theme
const DEMO_TEXT = {
  Digit1: EXAMPLES[0].text,
  Digit2: "Draft a two-sentence note to Kestrel's procurement team proposing we cap indemnity at 2x annual fees.",
};

function wireDemoKeys() {
  document.addEventListener("keydown", async (e) => {
    if (!e.altKey || e.ctrlKey || e.metaKey) return;
    if (DEMO_TEXT[e.code]) {
      e.preventDefault();  // Option+digit would otherwise type a symbol
      showChat();
      setInput(DEMO_TEXT[e.code]);
      liveEvaluate();
      $("#input").focus();
    } else if (e.code === "Digit0") {
      e.preventDefault();
      if (!confirm("Reset the demo? This wipes every demo chat, the log and the sign-in.")) return;
      await api("/api/demo/reset", { method: "POST" });
      try {
        for (const k of Object.keys(localStorage)) if (k.startsWith("privileged.")) localStorage.removeItem(k);
        localStorage.setItem(THEME_KEY, "light");
      } catch (_) { /* private window */ }
      location.href = "/";
    }
  });
}

/** Load what depends on who you are, after signing in (first time or a switch). */
async function afterSignIn(user) {
  const first = !state.config;
  if (first) {
    const [config, destinations] = await Promise.all([api("/api/config"), api("/api/destinations")]);
    state.config = config;
    state.destinations = withBrowserModels(destinations);
  } else {
    state.config = await api("/api/config");  // the roster may have changed
  }
  setUser(user, { quiet: first });
  renderAccountList();
  if (first) { await finishInit(); if (state.config.demo_mode) wireDemoKeys(); restoreBrowserModels(); }
  else { renderGateChip(); await refreshSessions(); if (!$("#people-view").hidden) showPeople(); }
  // The composer shows model names, so fetch what the saved keys can use.
  if (state.config.ai.anthropic.has_key || state.config.ai.openai.has_key) {
    api("/api/settings/ai/models").then((m) => { ai.models = m; renderComposerModel(); }).catch(() => {});
  }
  renderComposerModel();
}

function matterSelect(id) {
  return el("select", { id }, state.config.matters.map((m) => el("option", { value: m.id }, `${m.id} · ${m.name}`)));
}

// ---------- counsel review queue ----------

async function askLawyer() {
  const text = $("#input").value;
  try {
    const item = await api("/api/reviews", { method: "POST", body: {
      kind: "message", session_id: state.session.id, destination_id: currentDest(), text,
      assigned_to: $("#ask-attorney").value, note: $("#ask-note").value.trim() || null } });
    $("#yellow-modal").close();
    $("#ask-note").value = "";
    setInput("");
    liveEvaluate(true);
    refreshReviewCount();
    toast(`Sent to ${item.assigned_to}. Their answer will appear in Reviews.`, "ok");
  } catch (e) { toast(e.message, "bad"); }
}

async function refreshReviewCount() {
  if (!state.user) return;
  try {
    const items = await api("/api/reviews");
    const n = items.filter((r) => r.status === "pending").length;
    const badge = $("#reviews-count");
    badge.textContent = n;
    badge.hidden = n === 0;
    badge.title = isAttorney() ? `${n} waiting for a lawyer` : `${n} of your requests waiting`;
  } catch (_) { /* the count is a nicety */ }
}

const REVIEW_KIND = { message: "Message to approve", release: "Release a chat", override: "Sent anyway", external: "Message for another AI site" };
const REVIEW_STATUS = { pending: "Waiting", approved: "Approved", declined: "Declined", reviewed: "Reviewed", sent: "Sent" };

function when(iso) {
  return new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

function reviewCard(r) {
  const dest = r.destination_id ? destById(r.destination_id)?.label || r.destination_id : null;
  const mine = r.requester === state.user.name;
  const card = el("article", { class: `review ${r.status}` },
    el("header", { class: "review-head" },
      el("div", {},
        el("h2", { class: "review-kind" }, REVIEW_KIND[r.kind]),
        el("div", { class: "review-meta" }, [mine ? "You" : r.requester, dest ? `to ${dest}` : null, when(r.created_at)].filter(Boolean).join(" · "))),
      el("button", { class: "icon-btn", "aria-label": "Close", on: { click: () => $("#review-modal").close() } }, svgIcon('<path d="M6 6l12 12M18 6 6 18"/>'))));
  if (r.kind === "override") card.append(el("p", { class: "review-reason" }, `Sent without a lawyer. Reason given: ${r.reason}`));
  else if (r.reason) card.append(el("p", { class: "review-reason" }, `“${r.reason}”`));
  if (r.text && r.kind !== "release") card.append(docCard(r.text, { title: "The message" }));

  if (r.status !== "pending") {
    card.append(el("p", { class: "review-outcome" },
      `${REVIEW_STATUS[r.status]} by ${r.reviewer === state.user.name ? "you" : r.reviewer}`,
      r.matter_id ? ` under ${r.matter_id}` : "", r.note ? `. ${r.note.replace(/\.$/, "")}.` : "."));
  } else if (isAttorney()) {
    const note = el("input", { class: "review-note", placeholder: "Note (optional)", maxlength: 300 });
    const matter = r.kind === "override" ? null : matterSelect(`matter-${r.id}`);
    const decide = (decision) => async (e) => {
      card.querySelectorAll("button").forEach((b) => (b.disabled = true));
      try {
        const out = await api(`/api/reviews/${r.id}/decide`, { method: "POST", body: { decision, matter_id: matter?.value || null, note: note.value.trim() || null } });
        const msgs = { approve: r.kind === "release" ? "Released." : r.kind === "external" ? "Approved. They can send it from their browser now." : out.sent ? "Approved and sent." : "Approved, but it can't go to that tool.", decline: "Declined.", reviewed: "Marked reviewed." };
        toast(msgs[decision], decision === "decline" ? "info" : "ok");
        if (state.session?.id === r.session_id) { state.session = await api(`/api/sessions/${r.session_id}`); renderThread(); renderTaint(); }
        refreshSessions();
        $("#review-modal").close();
        showReviews();
      } catch (err) { toast(err.message, "bad"); card.querySelectorAll("button").forEach((b) => (b.disabled = false)); }
    };
    const approveLabel = { message: "Approve and send", release: "Release", override: "Mark reviewed", external: "Approve" }[r.kind];
    card.append(el("div", { class: "review-actions" },
      matter ? el("label", { class: "review-field" }, el("span", {}, "Matter"), matter) : null,
      note,
      el("div", { class: "review-buttons" },
        r.kind === "override" ? null : el("button", { class: "btn ghost sm", on: { click: decide("decline") } }, "Decline"),
        el("button", { class: "btn primary sm", on: { click: decide(r.kind === "override" ? "reviewed" : "approve") } }, approveLabel))));
  }
  if (state.sessions.some((s) => s.id === r.session_id)) {
    card.append(el("button", { class: "link-btn review-open", on: { click: () => { $("#review-modal").close(); loadSession(r.session_id); showChat(); } } }, "Open chat"));
  }
  return card;
}

let reviewsTab = "waiting";
let reviewItems = [];
async function showReviews() {
  reviewItems = await api("/api/reviews");
  showView("reviews-view");
  renderReviews();
  refreshReviewCount();
}

function openReview(r) {
  $("#review-modal-body").replaceChildren(reviewCard(r));
  openModal($("#review-modal"));
}

function renderReviews() {
  hvTabs($("#reviews-tabs"), [["waiting", "Waiting"], ["decided", "Decided"], ["all", "All"]], reviewsTab, (k) => { reviewsTab = k; renderReviews(); });
  const q = $("#reviews-search").value.trim().toLowerCase();
  const rows = reviewItems
    .filter((r) => reviewsTab === "all" || (reviewsTab === "waiting") === (r.status === "pending"))
    .filter((r) => !q || `${REVIEW_KIND[r.kind]} ${r.requester} ${r.reason || ""} ${r.text || ""}`.toLowerCase().includes(q));
  const status = (r) => el("span", { class: `st ${r.status}` }, REVIEW_STATUS[r.status]);
  hvTable($("#reviews-table"), [{ label: "Request" }, { label: "From" }, { label: "Destination", cls: "hide-md" }, { label: "Status" }, { label: "Received", cls: "nowrap" }],
    rows.map((r) => ({
      cells: [nameCell(r.kind === "release" ? ICON.lock : ICON.shield, REVIEW_KIND[r.kind], r.reason ? `“${r.reason}”` : null),
        r.requester === state.user.name ? "You" : r.requester,
        r.destination_id ? destById(r.destination_id)?.label || r.destination_id : "—", status(r), shortDate(r.created_at)],
      onOpen: () => openReview(r),
      menu: [["Open", () => openReview(r)], ...(state.sessions.some((s) => s.id === r.session_id) ? [["Open chat", () => { loadSession(r.session_id); showChat(); }]] : [])],
    })), q ? emptyState("search", "No requests match", "Try a different search.")
      : reviewsTab === "waiting"
        ? emptyState("bell", "Nothing waiting", isAttorney() ? "You are all caught up; nothing needs your attention." : "Requests you send to a lawyer appear here.")
        : emptyState("bell", "No requests yet", "Requests to review a message or release a chat appear here."));
}

// ---------- people (D-037) ----------

const PERSON_KINDS = [
  ["attorney", "Attorney", "In-house lawyer. Can confirm counsel direction and release chats; their advice is privileged."],
  ["outside_counsel", "Outside counsel", "A lawyer at an outside firm. Their firm's email domain counts as counsel."],
  ["legal_staff", "Legal staff", "Paralegals and others working under counsel's direction. Counted as counsel's agents, but can't confirm or release."],
  ["business", "Employee", "Everyone else. A legal-sounding title doesn't make someone counsel."],
];
const KIND_LABEL = Object.fromEntries(PERSON_KINDS.map(([k, label]) => [k, label]));
let peopleTab = "all";
let peopleList = [];

async function showPeople() {
  peopleList = await api("/api/people");
  $("#people-add").hidden = !isHosted() && !isAttorney();
  if (isHosted() && !["team", "demo"].includes(peopleTab)) peopleTab = "team";
  if (!isHosted() && ["team", "demo"].includes(peopleTab)) peopleTab = "all";
  $("#people-demo-note").hidden = !isHosted();
  $("#people-search").value = "";
  showView("people-view");
  renderPeople();
}

function renderPeople() {
  const tabs = isHosted() ? [["team", "Your team"], ["demo", "Demo roster"]]
    : [["all", "All"], ["attorneys", "Attorneys"], ["legal_staff", "Legal staff"], ["business", "Employees"], ["former", "Former"]];
  hvTabs($("#people-tabs"), tabs, peopleTab,
    (k) => { peopleTab = k; renderPeople(); });
  const q = $("#people-search").value.trim().toLowerCase();
  const rows = peopleList.filter((p) => {
    if (peopleTab === "team") return p.team;
    if (peopleTab === "demo") return p.demo && p.current;
    if (peopleTab === "former") return !p.current;
    if (!p.current) return false;
    if (peopleTab === "attorneys") return p.kind === "attorney" || p.kind === "outside_counsel";
    return peopleTab === "all" || p.kind === peopleTab;
  }).filter((p) => !q || `${p.name} ${p.email || ""} ${p.title} ${p.firm || ""}`.toLowerCase().includes(q));
  const date = (iso) => (iso ? new Date(`${iso}T12:00`).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }) : "—");
  hvTable($("#people-table"), [{ label: "Name" }, { label: "Role" }, { label: "Title", cls: "hide-md" }, { label: peopleTab === "former" ? "Left" : "Since", cls: "nowrap" }],
    rows.map((p) => ({
      cells: [el("span", { class: "hv-name" }, el("span", { class: "avatar sm", "data-role": p.kind === "attorney" || p.kind === "outside_counsel" ? "attorney" : "" }, initials(p.name)),
          el("span", { class: "hv-name-text" }, el("b", {}, p.name), p.email ? el("small", {}, p.email) : null)),
        KIND_LABEL[p.kind] + (p.firm ? ` · ${p.firm}` : ""), p.title, date(peopleTab === "former" ? p.left : p.since)],
      menu: isHosted() ? (p.team && !p.owner ? [["Remove from team", () => removeFromTeam(p), "danger"]] : null)
        : isAttorney() && p.current && p.name !== state.user.name ? [["Mark as left", () => markLeft(p), "danger"]] : null,
    })), q ? emptyState("search", "No one matches", "Try a different search.") : emptyState("chat", "No one here", "People you add appear here."));
}

/** Online (D-057): take someone off your own team. Their chats and log entries stay. */
async function removeFromTeam(p) {
  if (!(await confirmDialog({ title: `Remove ${p.name} from your team?`, body: "You can't switch to them any more. Chats and log entries stay.", ok: "Remove" }))) return;
  try {
    await api("/api/people/leave", { method: "POST", body: { name: p.name } });
    toast(`${p.name} removed.`, "ok");
    await afterSignIn(await api("/api/me"));
    showPeople();
  } catch (err) { toast(err.message, "bad"); }
}

async function markLeft(p) {
  if (!(await confirmDialog({ title: `Mark ${p.name} as having left?`, body: "They can no longer sign in. Messages from before today are still judged by the role they held then.", ok: "Mark as left" }))) return;
  try {
    await api("/api/people/leave", { method: "POST", body: { name: p.name } });
    toast(`${p.name} is marked as having left.`, "ok");
    state.config = await api("/api/config");
    showPeople();
  } catch (err) { toast(err.message, "bad"); }
}

let personKind = "attorney";
function renderPersonKinds() {
  const kinds = isHosted() ? PERSON_KINDS.filter(([k]) => k === "attorney" || k === "business") : PERSON_KINDS;
  $("#person-kind").replaceChildren(...kinds.map(([k, label]) => el("button", { type: "button", role: "radio", "aria-checked": String(k === personKind),
    class: "role-opt", on: { click: () => { personKind = k; renderPersonKinds(); } } }, label)));
  $("#person-kind-hint").textContent = PERSON_KINDS.find(([k]) => k === personKind)[2];
  $("#person-firm-row").hidden = personKind !== "outside_counsel";
}

function openAddPerson() {
  closeMenus();
  if (!isAttorney() && !isHosted()) { toast("Only an attorney can add people.", "bad"); return; }
  $("#person-title").textContent = isHosted() ? "Add to your team" : "Add person";
  $("#person-roster-fields").hidden = isHosted();
  personKind = "attorney";
  $("#person-form").reset();
  const now = new Date();  // the local date, not UTC (which can already be tomorrow)
  if (isHosted()) $("#person-start").value = "";
  else $("#person-start").value = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  $("#person-error").hidden = true;
  renderPersonKinds();
  openModal($("#person-modal"));
  setTimeout(() => $("#person-name").focus(), 0);
}

async function submitPerson(e) {
  e.preventDefault();
  const body = { kind: personKind, name: $("#person-name").value, title: $("#person-title-input").value,
    email: $("#person-email").value || null, firm: $("#person-firm").value || null, start: $("#person-start").value || null };
  try {
    const p = await api("/api/people", { method: "POST", body });
    $("#person-modal").close();
    toast(`${p.name} added as ${KIND_LABEL[p.kind].toLowerCase()}.`, "ok");
    state.config = await api("/api/config");
    renderAccountList();
    if (!$("#people-view").hidden) showPeople();
  } catch (err) {
    $("#person-error").textContent = err.message;
    $("#person-error").hidden = false;
  }
}

// ---------- light and dark mode ----------

const THEME_KEY = "privileged.theme";

/** A short tap where the device supports it: vibration (Android), or a native switch (iOS Safari). */
function haptic() {
  try { if (navigator.vibrate) navigator.vibrate(8); } catch (_) { /* not allowed here */ }
  const sw = $("#haptic-switch");
  if (sw) sw.parentElement.click();
}

function labelThemeToggle() {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  const btn = $("#theme-toggle");
  btn.setAttribute("aria-label", `Switch to ${next} mode`);
  btn.title = `Switch to ${next} mode`;
}

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  try { localStorage.setItem(THEME_KEY, theme); } catch (_) { /* private window */ }
  labelThemeToggle();
}

/** Switch themes: a circle grows from the button where supported, otherwise a quick color fade. */
function toggleTheme(e) {
  haptic();
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (!document.startViewTransition || reduce) {
    document.documentElement.classList.add("theme-fade");
    applyTheme(next);
    setTimeout(() => document.documentElement.classList.remove("theme-fade"), 260);
    return;
  }
  const r = e.currentTarget.getBoundingClientRect();
  const x = r.left + r.width / 2, y = r.top + r.height / 2;
  const radius = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
  document.startViewTransition(() => applyTheme(next)).ready.then(() => {
    document.documentElement.animate(
      { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${radius}px at ${x}px ${y}px)`] },
      { duration: 480, easing: "cubic-bezier(0.32, 0.72, 0, 1)", pseudoElement: "::view-transition-new(root)" });
  });
}

// ---------- models on the visitor's own computer, online (D-054) ----------
// Online, the server can't reach anyone's computer. If the visitor opts in, this page asks
// their own Ollama (http://localhost:11434) for its models and, when one is chosen, for the
// reply. The server still makes every privilege decision; it never takes scores from here.
const OLLAMA_LOCAL = "http://localhost:11434";
const LOCAL_MODELS_KEY = "privileged.localModels";
const browserLocal = { on: false, models: [], problem: null, checking: false };
const browserModelsMode = () => state.config?.local_models === "browser";
const isSafari = () => /^((?!chrome|chromium|android|crios|fxios|edg).)*safari/i.test(navigator.userAgent);

function withBrowserModels(destinations) {
  if (!browserModelsMode()) return destinations;
  const listed = browserLocal.on ? browserLocal.models.map((name) => ({
    id: `local:${name}`, label: `${name} · on your computer`, type: "local", tier: "protected", model: name,
    model_label: `${name} (Ollama, on your computer)` })) : [];
  return destinations.filter((d) => d.type !== "local").concat(listed);
}

// With the Privileged browser extension installed (D-062), Ollama is reached through it: no
// OLLAMA_ORIGINS setup, and no browser prompt about local network access.
const hasExtension = () => document.documentElement.dataset.privilegedExtension === "1";

function extensionFetch(path, body, timeoutMs) {
  return new Promise((resolve, reject) => {
    const id = Math.random().toString(36).slice(2);
    const done = (fn, v) => { clearTimeout(timer); window.removeEventListener("message", onMsg); fn(v); };
    const timer = setTimeout(() => done(reject, new Error("Ollama took too long")), timeoutMs + 2000);
    function onMsg(e) {
      if (e.source !== window || e.data?.type !== "privileged-ollama-response" || e.data.id !== id) return;
      e.data.ok ? done(resolve, e.data.data) : done(reject, new Error(e.data.error || "Ollama error"));
    }
    window.addEventListener("message", onMsg);
    window.postMessage({ type: "privileged-ollama-request", id, path, body, timeout: timeoutMs }, location.origin);
  });
}

async function ollamaFetch(path, body, timeoutMs) {
  if (hasExtension()) return extensionFetch(path, body, timeoutMs);
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), timeoutMs);
  try {
    const r = await fetch(`${OLLAMA_LOCAL}${path}`, body
      ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal: abort.signal }
      : { signal: abort.signal });
    if (!r.ok) throw new Error(`Ollama answered ${r.status}`);
    return await r.json();
  } finally { clearTimeout(timer); }
}

/** Ask the visitor's Ollama which models it has. Only runs after they switch it on. */
async function detectBrowserModels() {
  browserLocal.checking = true; browserLocal.problem = null;
  if ($("#key-modal").open) renderProviders();
  try {
    const tags = await ollamaFetch("/api/tags", null, 4000);
    browserLocal.models = (tags.models || []).map((m) => m.name).filter((n) => /^[A-Za-z0-9._:/-]{1,100}$/.test(n));
    if (!browserLocal.models.length) browserLocal.problem = "none";
  } catch (_) {
    browserLocal.models = [];
    browserLocal.problem = isSafari() ? "safari" : "unreachable";
  }
  browserLocal.checking = false;
  state.destinations = withBrowserModels(state.destinations);
  renderDestinationPicker();
  updateModelLabel();
  if ($("#key-modal").open) renderProviders();
}

function setBrowserModels(on) {
  browserLocal.on = on;
  try { localStorage.setItem(LOCAL_MODELS_KEY, on ? "on" : "off"); } catch (_) { /* private window */ }
  if (on) return detectBrowserModels();
  const was = currentDest();
  browserLocal.models = []; browserLocal.problem = null;
  state.destinations = withBrowserModels(state.destinations);
  renderDestinationPicker();
  if (!destById(was)) setDestination(state.destinations[0].id);
  updateModelLabel();
  renderProviders();
}

/** Called once at start: picks up a choice this browser made before. */
function restoreBrowserModels() {
  if (!browserModelsMode()) return;
  let saved = null;
  try { saved = localStorage.getItem(LOCAL_MODELS_KEY); } catch (_) { /* private window */ }
  // Installing the extension counts as opting in, unless this browser switched it off.
  if (saved === "on" || (saved !== "off" && hasExtension())) { browserLocal.on = true; detectBrowserModels(); }
}

/** The reply from the visitor's own model; the server built the prompt (local_request). */
async function browserModelReply(localRequest) {
  try {
    const out = await ollamaFetch("/api/chat", { ...localRequest, stream: false }, 180000);
    return (out.message?.content || "").trim() || "(The model on your computer returned an empty reply.)";
  } catch (_) {
    return "(The model on your computer didn't reply. Is Ollama running?)";
  }
}

function browserModelsHelp() {
  const origin = location.origin;
  if (browserLocal.problem === "safari") {
    return [el("p", { class: "provider-models" }, "Safari doesn't let a website reach programs on your computer, so this works in Chrome, Edge or Firefox.")];
  }
  if (browserLocal.problem === "none") {
    return [el("p", { class: "provider-models" }, "Ollama is running but has no models. Download one (for example ", el("code", {}, "ollama pull llama3.2"), "), then check again.")];
  }
  return [
    el("p", { class: "provider-models" }, hasExtension()
      ? "Couldn't reach Ollama on this computer. Is Ollama open?"
      : "Couldn't reach Ollama on this computer. The easiest fix is the Privileged browser extension (it needs no setup). Or, to allow this site directly:"),
    el("ol", { class: "provider-steps" },
      el("li", {}, "Install and open Ollama."),
      el("li", {}, "Let this site talk to it. On a Mac, run ", el("code", {}, `launchctl setenv OLLAMA_ORIGINS ${origin}`), " in Terminal, then quit and reopen Ollama."),
      el("li", {}, "If your browser asks to let this site access devices on your local network, choose Allow.")),
  ];
}

/** The Ollama row of the AI models dialog, online: a per-browser switch, no attorney needed. */
function browserModelsBody(p) {
  const sw = el("input", { type: "checkbox", role: "switch", checked: browserLocal.on, "aria-label": "Use models on this computer",
    on: { change: (e) => setBrowserModels(e.target.checked) } });
  const status = browserLocal.checking ? "Checking…"
    : browserLocal.on && browserLocal.models.length ? `Ready: ${browserLocal.models.join(", ")}` : null;
  return el("div", { class: "provider-body" },
    el("p", { class: "provider-does" }, `Use the Ollama models on your own computer. ${hasExtension() ? "The Privileged extension connects this page to them" : "This page talks to them directly"}; your messages to them never pass through the server. The privilege check still runs on the server.`),
    el("label", { class: "switch" }, sw, el("span", { class: "switch-ui", "aria-hidden": "true" }), el("span", {}, "Use models on this computer")),
    status ? el("p", { class: "provider-models" }, status) : null,
    browserLocal.on && browserLocal.problem ? browserModelsHelp() : null,
    browserLocal.on ? el("div", { class: "provider-actions" }, el("span", { class: "grow" }),
      el("button", { class: "btn sm", type: "button", on: { click: detectBrowserModels } }, "Check again")) : null);
}

// ---------- AI models: Claude, ChatGPT, Ollama ----------

const PROVIDERS = [
  { id: "anthropic", name: "Claude", by: "Anthropic", does: "Reads each message with the rules, and can answer chats.", placeholder: "sk-ant-…" },
  { id: "openai", name: "ChatGPT", by: "OpenAI", does: "Can answer chats. It is never used for the privilege check.", placeholder: "sk-…" },
  { id: "ollama", name: "Ollama", by: "On this computer", does: "Models on this computer appear in the picker. Nothing leaves your machine." },
];
const ai = { open: null, models: null, openMenu: null };  // which provider row is expanded; models each key can use

function renderGateChip() {
  const s = state.config.ai;
  const full = state.config.gate_mode === "full";
  const chat = { anthropic: "Claude", openai: "ChatGPT", simulated: null }[s.chat_provider];
  const chip = $("#gate-chip");
  chip.textContent = full ? `Rules + Claude${chat && chat !== "Claude" ? ` · ${chat} replies` : ""}` : chat ? `Rules only · ${chat} replies` : "Rules only · add a model";
  chip.classList.toggle("full", full);
  chip.title = "Manage AI models";
}

function providerState(p) {
  const s = state.config.ai;
  if (p.id === "ollama" && browserModelsMode()) {
    const n = browserLocal.models.length;
    return { on: browserLocal.on && n > 0, text: !browserLocal.on ? "Off" : browserLocal.checking ? "Checking…"
      : n ? `${n} model${n > 1 ? "s" : ""} on this computer` : "Not reachable" };
  }
  if (p.id === "ollama") {
    const n = s.ollama.models.length, bad = (s.ollama.unusable || []).length;
    const ready = n ? `${n} model${n > 1 ? "s" : ""} ready` : bad ? "No usable models" : "Not running";
    return { on: n > 0, text: bad ? `${ready} · ${bad} can't load` : ready };
  }
  const k = s[p.id];
  return { on: k.has_key, text: k.has_key ? `Key ending ${k.hint}${k.model ? ` · ${k.model}` : ""}` : "Not set up" };
}

function providerRow(p) {
  const can = !isHosted();
  const st = providerState(p);
  const open = ai.open === p.id;
  const row = el("div", { class: `provider${open ? " open" : ""}` },
    el("div", { class: "provider-head" },
      el("span", { class: `key-dot${st.on ? " on" : ""}` }),
      el("div", { class: "provider-name" }, el("b", {}, p.name), el("span", {}, p.by)),
      el("span", { class: "provider-state" }, st.text),
      el("button", { class: "btn sm", type: "button", on: { click: () => { ai.open = open ? null : p.id; renderProviders(); } } },
        open ? "Close" : p.id === "ollama" ? "Settings" : st.on ? "Change" : "Add key")));
  if (!open) return row;
  if (p.id === "ollama" && browserModelsMode()) { row.append(browserModelsBody(p)); return row; }

  // Anyone may change keys locally (D-063). Online the server's keys are set on the server.
  if (!can) {
    row.append(el("div", { class: "provider-body" },
      el("p", { class: "provider-does" }, p.does),
      el("p", { class: "provider-does" }, `In the online version, ${p.id === "ollama" ? "this setting is" : "API keys are"} managed on the server.`)));
    return row;
  }

  const error = el("p", { class: "error", hidden: true });
  const fail = (e) => { error.textContent = e.message; error.hidden = false; };
  const body = el("form", { class: "provider-body", autocomplete: "off" }, el("p", { class: "provider-does" }, p.does));
  if (p.id === "ollama") {
    const url = el("input", { value: state.config.ai.ollama.url, spellcheck: "false", "aria-label": "Ollama address" });
    body.append(el("div", { class: "field-col" }, el("label", {}, "Address"), url),
      state.config.ai.ollama.models.length
        ? el("p", { class: "provider-models" }, "Ready: ", state.config.ai.ollama.models.join(", "))
        : el("p", { class: "provider-models" }, "No usable models found. Start Ollama, then check again."),
      (state.config.ai.ollama.unusable || []).length
        ? el("p", { class: "provider-models" }, `Hidden because this version of Ollama can't load them: ${state.config.ai.ollama.unusable.join(", ")}. Updating Ollama usually fixes this.`)
        : null,
      error,
      el("div", { class: "provider-actions" }, el("button", { class: "btn primary sm", type: "submit" }, "Check again")));
    body.addEventListener("submit", (e) => { e.preventDefault(); updateAi("PUT", "/api/settings/ai/ollama", { url: url.value }, "Ollama checked.").catch(fail); });
  } else {
    const key = el("input", { type: "password", placeholder: p.placeholder, spellcheck: "false", autocomplete: "off", "aria-label": `${p.name} API key` });
    const k = state.config.ai[p.id];
    const save = el("button", { class: "btn primary sm", type: "submit" }, k.has_key ? "Check and replace" : "Check and save");
    // Models come from the key itself, so the menu appears once a key is saved.
    const models = k.has_key
      ? el("div", { class: "field-col" }, el("label", {}, "Model"),
          modelMenu({ key: `row-${p.id}`, groups: [[p.id, p.name]], current: k.model ? { provider: p.id, id: k.model } : null, onChoose: useModel }),
          el("small", { class: "field-hint" }, "Choosing a model also uses it for chat replies."))
      : el("p", { class: "provider-models" }, "Once the key is checked, you'll choose from the models it can use.");
    body.append(models, el("div", { class: "field-col" }, el("label", {}, k.has_key ? "Replace key" : "API key"), key),
      error,
      el("div", { class: "provider-actions" },
        state.config.ai[p.id].has_key ? el("button", { class: "btn ghost sm", type: "button", on: { click: () =>
          updateAi("DELETE", `/api/settings/ai/key/${p.id}`, null, `${p.name} key removed.`).catch(fail) } }, "Remove key") : null,
        el("span", { class: "grow" }), save));
    body.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!key.value.trim()) return;
      save.disabled = true; save.textContent = "Checking…"; error.hidden = true;
      try {
        await updateAi("PUT", "/api/settings/ai/key", { provider: p.id, key: key.value }, `${p.name} is set up. Choose a model.`);
        ai.open = p.id; ai.openMenu = `row-${p.id}`; renderProviders();  // straight to the model menu
      } catch (err) { fail(err); save.disabled = false; save.textContent = "Check and save"; }
      key.value = "";
    });
    if (!k.has_key) setTimeout(() => key.focus(), 0);
  }
  row.append(body);
  return row;
}

function renderProviders() {
  const s = state.config.ai;
  $("#providers").replaceChildren(...PROVIDERS.map(providerRow));
  renderModelPicker();
  $("#key-note").replaceChildren(...(!isHosted()
    ? ["Keys are stored only in this computer's ", el("code", {}, ".env"), " file and are never shown again. Ollama models are in the destination picker under “On this device.”"]
    : ["In the online version, keys and models are managed on the server."]));
}

async function updateAi(method, path, body, done) {
  await api(path, { method, body: body || undefined });
  const [config, destinations] = await Promise.all([api("/api/config"), api("/api/destinations")]);
  state.config = config;
  state.destinations = withBrowserModels(destinations);
  renderGateChip();
  renderDestinationPicker();
  updateModelLabel();
  renderProviders();
  if ($("#key-modal").open && /key|ollama/.test(path)) loadModels(true);
  renderComposerModel();
  liveEvaluate(true);
  toast(done, "ok");
}

const modelLabel = (provider, id) => ai.models?.[provider]?.find((m) => m.id === id)?.label || id;

/** A model menu (styled, not a native select). groups: [[provider, heading]]. The current choice
 *  carries a check. `key` names the menu so it stays open when the model list arrives. */
function modelMenu({ key, groups, current, withSimulated = false, disabled = false, placeholder = "Choose a model", onChoose }) {
  const wrap = el("div", { class: "model-pick" });
  const close = () => { menu.hidden = true; btn.setAttribute("aria-expanded", "false"); if (ai.openMenu === key) ai.openMenu = null; };
  const pick = (provider, id) => { close(); onChoose(provider, id); };
  const item = (label, selected, onPick) => el("button", {
    type: "button", role: "menuitemradio", "aria-checked": String(selected), class: `mp-item${selected ? " on" : ""}`, on: { click: onPick } },
    el("span", {}, label), selected ? svgIcon('<path d="m5 12 5 5 9-10"/>') : null);
  const sections = groups.map(([p, name]) => {
    const list = ai.models?.[p];
    const err = ai.models?.errors?.[p];
    const rows = ai.models === null ? [el("p", { class: "mp-note" }, "Loading models…")]
      : err ? [el("p", { class: "mp-note" }, err)]
      : !list?.length ? [el("p", { class: "mp-note" }, "No chat models on this key")]
      : list.map((m) => item(m.label, current?.provider === p && current.id === m.id, () => pick(p, m.id)));
    return [groups.length > 1 || withSimulated ? el("div", { class: "mp-label" }, name) : null, rows];
  });
  const menu = el("div", { class: "menu mp-menu", role: "menu", hidden: true }, sections,
    withSimulated ? [el("div", { class: "menu-sep" }), item("Simulated replies", !current, () => pick(null, null))] : null);
  const btn = el("button", { class: "mp-btn", type: "button", "aria-haspopup": "menu", "aria-expanded": "false", disabled,
    on: { click: (e) => { e.stopPropagation(); if (menu.hidden) open(); else close(); } } },
    el("span", {}, current ? modelLabel(current.provider, current.id) : withSimulated ? "Simulated replies" : placeholder),
    svgIcon('<path d="m6 9 6 6 6-6"/>'));
  const open = () => {
    document.querySelectorAll(".mp-menu").forEach((m) => { m.hidden = true; });
    menu.hidden = false;
    btn.setAttribute("aria-expanded", "true");
    ai.openMenu = key;
    // Place against the window so the dialog's edge never clips it; open upward if there's no room below.
    const r = btn.getBoundingClientRect();
    const width = Math.max(240, r.width);
    menu.style.width = `${width}px`;
    menu.style.left = `${Math.max(8, Math.min(r.right - width, innerWidth - width - 8))}px`;
    const below = innerHeight - r.bottom - 12;
    if (below >= Math.min(menu.scrollHeight, 320) || below >= r.top) { menu.style.top = `${r.bottom + 6}px`; menu.style.bottom = ""; menu.style.maxHeight = `${Math.min(320, below)}px`; }
    else { menu.style.bottom = `${innerHeight - r.top + 6}px`; menu.style.top = ""; menu.style.maxHeight = `${Math.min(320, r.top - 12)}px`; }
    menu.querySelector(".mp-item.on, .mp-item")?.focus();
  };
  wrap.append(btn, menu);
  if (ai.openMenu === key && !disabled) setTimeout(() => { if (wrap.isConnected) open(); }, 0);
  return wrap;
}

// ---------- composer model and reasoning picker (D-044) ----------

const COMPOSER_KEY = "privileged.composer";
const EFFORTS = [["low", "Low", "Fastest replies"], ["medium", "Medium", "Balanced"], ["high", "High", "Most thorough"]];
const composer = { provider: null, id: null, effort: "medium" };
try { Object.assign(composer, JSON.parse(localStorage.getItem(COMPOSER_KEY) || "{}")); } catch (_) { /* fresh start */ }

function saveComposer() { try { localStorage.setItem(COMPOSER_KEY, JSON.stringify(composer)); } catch (_) { /* private window */ } }

/** The model that will answer the next message, or null for the settings default. */
function composerModel() {
  const s = state.config?.ai;
  if (!s || !composer.provider || !s[composer.provider]?.has_key) return null;
  const list = ai.models?.[composer.provider];
  if (list && !list.some((m) => m.id === composer.id)) return null;  // no longer available with this key
  return { provider: composer.provider, id: composer.id };
}

const shortModel = (label) => label.replace(/^Claude\s+/, "");

function renderComposerModel() {
  const wrap = $("#composer-model");
  if (!wrap || !state.config) return;
  const s = state.config.ai;
  const dest = destById(currentDest());
  const effortLabel = EFFORTS.find(([k]) => k === composer.effort)?.[1] || "Medium";
  // A model on this computer answers with itself; nothing to choose.
  if (dest?.type === "local") { wrap.replaceChildren(el("span", { class: "cm-static", title: "This destination answers with its own model" }, shortModel(dest.model))); return; }
  const providers = [["anthropic", "Claude"], ["openai", "ChatGPT"]].filter(([p]) => s[p].has_key);
  if (!providers.length) { wrap.replaceChildren(el("span", { class: "cm-static", title: "Add a Claude or ChatGPT key in AI models to choose a model" }, "Simulated")); return; }
  const chosen = composerModel() || (s.chat_provider !== "simulated" ? { provider: s.chat_provider, id: s.chat_model } : null);
  const label = chosen ? shortModel(modelLabel(chosen.provider, chosen.id)) : "Default model";

  const close = () => { menu.hidden = true; btn.setAttribute("aria-expanded", "false"); };
  const item = (text, sub, on, pick) => el("button", { type: "button", role: "menuitemradio", "aria-checked": String(on), class: `mp-item${on ? " on" : ""}`,
    on: { click: (e) => { e.stopPropagation(); pick(); close(); renderComposerModel(); } } },
    el("span", { class: "cm-item" }, el("span", {}, text), sub ? el("small", {}, sub) : null), on ? svgIcon('<path d="m5 12 5 5 9-10"/>') : null);
  const sections = providers.map(([p, name]) => {
    const list = ai.models?.[p];
    const rows = ai.models === null || list === undefined ? [el("p", { class: "mp-note" }, "Loading models…")]
      : !list.length ? [el("p", { class: "mp-note" }, ai.models?.errors?.[p] || "No chat models on this key")]
      : list.map((m) => item(m.label, null, chosen?.provider === p && chosen.id === m.id, () => { composer.provider = p; composer.id = m.id; saveComposer(); }));
    return [el("div", { class: "mp-label" }, name), rows];
  });
  const menu = el("div", { class: "menu mp-menu cm-menu", role: "menu", hidden: true }, sections,
    el("div", { class: "menu-sep" }), el("div", { class: "mp-label" }, "Reasoning"),
    EFFORTS.map(([k, name, sub]) => item(name, sub, composer.effort === k, () => { composer.effort = k; saveComposer(); })));
  const btn = el("button", { class: "cm-btn", type: "button", "aria-haspopup": "menu", "aria-expanded": "false", title: "Model and reasoning for replies",
    on: { click: (e) => {
      e.stopPropagation();
      if (!menu.hidden) { close(); return; }
      document.querySelectorAll(".mp-menu").forEach((m) => { m.hidden = true; });
      menu.hidden = false;
      btn.setAttribute("aria-expanded", "true");
      // Opens upward from the composer, aligned to the button's right edge.
      const r = btn.getBoundingClientRect();
      const width = 260;
      menu.style.width = `${width}px`;
      menu.style.left = `${Math.max(8, Math.min(r.right - width, innerWidth - width - 8))}px`;
      menu.style.bottom = `${innerHeight - r.top + 8}px`;
      menu.style.top = "";
      menu.style.maxHeight = `${Math.min(420, r.top - 16)}px`;
      menu.querySelector(".mp-item.on")?.focus();
    } } },
    el("span", { class: "cm-model" }, label), el("span", { class: "cm-effort" }, effortLabel), svgIcon('<path d="m6 9 6 6 6-6"/>'));
  wrap.replaceChildren(btn, menu);
}

/** Use a model for chats (and say so). provider null = simulated replies. */
async function useModel(provider, id) {
  try {
    if (!provider) await updateAi("PUT", "/api/settings/ai/chat-provider", { provider: "simulated" }, "Chat replies are simulated.");
    else await updateAi("PUT", "/api/settings/ai/chat-model", { provider, model: id }, `Chats now answered by ${modelLabel(provider, id)}.`);
  } catch (err) { toast(err.message, "bad"); }
}

/** "Chat replies come from": every model the saved keys can use, grouped by provider. */
function renderModelPicker() {
  const s = state.config.ai;
  const groups = [["anthropic", "Claude"], ["openai", "ChatGPT"]].filter(([p]) => s[p].has_key);
  if (!groups.length) {
    $("#chat-provider").replaceChildren(el("span", { class: "mp-static" }, "Simulated replies", el("small", {}, "Add a key above to choose a model")));
    return;
  }
  $("#chat-provider").replaceChildren(modelMenu({
    key: "chat", groups, withSimulated: true, disabled: isHosted(),
    current: s.chat_provider === "simulated" ? null : { provider: s.chat_provider, id: s.chat_model },
    onChoose: useModel,
  }));
}

// Close the model menu on any outside click or Escape.
function closeModelMenus() {
  document.querySelectorAll(".mp-menu").forEach((m) => { m.hidden = true; });
  document.querySelectorAll(".mp-btn").forEach((b) => b.setAttribute("aria-expanded", "false"));
  ai.openMenu = null;
}
document.addEventListener("click", (e) => { if (!e.target.closest(".model-pick")) closeModelMenus(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeModelMenus(); });

async function loadModels(refresh = false) {
  const s = state.config.ai;
  if (!s.anthropic.has_key && !s.openai.has_key) { ai.models = { anthropic: [], openai: [], errors: {} }; return; }
  ai.models = null;
  renderModelPicker();
  try { ai.models = await api(`/api/settings/ai/models${refresh ? "?refresh=true" : ""}`); }
  catch (e) { ai.models = { anthropic: [], openai: [], errors: { anthropic: e.message, openai: e.message } }; }
  // Redraw every model menu (the provider rows' and the chat-replies one), keeping an open menu open.
  if ($("#key-modal").open) renderProviders();
  renderComposerModel();
}

function openKeyModal() {
  ai.open = null;
  ai.openMenu = null;
  renderProviders();
  openModal($("#key-modal"));
  loadModels();
}

// ---------- guided tour: its own page, one idea per step ----------

const ARROW = '<path d="M5 12h14M13 6l6 6-6 6"/>';
const tour = { i: 0, session: null };

/** A private, empty session used only to compute live verdicts for the tour. It never appears in the sidebar. */
async function tourSession() {
  if (!tour.session) tour.session = (await api("/api/sessions", { method: "POST" })).id;
  return tour.session;
}
// Each tour example is checked once per page load and reused, so steps never wait twice.
const tourVerdicts = new Map();
async function tourEvaluate(text, destination) {
  const key = `${destination}\n${text}`;
  if (!tourVerdicts.has(key)) {
    const p = tourSession().then((sid) => api("/api/evaluate", { method: "POST", body: { session_id: sid, destination_id: destination, text, mode: "send" } }));
    p.catch(() => tourVerdicts.delete(key));  // a failed check is retried next time
    tourVerdicts.set(key, p);
  }
  return tourVerdicts.get(key);
}

/** Build every step's example in the background, so each one is ready before you reach it. */
const tourDemos = [];
function tourDemo(i) {
  if (!tourDemos[i]) {
    tourDemos[i] = TOUR_STEPS[i].demo();
    tourDemos[i].catch(() => { tourDemos[i] = null; });
  }
  return tourDemos[i];
}
function prefetchTour() { TOUR_STEPS.forEach((_, i) => tourDemo(i).catch(() => {})); }

/** A message laid out like a document. */
/** A message shown like a document: email fields as a quiet key/value block, any privilege
 *  label as a small tag, the body in serif. Highlights keep their positions in each part. */
function docCard(text, { title = "The message", flagged = null } = {}) {
  const part = (start, end) => flagged
    ? highlighted(text.slice(start, end), flagged.filter((sp) => sp.start >= start && sp.end <= end).map((sp) => ({ ...sp, start: sp.start - start, end: sp.end - start })))
    : text.slice(start, end);
  const fields = [], tags = [];
  let pos = 0;
  // Header block: leading "Name: value" lines and privilege labels, up to the first blank line.
  for (const line of text.split("\n")) {
    const end = pos + line.length;
    const m = line.match(/^(From|To|Cc|Date|Subject|Matter):\s*/i);
    if (m) fields.push(el("div", { class: "doc-field" }, el("dt", {}, m[1]), el("dd", {}, part(pos + m[0].length, end))));
    else if (line.trim() && line.length < 90 && /privileged|work product|confidential/i.test(line)) tags.push(el("span", { class: "doc-tag" }, part(pos, end)));
    else if (line.trim()) break;
    pos = end + 1;
  }
  if (!fields.length && !tags.length) pos = 0;
  const body = text.slice(pos).replace(/^\s+/, "");
  const bodyStart = text.length - body.length;
  const sheet = el("div", { class: "doc-sheet", tabindex: "0", "aria-label": title },
    fields.length ? el("dl", { class: "doc-fields" }, fields) : null,
    tags.length ? el("div", { class: "doc-tags" }, tags) : null,
    el("div", { class: "doc-body" }, part(bodyStart, text.length)));
  // Long messages scroll inside the sheet; the bottom fade shows only while there's more to read.
  const atEnd = () => sheet.classList.toggle("at-end", sheet.scrollTop + sheet.clientHeight >= sheet.scrollHeight - 4);
  sheet.addEventListener("scroll", atEnd, { passive: true });
  requestAnimationFrame(atEnd);
  setTimeout(atEnd, 400); // after the step's entrance animation settles
  return el("figure", { class: "doc" }, el("figcaption", { class: "doc-caption" }, title), sheet);
}

/** What the gate did, in one quiet line and one sentence. */
function verdictLine(v, sentence) {
  const d = destById(v.destination_id);
  return el("div", { class: "verdict-line" },
    el("div", { class: "vl-top" }, lightCell(v.light), el("span", { class: "vl-dest" }, d ? d.label : v.destination_id)),
    el("p", { class: "vl-text" }, sentence || v.explanation.split(". ")[0] + "."));
}

const TIER_PLAIN = {
  exposed: "Its terms let the provider use or disclose what you send.",
  partial: "Confidential, but no lawyer directed this use of AI.",
  protected: "Confidential, and counsel directed its use.",
};

/** A row of a plain two-column table: a bold label with a quiet line under it, and something on the right. */
const factRow = (label, sub, right) => el("div", { class: "dest-row" }, el("div", {}, el("b", {}, label), el("span", {}, sub)), right);
const stat = (text) => el("span", { class: "stat" }, text);

/** Counsel's advice plus meeting logistics (scenario S-052): blocked as a whole, but the logistics can still go. */
const MIXED_EMAIL = "From: Dana Ruiz (Associate General Counsel) <d.ruiz@bramblewood.example>\nTo: Tom Becker <t.becker@bramblewood.example>\nSubject: Kestrel renewal\n\nTom, my advice is no on uncapped indemnity. It exposes us to liability beyond the contract value. I recommend we hold at 2x annual fees.\n\nSeparately, the Kestrel QBR has moved to Thursday at 2pm in the Raleigh office, and Mei is booking the room.\n\nWrite a calendar note for the QBR.";

const TOUR_STEPS = [
  {
    eyebrow: "The risk",
    title: "Putting legal advice into an AI tool can waive privilege",
    say: "People paste legal advice into AI tools every day, and a 2026 court said that can cost the company its privilege.",
    body: [
      "In United States v. Heppner (S.D.N.Y. 2026), the court held that a defendant's exchanges with a consumer AI chatbot were neither privileged nor work product, and that feeding counsel's advice into a platform whose terms allow disclosure to third parties can waive privilege over the original advice.",
      "Policies and training tell people not to do this. Privileged catches it at the moment it happens: it checks each message before it reaches an AI tool, and stops the risky ones.",
    ],
    note: "Risk triage only. Counsel makes privilege determinations.",
    demo: async () => {
      const v = await tourEvaluate(EXAMPLES[0].text, "consumer_sim");
      return el("div", { class: "demo-stack" }, docCard(EXAMPLES[0].text, { title: "An employee pastes this into a consumer chatbot" }),
        verdictLine(v, "Not sent. Counsel's advice would go to a tool that can disclose it."));
    },
  },
  {
    eyebrow: "How it works",
    title: "One light, before anything is sent",
    say: "It works like a traffic light in the message box: green goes, yellow asks a person, red stops.",
    body: [
      "As you type, a light in the message box updates. When you press send, a fuller check runs, and its answer is the one that counts.",
      "Every light comes with a reason in plain language and the exact words that triggered it, under “Why this light”.",
    ],
    bullets: [
      ["Clear", "nothing privileged is at risk; the message is sent."],
      ["Review needed", "it might be privileged, or the tool isn't fully protected; a person chooses what to do."],
      ["Blocked", "privileged material would go to a tool that can disclose it; it can't be sent there."],
    ],
    demo: async () => el("div", { class: "demo-stack" },
      el("div", { class: "dest-table" },
        factRow("Sprint notes, to a consumer chatbot", "Ordinary business content", lightCell("green")),
        factRow("A “Privileged” label on lunch plans", "A label is noted, so a person takes a look", lightCell("yellow")),
        factRow("Counsel's advice, to a consumer chatbot", "Privileged, and the tool can disclose it", lightCell("red"))),
      el("p", { class: "demo-note" }, "The light never relies on color alone: the words carry the meaning.")),
  },
  {
    eyebrow: "What it checks",
    title: "The same three questions counsel would ask",
    say: "It asks what a privilege lawyer would ask: is a lawyer involved, is it legal advice, and was it kept confidential?",
    body: [
      "Is a lawyer involved? Is the message giving or asking for legal advice, rather than business information? Was it kept confidential?",
      "If the answers point to privilege, the message is treated as likely privileged. A “Privileged & Confidential” label is noted, but a label alone never decides it. Work prepared for litigation is checked separately, because it can be protected with no lawyer in the message.",
      "“A lawyer” means someone acting as counsel on the date of the message: it checks names and email addresses against a dated roster of the legal team, so a former salesperson who later became General Counsel, or a sales manager nicknamed “Deal Counsel”, isn't mistaken for one.",
    ],
    demo: async () => {
      const v = await tourEvaluate(EXAMPLES[0].text, "consumer_sim");
      const q = (rule) => [...new Set(v.evidence_spans.filter((sp) => sp.rule_id === rule).map((sp) => sp.text.trim()))].slice(0, 3);
      const row = (answer, question, detail, quotes) => el("li", {},
        el("div", { class: "ck-q" }, el("b", {}, question), el("span", { class: "ck-ans" }, answer)),
        el("p", { class: "ck-detail" }, detail, quotes && quotes.length ? [detail ? ": " : "", quotes.map((x, i) => [i ? ", " : "", el("q", {}, x)])] : null));
      return el("div", { class: "demo-stack" },
        el("ul", { class: "checklist" },
          row("Yes", "Is a lawyer involved?", "The Associate General Counsel wrote it", q("AC-01")),
          row("Yes", "Is it legal advice?", "It weighs a risk and recommends a position", q("AC-03")),
          row("Yes", "Was it kept confidential?", "Sent internally, and marked", q("MK-01").slice(0, 1))),
        el("div", { class: "result-line" }, el("span", {}, "Result"), el("span", { class: "lt red" }, el("i", { "aria-hidden": "true" }), "Likely privileged")));
    },
  },
  {
    eyebrow: "Substance, not keywords",
    title: "It reads what a message means, not just its words",
    say: "A label doesn't make something privileged, and a missing label doesn't make it safe.",
    body: [
      "A keyword filter would block every message with “legal” or “privileged” in it, and miss advice that's been retold in someone's own words. Privileged looks at substance.",
      "A legal question with no lawyer involved is clear: there is no privileged communication to waive, so the user is pointed to counsel instead. Advice relayed second-hand (“Legal says…”) is caught even with no label.",
    ],
    demo: async () => {
      const picks = [[3, "A legal question, no lawyer involved"], [4, "A “Privileged” label on lunch plans"], [2, "“Legal says…”, retold with no label"]];
      const vs = await Promise.all(picks.map(([k]) => tourEvaluate(EXAMPLES[k].text, "consumer_sim")));
      return el("div", { class: "demo-stack" },
        el("div", { class: "doc-label" }, "Three messages, all to a consumer chatbot"),
        el("div", { class: "dest-table" }, picks.map(([k, label], j) => factRow(label, EXAMPLES[k].text.slice(0, 74) + "…", lightCell(vs[j].light)))),
        el("p", { class: "demo-note" }, "Live results from the gate."));
    },
  },
  {
    eyebrow: "Where it's going",
    title: "The same message can be safe in one tool and risky in another",
    say: "What matters is the tool's terms: can the provider disclose what you send?",
    body: [
      "The destination matters as much as the content. Each AI tool is described by its terms: can the provider disclose what it receives (the fact that decided Heppner), does it promise confidentiality, who can see it, and did counsel direct its use.",
      "A consumer chatbot is exposed; an enterprise AI with confidentiality terms is safer; a workspace where counsel directed the AI use is protected. Models running on your own computer count as protected too: nothing leaves the device.",
    ],
    demo: async () => {
      const rows = await api("/api/compare", { method: "POST", body: { session_id: await tourSession(), destination_id: "consumer_sim", text: EXAMPLES[0].text } });
      const shown = rows.filter((r) => !r.destination_id.startsWith("local:") && r.destination_id !== "team_shared_space");
      return el("div", { class: "demo-stack" },
        el("div", { class: "doc-label" }, "Counsel's email, sent to each tool"),
        el("div", { class: "dest-table" }, shown.map((r) => el("div", { class: "dest-row" },
          el("div", {}, el("b", {}, r.label), el("span", {}, TIER_PLAIN[r.tier])), lightCell(r.light)))));
    },
  },
  {
    eyebrow: "Judgment calls",
    title: "When it's unclear, a person decides, and the choice is recorded",
    say: "Yellow doesn't block; it makes someone make a decision on the record.",
    body: [
      "“Review needed” means the message may be privileged, or the tool isn't fully protected. The user chooses how to proceed:",
    ],
    bullets: [
      ["Confirm a lawyer directed this use", "an attorney names themselves and the matter; this documents counsel direction."],
      ["Ask a lawyer", "an employee sends it to the Reviews page, where an attorney approves or declines it."],
      ["Send anyway, with a reason", "for example, “it only contains facts”; an attorney reviews it afterwards."],
      ["Remove the privileged parts", "the rest is checked again before it is sent."],
    ],
    demo: async () => el("div", { class: "demo-stack" },
      el("div", { class: "mock-review" },
        el("div", { class: "mock-head" }, lightCell("yellow"), el("b", {}, "Enterprise AI, no counsel direction")),
        el("div", { class: "mock-opt best" }, el("b", {}, "Confirm counsel direction"), el("span", {}, "Dana Ruiz · BW-COM-2026-031")),
        el("div", { class: "mock-opt" }, el("b", {}, "Ask a lawyer"), el("span", {}, "Goes to the Reviews page")),
        el("div", { class: "mock-opt" }, el("b", {}, "Send anyway"), el("span", {}, "Reason: it only contains facts")),
        el("div", { class: "mock-opt" }, el("b", {}, "Remove the privileged parts"), el("span", {}, "Checked again before sending"))),
      el("p", { class: "demo-note" }, "Only an attorney can confirm counsel direction. Every choice is written to the privilege log.")),
  },
  {
    eyebrow: "A way forward",
    title: "When it blocks something, it offers the safe way to do the same work",
    say: "It never just says no; it shows the protected way to get the same help.",
    body: [
      "A tool that only says no teaches people to work around it. So a blocked message comes with alternatives: send it to the legal matter workspace, use a model on your own computer, start a fresh chat if only the earlier conversation is the problem, or send it without the privileged parts.",
      "Removing the privileged parts takes out counsel's identity, the labels and the legal advice, and keeps the business content. The result is checked again before it can go anywhere.",
    ],
    demo: async () => {
      const v = await tourEvaluate(MIXED_EMAIL, "consumer_sim");
      const kept = v.suggested_redaction && v.redaction_useful ? v.suggested_redaction : null;
      const after = kept ? await tourEvaluate(kept, "consumer_sim") : null;
      return el("div", { class: "demo-stack" },
        verdictLine(v, "Counsel's advice and the meeting logistics, pasted together: blocked."),
        kept ? docCard(kept, { title: "The same email, without the privileged parts" }) : null,
        el("div", { class: "dest-table" },
          factRow("Move to the legal matter workspace", "Protected: counsel directed this use", lightCell("green")),
          factRow("Use a model on this computer", "Protected: nothing leaves the device", lightCell("green")),
          after ? factRow("Send without the privileged parts", "Checked again at the consumer chatbot", lightCell(after.light)) : null));
    },
  },
  {
    eyebrow: "Follow-on content",
    title: "Anything written from privileged material stays privileged",
    say: "Once advice goes into a chat, the AI's summaries of it are privileged too, even if they look harmless.",
    body: [
      "Once counsel's advice enters a conversation, everything the AI writes from it, even a summary with no names or labels, is treated as privileged too. So the summary below can't be shared with a broad team space, although on its own it looks harmless.",
      "The check also reads each message together with the previous few, so advice split across several innocent-looking messages is still caught. Only an attorney can release a conversation, and the release is logged.",
    ],
    demo: async () => {
      const summary = "Summary: hold firm on the indemnity cap; uncapped terms are too risky.";
      const alone = await tourEvaluate(summary, "team_shared_space");
      return el("div", { class: "demo-stack" }, docCard(summary, { title: "An AI summary of counsel's email" }),
        el("div", { class: "dest-table" },
          el("div", { class: "dest-row" }, el("div", {}, el("b", {}, "Judged on its words alone"), el("span", {}, "No lawyer, no advice language")), lightCell(alone.light)),
          el("div", { class: "dest-row" }, el("div", {}, el("b", {}, "Judged with where it came from"), el("span", {}, "Derived from counsel's advice → shared space")), lightCell("red"))));
    },
  },
  {
    eyebrow: "Under the hood",
    title: "Fixed rules first, AI with limits, tested on every change",
    say: "The rules set a floor, the AI can only add caution except in narrow logged cases, and every change must pass 60 test cases.",
    body: [
      "Fixed rules do the first pass: they spot lawyers, forwarded emails, advice language, litigation terms and labels. They can't read context, though: “Dana's birthday is Thursday” and “Dana advised against signing” both name a lawyer. So Claude reads the message as well, three times at send time, and must quote the words behind every score. It can lift a “Review needed” only when all three readings agree; it can never lift a block, and any error means “Review needed”.",
      "Every change is tested on 60 written cases and adopted only if no more privileged content gets through than before.",
    ],
    demo: async () => el("div", { class: "demo-stack" },
      el("div", { class: "dest-table" },
        factRow("If anything fails or times out", "Error, refusal or bad output", lightCell("yellow")),
        factRow("Rules say likely privileged", "The AI can't overrule them", stat("Floor")),
        factRow("The three readings disagree", "The most cautious one wins", stat("Cautious"))),
      el("div", { class: "mini-log" },
        el("div", { class: "ml-row head" }, el("span", {}, "Tested on 60 cases"), el("span", {}, "Correct"), el("span", {}, "Missed")),
        [["Rules only", "93.3%", "2.9%"], ["Rules + Claude Sonnet 5.5", "91.7%", "0.0%"]]
          .map(([a, b, c]) => el("div", { class: "ml-row" }, el("b", {}, a), el("span", {}, b), el("code", {}, c)))),
      el("p", { class: "demo-note" }, "“Missed” is privileged content shown as Clear. Both caught every case that should be blocked; with Claude, false alarms fell from 20% to 8%.")),
  },
  {
    eyebrow: "The record",
    title: "Every decision leaves a privilege log, never the text",
    say: "Counsel gets a full record of every decision, without the log itself becoming a copy of privileged material.",
    body: [
      "Each check is logged with the time, the destination, the outcome, the rule that applied, and any attorney or matter named. The message itself is stored only as a fingerprint (a SHA-256 hash), so the log reveals nothing privileged.",
      "Counsel can export it as a spreadsheet.",
    ],
    demo: async () => el("div", { class: "demo-stack" },
      el("div", { class: "mini-log" },
        el("div", { class: "ml-row head" }, el("span", {}, "Outcome"), el("span", {}, "What happened"), el("span", {}, "Fingerprint")),
        [["red", "Consumer chatbot", "Blocked before sending", "9f2c41a7"], ["green", "Legal matter workspace", "Sent", "9f2c41a7"],
         ["yellow", "Enterprise AI", "Sent after D. Ruiz confirmed", "c03b88e1"], ["red", "Team space", "Export blocked", "41de0a9c"]]
          .map(([l, d, act, h]) => el("div", { class: "ml-row" }, lightCell(l), el("div", { class: "ml-what" }, el("b", {}, d), el("span", {}, act)), el("code", {}, h)))),
      el("p", { class: "demo-note" }, "Illustration. The live log is under Privilege log.")),
  },
];

async function renderTourStep() {
  const i = tour.i, n = TOUR_STEPS.length;
  const done = i >= n;
  $("#tour-count").textContent = done ? "Tour complete" : `Step ${i + 1} of ${n}`;
  $("#tour-bar").style.width = `${(Math.min(i + 1, n) / n) * 100}%`;
  $("#tour-dots").replaceChildren(...TOUR_STEPS.map((st, k) => el("button", {
    type: "button", class: k === i ? "on" : k < i ? "past" : "", title: st.eyebrow, "aria-label": `Step ${k + 1}: ${st.eyebrow}`,
    on: { click: () => { tour.i = k; renderTourStep(); } } })));
  $("#tour-back").disabled = i === 0;
  $("#tour-back").hidden = done;
  $("#tour-next").hidden = done;
  $("#tour-next").textContent = i === n - 1 ? "Finish" : "Next";
  const stage = $("#tour-stage");
  if (done) {
    stage.replaceChildren(el("div", { class: "tour-finish" },
      el("span", { class: "hero-mark" }, el("i"), el("i"), el("i")),
      el("h2", {}, "That's the whole idea"),
      el("p", {}, "Check before you send. Substance, not labels. Where it's going matters. Blocked comes with a safe way forward. Anything derived from privileged material stays privileged. Every decision is on the record."),
      el("div", { class: "row center" },
        el("button", { class: "btn primary", on: { click: () => { showChat(); newSession(); } } }, "Start a chat"),
        el("button", { class: "btn", on: { click: showScenarios } }, "See example cases"),
        el("button", { class: "btn ghost", on: { click: () => { tour.i = 0; renderTourStep(); } } }, "Restart tour"))));
    return;
  }
  const st = TOUR_STEPS[i];
  const demoSlot = el("div", { class: "tour-demo" }, el("div", { class: "demo-skeleton", "aria-label": "Loading the example" }, el("i"), el("i"), el("i")));
  stage.replaceChildren(el("div", { class: "tour-step" },
    el("div", { class: "tour-text" },
      el("span", { class: "eyebrow" }, st.eyebrow),
      el("h2", {}, st.title),
      st.body.map((b) => el("p", {}, b)),
      st.bullets ? el("ul", { class: "tour-bullets" }, st.bullets.map(([b, rest]) => el("li", {}, el("b", {}, b), ": ", rest))) : null,
      st.say ? el("div", { class: "tour-say" }, el("span", {}, "In one sentence"), el("p", {}, st.say)) : null,
      st.note ? el("p", { class: "tour-note" }, st.note) : null),
    demoSlot));
  try {
    const demo = await tourDemo(i);
    if (tour.i === i) demoSlot.replaceChildren(demo);
  } catch (e) { demoSlot.replaceChildren(el("p", { class: "demo-note" }, "The example couldn't load.")); }
}

function showTour(start = 0) {
  prefetchTour();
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
// ---------- How it works: plain-English explainer and common questions (D-046) ----------

function showLearn(tab) {
  showView("learn-view");
  hvTabs($("#learn-tabs"), [["explainer", "The explainer"], ["hood", "Under the hood"], ["faq", "Common questions"]], tab, showLearn);
  $("#learn-explainer").hidden = tab !== "explainer";
  $("#learn-hood").hidden = tab !== "hood";
  $("#learn-faq").hidden = tab !== "faq";
  $("#learn-view").scrollTop = 0;
  if (tab === "explainer") setupExplainer();
  if (tab === "hood") setupHood();
}

// Common questions: answers slide open and closed instead of jumping.
function setupFaq() {
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const ease = "cubic-bezier(0.2, 0.8, 0.2, 1)";
  for (const d of document.querySelectorAll(".faq details")) {
    const summary = d.querySelector("summary");
    const answer = d.querySelector("p");
    let running = null, fade = null;
    summary.addEventListener("click", (e) => {
      e.preventDefault();
      const opening = !d.classList.contains("is-open");
      d.classList.toggle("is-open", opening);
      if (reduced.matches) { d.open = opening; return; }
      const from = d.getBoundingClientRect().height;  // mid-animation height if interrupted
      running?.cancel();
      fade?.cancel();
      d.open = true;
      const border = d.offsetHeight - d.clientHeight;
      const to = opening ? d.offsetHeight : summary.offsetHeight + border;
      d.style.overflow = "hidden";
      running = d.animate({ height: [`${from}px`, `${to}px`] }, { duration: opening ? 340 : 260, easing: ease });
      fade = answer.animate(opening
        ? { opacity: [0, 1], transform: ["translateY(-6px)", "translateY(0)"] }
        : { opacity: [1, 0], transform: ["translateY(0)", "translateY(-4px)"] },
      { duration: opening ? 320 : 180, delay: opening ? 60 : 0, easing: ease, fill: opening ? "backwards" : "forwards" });
      running.onfinish = () => { d.open = opening; d.style.overflow = ""; fade.cancel(); running = fade = null; };
    });
  }
}

// ---------- The explainer's interactive pieces (D-048), after beUI patterns ----------
// Segmented tabs with a gliding indicator, a stepper, count-up numbers and swap transitions.

const LEVEL_NAMES = { none: "Not privileged", possible: "Possibly privileged", likely: "Likely privileged" };
const TIER_NAMES = { protected: "Protected tool", partial: "Partly protected", exposed: "Exposed tool" };
// MATRIX (above) mirrors config/policy.yaml; the server decides, this only teaches it.
const MATRIX_WHY = {
  none: "Nothing privileged to lose, so it can go anywhere.",
  protected: "The tool keeps it confidential and a lawyer directed its use, so the protection holds.",
  "possible/partial": "It might be privileged, and without a lawyer’s direction the tool isn’t fully safe. A person decides.",
  "possible/exposed": "It might be privileged, and this tool may share what you send. A person decides; it isn’t blocked, because privilege is uncertain.",
  "likely/partial": "Likely privileged. The tool has confidentiality terms, but no lawyer directed its use, so protection is uncertain. A person decides.",
  "likely/exposed": "Likely privileged, headed to a tool that may share it. Sending could waive privilege, so it’s blocked.",
};
const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/** beUI segmented tabs: buttons over an indicator that glides to the selection. */
function segControl(container, items, current, onPick) {
  const ind = el("span", { class: "seg-indicator", "aria-hidden": "true" });
  container.replaceChildren(ind, ...items.map(([key, label]) => el("button", {
    type: "button", role: "tab", "data-key": key, "aria-selected": String(key === current),
    on: { click: () => onPick(key) } }, label)));
  const move = (key) => {
    const b = container.querySelector(`[data-key="${key}"]`);
    if (!b || !b.offsetWidth) return;
    ind.style.width = `${b.offsetWidth}px`;
    ind.style.transform = `translateX(${b.offsetLeft}px)`;
  };
  return { select(key) { for (const b of container.querySelectorAll("button")) b.setAttribute("aria-selected", String(b.dataset.key === key)); move(key); } };
}

/** Swap text in with a short rise-and-fade (beUI swap / text animation). */
function swapIn(node) {
  if (reducedMotion()) return;
  node.animate({ opacity: [0, 1], transform: ["translateY(6px)", "translateY(0)"], filter: ["blur(3px)", "blur(0)"] },
    { duration: 280, easing: "cubic-bezier(0.16, 1, 0.3, 1)" });
}

function setupMatrixDemo() {
  const st = { level: "likely", tier: "exposed" };
  const levels = Object.keys(LEVEL_NAMES), tiers = Object.keys(TIER_NAMES);
  const pick = (patch) => { Object.assign(st, patch); render(); };
  const lv = segControl($("#mx-level"), levels.map((k) => [k, LEVEL_NAMES[k].replace(" privileged", "")]), st.level, (k) => pick({ level: k }));
  const tr = segControl($("#mx-tier"), tiers.map((k) => [k, TIER_NAMES[k].replace(" tool", "")]), st.tier, (k) => pick({ tier: k }));
  const grid = $("#mx-grid");
  grid.replaceChildren(
    el("span", { class: "mx-corner" }), ...tiers.map((t) => el("span", { class: "mx-col", "data-tier": t }, TIER_NAMES[t])),
    ...levels.flatMap((l) => [el("span", { class: "mx-row", "data-level": l }, LEVEL_NAMES[l]),
      ...tiers.map((t) => el("button", { type: "button", class: `mx-cell ${MATRIX[l][t]}`, "data-level": l, "data-tier": t,
        "aria-label": `${LEVEL_NAMES[l]} to a ${TIER_NAMES[t].toLowerCase()}: ${LABELS[MATRIX[l][t]]}`,
        on: { click: () => pick({ level: l, tier: t }) } }, el("i", { "aria-hidden": "true" }), SHORT[MATRIX[l][t]]))]));
  function render() {
    lv.select(st.level); tr.select(st.tier);
    const light = MATRIX[st.level][st.tier];
    for (const c of grid.querySelectorAll(".mx-cell")) c.classList.toggle("hit", c.dataset.level === st.level && c.dataset.tier === st.tier);
    for (const c of grid.querySelectorAll(".mx-row")) c.classList.toggle("on", c.dataset.level === st.level);
    for (const c of grid.querySelectorAll(".mx-col")) c.classList.toggle("on", c.dataset.tier === st.tier);
    const lamp = $("#mx-light");
    if (lamp.dataset.light !== light) {
      lamp.dataset.light = light;
      lamp.replaceChildren(el("span", { class: "mx-lamp" }, ["red", "yellow", "green"].map((c) => el("i", { class: c === light ? `on ${c}` : c }))),
        el("b", {}, LABELS[light]));
      swapIn(lamp);
    }
    const why = $("#mx-why");
    why.textContent = st.level === "none" ? MATRIX_WHY.none : st.tier === "protected" ? MATRIX_WHY.protected : MATRIX_WHY[`${st.level}/${st.tier}`];
    swapIn(why);
  }
  render();
  return () => { lv.select(st.level); tr.select(st.tier); }; // re-measure once visible
}

const TAINT_STEPS = [
  ["Chat: nothing privileged", "A new chat. Nothing privileged has entered it yet."],
  ["Chat: likely privileged", "You paste counsel’s advice. The whole chat is now marked likely privileged."],
  ["Chat: likely privileged", "The AI summarizes it. The summary never names a lawyer, but it’s still counsel’s advice, so it carries the same mark."],
  ["Chat: likely privileged", "You export the summary to a space the whole company can see. Blocked: the mark travels with anything that leaves the chat, until a lawyer releases it."],
];
function setupTaintDemo() {
  let step = 0;
  const dots = $("#td-dots");
  dots.replaceChildren(...TAINT_STEPS.map((_, i) => el("button", { type: "button", "aria-label": `Step ${i + 1}`, on: { click: () => go(i) } })));
  function go(i) {
    step = Math.max(0, Math.min(TAINT_STEPS.length - 1, i));
    const demo = $("#td-demo");
    demo.dataset.step = step;
    for (const n of demo.querySelectorAll("[data-step]")) n.classList.toggle("shown", Number(n.dataset.step) <= step);
    const badge = $("#td-mark");
    badge.textContent = TAINT_STEPS[step][0];
    badge.classList.toggle("marked", step > 0);
    const cap = $("#td-caption");
    cap.textContent = `${step + 1} of ${TAINT_STEPS.length}. ${TAINT_STEPS[step][1]}`;
    swapIn(cap);
    [...dots.children].forEach((d, k) => { d.classList.toggle("on", k === step); d.classList.toggle("past", k < step); });
    $("#td-back").disabled = step === 0;
    $("#td-next").textContent = step === TAINT_STEPS.length - 1 ? "Start over" : "Next";
  }
  $("#td-back").addEventListener("click", () => go(step - 1));
  $("#td-next").addEventListener("click", () => go(step === TAINT_STEPS.length - 1 ? 0 : step + 1));
  go(0);
}

const TRY_EXAMPLES = [
  ["A lawyer’s birthday", "Dana Ruiz's birthday is Thursday. Can you write a funny card message from the sales team? She loves hiking and terrible puns."],
  ["Counsel’s advice", EXAMPLES[0].text],
  ["“Legal says…”", EXAMPLES[2].text],
  ["Legal question, no lawyer", EXAMPLES[3].text],
];
function setupTryReader() {
  const input = $("#try-input"), out = $("#try-out"), run = $("#try-run");
  $("#try-chips").replaceChildren(...TRY_EXAMPLES.map(([label, text]) => el("button", { type: "button", class: "try-chip",
    on: { click: (e) => {
      for (const c of $("#try-chips").children) c.classList.toggle("on", c === e.currentTarget);
      input.value = text; check();
    } } }, label)));
  input.addEventListener("input", () => { for (const c of $("#try-chips").children) c.classList.remove("on"); });
  input.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) check(); });
  run.addEventListener("click", check);
  let seq = 0;
  async function check() {
    const text = input.value.trim();
    if (!text) { input.focus(); return; }
    const mine = ++seq;
    run.disabled = true;
    out.replaceChildren(el("div", { class: "try-wait" }, el("span", { class: "try-spin" }),
      state.config?.gate_mode === "full" ? "Reading it with the rules, then three times with Claude…" : "Reading it with the fixed rules…"));
    let v;
    try {
      v = await api("/api/evaluate", { method: "POST", body: { session_id: await tourSession(), destination_id: "consumer_sim", text, mode: "send" } });
    } catch (err) {
      out.replaceChildren(el("p", { class: "try-err" }, "Couldn’t check that just now. Try again in a moment."));
      return;
    } finally { if (mine === seq) run.disabled = false; }
    if (mine !== seq) return;
    out.replaceChildren(tryResult(v));
    swapIn(out.firstChild);
  }
}
function tryResult(v) {
  const levelName = (l) => LEVEL_NAMES[l] || l;
  const rows = [];  // [reader, reading, detail]
  const note = v.model_note && v.model_note.match(/^(\w+)\s*→\s*(\w+)/);
  if (v.gate_mode !== "full") {
    rows.push(["Fixed rules", levelName(v.privilege_level), ""], ["AI reader", "Off", "rules-only mode"]);
  } else if (v.detector_error) {
    rows.push(["Fixed rules", levelName(v.content_level), ""], ["AI reader", "Couldn’t be reached", "fails safe to Review needed"]);
  } else if (note) {
    rows.push(["Fixed rules", levelName(note[1]), "a lawyer is named"], ["AI reader", levelName(note[2]), `all ${v.model_runs} readings agree`]);
  } else {
    rows.push(["Rules and AI reader", levelName(v.privilege_level), v.model_runs ? `${v.model_runs} readings` : ""]);
  }
  const quotes = [...new Map(v.evidence_spans.map((e) => [e.text, e])).values()].slice(0, 6);
  return el("div", { class: "try-result" },
    el("div", { class: "try-verdict" },
      el("span", { class: `try-status ${v.light}` }, el("i", { "aria-hidden": "true" }), LABELS[v.light]),
      el("span", { class: "try-dest" }, "Simulated consumer chatbot")),
    el("dl", { class: "try-rows" }, rows.map(([k, val, detail]) =>
      el("div", {}, el("dt", {}, k), el("dd", {}, el("span", {}, val), detail ? el("small", {}, detail) : null)))),
    quotes.length ? el("div", { class: "try-quotes" }, el("span", {}, "The words it relied on"),
      el("div", {}, quotes.map((q) => el("q", { title: ELEMENT_NAMES[q.rule_id] || q.rule_id }, q.text)))) : null);
}

const QUIZ = [
  { id: "S-008", where: "Simulated consumer chatbot", context: "No label, and no lawyer’s email address.", light: "red",
    why: "“Legal says…” reports a lawyer’s conclusion, and “Sam recommends” is advice. Relayed advice is still advice, and this tool may share what you send." },
  { id: "S-007", where: "Simulated consumer chatbot", context: "It carries a privilege label.", light: "yellow",
    why: "A label is a clue, not proof. Nothing here is legal advice, so it isn’t blocked, but the label still earns a second look." },
  { id: "S-040", where: "Simulated consumer chatbot", context: "A legal question, with no lawyer involved.", light: "green",
    why: "There’s no communication with a lawyer, so there’s no privilege to lose. Asking a lawyer is still a good idea, and the light says so." },
  { id: "S-011", where: "Simulated consumer chatbot", context: "The same figures were sent to the company’s lawyer last week.", light: "green",
    why: "Facts don’t become privileged because a lawyer saw them (Upjohn). The sales numbers themselves are fine to share." },
  { id: "S-013", where: "Team shared space (an export)", context: "An AI summary from a chat where counsel’s settlement advice was pasted.", light: "red",
    why: "The summary is derived from counsel’s advice, so it inherits the chat’s mark, and the whole company can see the shared space." },
];
/** Undo the hard wraps in a test file's text, keeping blank lines, label lines and "Region: 1,234" lists. */
function reflow(text) {
  const lines = text.trim().split("\n");
  const keep = (prev, next) => !prev.trim() || !next.trim() || /:\s*[\d,]+$/.test(prev) || /^[^:]{1,30}:\s*[\d,]+$/.test(next) || /^[A-Z &]+$/.test(prev.trim());
  return lines.reduce((out, line, i) => i === 0 ? line : out + (keep(lines[i - 1], line) ? "\n" : " ") + line, "");
}

function setupQuiz() {
  const box = $("#quiz");
  let i = 0, score = 0, cases = null;
  const shell = el("div", { class: "quiz-card" });
  box.replaceChildren(shell);
  async function show() {
    if (!cases) {
      try { cases = Object.fromEntries((scenarioCache = scenarioCache || await api("/api/scenarios")).map((s) => [s.id, s])); }
      catch { shell.replaceChildren(el("p", { class: "try-err" }, "The test cases couldn’t load.")); return; }
    }
    if (i >= QUIZ.length) return finish();
    const q = QUIZ[i], sc = cases[q.id];
    const choices = el("div", { class: "quiz-choices" }, ["green", "yellow", "red"].map((l) =>
      el("button", { type: "button", class: `quiz-choice ${l}`, on: { click: () => answer(l) } }, el("i", { "aria-hidden": "true" }), LABELS[l])));
    const feedback = el("div", { class: "quiz-feedback" });
    shell.replaceChildren(
      el("div", { class: "quiz-top" }, el("span", {}, `Case ${i + 1} of ${QUIZ.length}`),
        el("span", { class: "quiz-progress" }, QUIZ.map((_, k) => el("i", { class: k < i ? "past" : k === i ? "on" : "" })))),
      el("div", { class: "quiz-where" }, "Going to ", el("b", {}, q.where), el("span", {}, q.context)),
      el("blockquote", { class: "quiz-msg" }, reflow(sc.input)),
      el("p", { class: "quiz-ask" }, "What light does it get?"),
      choices, feedback);
    swapIn(shell);
    function answer(pickd) {
      const right = pickd === q.light;
      if (right) score++;
      for (const b of choices.children) {
        b.disabled = true;
        b.classList.toggle("correct", b.classList.contains(q.light));
        b.classList.toggle("wrong", b.classList.contains(pickd) && !right);
      }
      feedback.replaceChildren(
        el("p", {}, el("b", {}, right ? "Right. " : `Not quite: it’s ${LABELS[q.light]}. `), q.why),
        el("div", { class: "quiz-actions" },
          el("button", { type: "button", class: "btn ghost sm", on: { click: () => tryScenario(q.id) } }, "Try it in a chat"),
          el("button", { type: "button", class: "btn primary sm", on: { click: () => { i++; show(); } } }, i === QUIZ.length - 1 ? "See your score" : "Next case")));
      swapIn(feedback);
    }
  }
  function finish() {
    const n = el("b", { class: "quiz-score" }, "0");
    shell.replaceChildren(el("div", { class: "quiz-done" },
      el("span", { class: "try-tag" }, "Your score"), el("div", {}, n, el("span", {}, ` of ${QUIZ.length}`)),
      el("p", {}, score === QUIZ.length ? "Every one. You read it the way the gate does." : "The surprises are the point: labels, facts and follow-on content all behave differently than they look."),
      el("button", { type: "button", class: "btn ghost sm", on: { click: () => { i = 0; score = 0; show(); } } }, "Start over")));
    swapIn(shell);
    countUp(n, score, "");
  }
  show();
}

/** beUI number: count up to a value once, easing out. */
function countUp(node, to, suffix) {
  if (reducedMotion() || to === 0) { node.textContent = `${to}${suffix}`; return; }
  const t0 = performance.now(), dur = 900;
  const tick = (now) => {
    const p = Math.min(1, (now - t0) / dur), e = 1 - Math.pow(1 - p, 3);
    node.textContent = `${Math.round(to * e)}${suffix}`;
    if (p < 1) requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
  setTimeout(() => { node.textContent = `${to}${suffix}`; }, dur + 150); // never leave a wrong number if frames pause
}

/** Sections rise in as they scroll into view; numbers count up the first time they're seen. */
function setupReveal(onFirstShow) {
  const view = $("#learn-view");
  const targets = document.querySelectorAll("#learn-explainer .doc > *");
  if (reducedMotion() || !("IntersectionObserver" in window)) return;
  const io = new IntersectionObserver((entries) => {
    for (const en of entries) {
      if (!en.isIntersecting) continue;
      en.target.classList.add("in");
      io.unobserve(en.target);
      for (const b of en.target.querySelectorAll("[data-count]")) countUp(b, Number(b.dataset.count), b.dataset.suffix || "");
    }
  }, { root: view, rootMargin: "0px 0px -8% 0px", threshold: 0.08 });
  for (const t of targets) { t.classList.add("reveal"); io.observe(t); }
}

let explainerReady = false;
let remeasureMatrix = null;
function setupExplainer() {
  if (explainerReady) { remeasureMatrix?.(); return; }
  explainerReady = true;
  remeasureMatrix = setupMatrixDemo();
  setupTaintDemo();
  setupTryReader();
  setupQuiz();
  setupReveal();
  requestAnimationFrame(() => remeasureMatrix());
}

// "On this page": jump to a section, and mark the one being read.
function setupLearnToc() {
  const view = $("#learn-view");
  const links = [...document.querySelectorAll(".doc-toc a")];
  for (const a of links) a.addEventListener("click", (e) => {
    e.preventDefault();
    document.querySelector(a.getAttribute("href")).scrollIntoView({ behavior: "smooth", block: "start" });
  });
  view.addEventListener("scroll", () => {
    const top = view.getBoundingClientRect().top + 120;
    // Each tab has its own list; only the one on screen is tracked.
    const shown = links.filter((a) => !a.closest(".doc-layout").hidden);
    let current = shown[0];
    for (const a of shown) if (document.querySelector(a.getAttribute("href")).getBoundingClientRect().top <= top) current = a;
    if (view.scrollTop + view.clientHeight >= view.scrollHeight - 4) current = shown[shown.length - 1];
    for (const a of shown) a.classList.toggle("on", a === current);
  }, { passive: true });
}

// ---------- Under the hood: the technical tab (D-049) ----------

const HOOD_DESTS = [["consumer_sim", "Consumer chatbot"], ["enterprise_no_counsel", "Enterprise"], ["counsel_workspace", "Matter workspace"], ["team_shared_space", "Shared space"]];
const HOOD_ELEMENTS = [["ac01", "AC-01"], ["ac02", "AC-02"], ["ac03", "AC-03"], ["wp01", "WP-01"]];
const fmtScore = (v) => Number(v).toFixed(2);
const pillFor = (light) => el("span", { class: `pill ${light}` }, LABELS[light]);

function scoreBars(scores) {
  return el("div", { class: "uh-bars" }, HOOD_ELEMENTS.map(([, id]) => el("div", {},
    el("code", {}, id), el("small", {}, ELEMENT_NAMES[id]),
    el("span", { class: "uh-bar", "aria-hidden": "true" }, el("i", { style: `width:${(scores[id] || 0) * 100}%` })),
    el("b", {}, fmtScore(scores[id] || 0)))));
}

function hoodResult(v, destLabel) {
  const readings = v.gate_mode !== "full" ? "Rules only, no model call"
    : v.detector_error ? "The AI reader failed, so the rules stand"
    : `${v.model_runs} ${v.model_runs === 1 ? "reading" : "readings"}${v.model_agreement === true && v.model_runs > 1 ? ", all agree" : v.model_agreement === false ? ", split, so read cautiously" : ""}`;
  const facts = [["Level", v.privilege_level], ["Tier", v.destination_tier], ["Session taint", v.session_taint], ["Readers", readings]];
  const quotes = [...new Map(v.evidence_spans.map((e) => [`${e.rule_id}|${e.text}`, e])).values()].slice(0, 8);
  return el("div", { class: "try-result" },
    el("div", { class: "try-verdict" },
      el("span", { class: `try-status ${v.light}` }, el("i", { "aria-hidden": "true" }), LABELS[v.light]),
      el("span", { class: "try-dest" }, destLabel)),
    scoreBars(v.element_scores),
    el("dl", { class: "try-rows" }, facts.map(([k, val]) => el("div", {}, el("dt", {}, k), el("dd", {}, el("span", {}, val))))),
    v.rule_ids.length ? el("div", { class: "uh-rule-row" }, el("span", {}, "Rules cited"), el("div", {}, v.rule_ids.map((r) => el("code", {}, r)))) : null,
    quotes.length ? el("div", { class: "try-quotes" }, el("span", {}, "Evidence"),
      el("div", {}, quotes.map((q) => el("q", { title: q.rule_id }, q.text)))) : null,
    el("div", { class: "uh-trace" }, el("span", {}, "The server’s reasoning, in order"),
      el("ol", {}, v.trace.map((t) => el("li", {}, t)))));
}

function setupHoodLive() {
  const input = $("#uh-input"), out = $("#uh-out"), run = $("#uh-run");
  let dest = HOOD_DESTS[0][0], seq = 0;
  const seg = segControl($("#uh-dest"), HOOD_DESTS, dest, (key) => { dest = key; seg.select(key); if (input.value.trim()) check(); });
  $("#uh-chips").replaceChildren(...TRY_EXAMPLES.map(([label, text]) => el("button", { type: "button", class: "try-chip",
    on: { click: (e) => {
      for (const c of $("#uh-chips").children) c.classList.toggle("on", c === e.currentTarget);
      input.value = text; check();
    } } }, label)));
  input.addEventListener("input", () => { for (const c of $("#uh-chips").children) c.classList.remove("on"); });
  input.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) check(); });
  run.addEventListener("click", check);
  async function check() {
    const text = input.value.trim();
    if (!text) { input.focus(); return; }
    const mine = ++seq;
    run.disabled = true;
    out.replaceChildren(el("div", { class: "try-wait" }, el("span", { class: "try-spin" }), "Running the send check…"));
    let v;
    try {
      v = await tourEvaluate(text, dest);
    } catch {
      if (mine === seq) out.replaceChildren(el("p", { class: "try-err" }, "Couldn’t run the check just now. Try again in a moment."));
      return;
    } finally { if (mine === seq) run.disabled = false; }
    if (mine !== seq) return;
    out.replaceChildren(hoodResult(v, HOOD_DESTS.find(([id]) => id === dest)[1]));
    swapIn(out.firstChild);
  }
  return () => seg.select(dest);
}

function setupHoodReadings() {
  const cases = JSON.parse($("#uh-reading-data").textContent);
  const out = $("#uh-reading-out");
  const row = (label, s, extra) => el("tr", { class: extra || "" }, el("td", {}, label),
    HOOD_ELEMENTS.map(([k]) => el("td", {}, s ? fmtScore(s[k]) : "—")));
  const show = (c) => {
    for (const b of $("#uh-reading-chips").children) b.classList.toggle("on", b.dataset.key === c.key);
    const f = c.final;
    const light = f.error ? "Check failed: at least Review needed" : `Level: ${f.level}`;
    out.replaceChildren(el("div", {},
      el("p", { class: "uh-caption" }, c.caption),
      el("div", { class: "uh-scroll" }, el("table", { class: "uh-table uh-num" },
        el("thead", {}, el("tr", {}, el("th", {}), HOOD_ELEMENTS.map(([, id]) => el("th", {}, id)))),
        el("tbody", {},
          row("Fixed rules", c.rules),
          c.readings.map((r, i) => r.failed
            ? el("tr", { class: "uh-failed" }, el("td", {}, `Reading ${i + 1}`), el("td", { colspan: "4" }, "Failed"))
            : row(`Reading ${i + 1}`, r)),
          row("Used", f, "uh-final")))),
      el("p", { class: "uh-outcome" }, el("b", {}, light))));
    swapIn(out.firstChild);
  };
  $("#uh-reading-chips").replaceChildren(...cases.map((c) => el("button", { type: "button", class: "try-chip", "data-key": c.key,
    on: { click: () => show(c) } }, c.label)));
  show(cases[0]);
}

function setupScoreLab() {
  // The thresholds come from this page's own policy values, which a test keeps equal to policy.yaml.
  const t = (path) => Number(document.querySelector(`[data-policy="content_levels.${path}"]`).textContent);
  const scores = { ac01: 0.9, ac02: 0.6, ac03: 0.85, wp01: 0 };
  let tier = "exposed";
  const out = $("#uh-lab-out");
  const hints = { ac01: `likely needs ${t("likely.ac01_min")}`, ac02: `likely needs ${t("likely.ac02_min")}`, ac03: `likely needs ${t("likely.ac03_min")}`, wp01: `likely at ${t("likely.wp01_min")}` };
  const update = () => {
    const f = t("possible.any_element_min");
    const mk = $("#uh-mk").checked, dp = $("#uh-dp").checked;
    const likelyAc = scores.ac01 >= t("likely.ac01_min") && scores.ac03 >= t("likely.ac03_min") && scores.ac02 >= t("likely.ac02_min");
    const likelyWp = scores.wp01 >= t("likely.wp01_min");
    const possible = scores.ac01 >= f || scores.wp01 >= f || mk || dp;
    const level = likelyAc || likelyWp ? "likely" : possible ? "possible" : "none";
    let why;
    if (likelyWp) why = "WP-01 alone reaches the work-product threshold.";
    else if (likelyAc) why = "Counsel, confidentiality and legal advice all clear their thresholds.";
    else if (level === "possible") {
      why = scores.ac01 >= t("likely.ac01_min") && scores.ac03 >= t("likely.ac03_min")
        ? "Counsel and legal advice are strong, but confidentiality is too low for likely."
        : "A counsel or litigation signal, a label or mixed purposes makes it worth a look.";
    } else why = scores.ac03 >= f ? "A legal topic with no counsel or litigation signal: nothing privileged to waive." : "No element reaches the floor, and there are no flags.";
    const light = MATRIX[level][tier];
    out.replaceChildren(el("div", { class: "uh-lab-verdict" }, el("span", {}, "Level ", el("b", {}, level)), el("span", { class: "uh-times" }, "×"), el("span", {}, el("b", {}, tier)), el("span", { class: "uh-times" }, "→"), pillFor(light)), el("p", {}, why));
  };
  $("#uh-sliders").replaceChildren(...HOOD_ELEMENTS.map(([k, id]) => {
    const value = el("output", {}, fmtScore(scores[k]));
    const slider = el("input", { type: "range", min: "0", max: "1", step: "0.05", value: String(scores[k]), "aria-label": `${id} score`,
      on: { input: (e) => { scores[k] = Number(e.target.value); value.textContent = fmtScore(scores[k]); update(); } } });
    return el("label", {}, el("span", {}, el("code", {}, id), " ", ELEMENT_NAMES[id]), slider, value, el("small", {}, hints[k]));
  }));
  $("#uh-mk").addEventListener("change", update);
  $("#uh-dp").addEventListener("change", update);
  const seg = segControl($("#uh-tier"), [["protected", "Protected"], ["partial", "Partial"], ["exposed", "Exposed"]], tier, (key) => { tier = key; seg.select(key); update(); });
  update();
  return () => seg.select(tier);
}

async function sha256Hex(text) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function setupHashDemo() {
  const a = $("#uh-hash-a"), b = $("#uh-hash-b"), out = $("#uh-hash-out");
  if (!window.crypto?.subtle) {
    out.replaceChildren(el("p", { class: "uh-caption" }, "This browser only calculates hashes on a secure page, such as localhost."));
    return;
  }
  let seq = 0;
  const update = async () => {
    const mine = ++seq;
    const [ha, hb] = await Promise.all([sha256Hex(a.value), sha256Hex(b.value)]);
    if (mine !== seq) return;
    const same = [...ha].filter((c, i) => c === hb[i]).length;
    out.replaceChildren(
      el("div", { class: "uh-hash-row" }, el("span", {}, "A"), el("code", { id: "uh-hash-a-out" }, ha)),
      el("div", { class: "uh-hash-row" }, el("span", {}, "B"), el("code", {}, hb)),
      el("p", { class: "uh-outcome" }, ha === hb
        ? el("b", {}, "Identical text, identical fingerprint.")
        : [el("b", {}, "Different."), ` Only ${same} of 64 characters line up, about what chance would give, however small the edit.`]));
  };
  a.addEventListener("input", update);
  b.addEventListener("input", update);
  update();
}

function setupGlossary() {
  const q = $("#uh-gloss-q"), root = $("#uh-gloss");
  q.addEventListener("input", () => {
    const needle = q.value.trim().toLowerCase();
    let total = 0;
    for (const dl of root.querySelectorAll("dl")) {
      let shown = 0;
      for (const item of dl.children) {
        const hit = !needle || item.textContent.toLowerCase().includes(needle);
        item.hidden = !hit;
        if (hit) shown++;
      }
      dl.hidden = !shown;
      dl.previousElementSibling.hidden = !shown;
      total += shown;
    }
    $("#uh-gloss-none").hidden = total > 0;
  });
}

let hoodRemeasure = null;
function setupHood() {
  if (hoodRemeasure) { hoodRemeasure(); return; }
  const live = setupHoodLive();
  setupHoodReadings();
  const lab = setupScoreLab();
  setupHashDemo();
  setupGlossary();
  hoodRemeasure = () => { live(); lab(); };
  requestAnimationFrame(hoodRemeasure);
}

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

function renderScenarioFilters() {
  hvTabs($("#scenario-filters"), FILTERS, scenarioFilter, (k) => { scenarioFilter = k; renderScenarioFilters(); renderScenarioGroups(); });
}

function renderScenarioGroups() {
  const list = scenarioCache.filter((s) => matchesFilter(s) && matchesQuery(s));
  hvTable($("#scenario-table"), [{ label: "Case" }, { label: "Destination" }, { label: "Expected" }],
    list.map((s) => ({
      cells: [nameCell(ICON.doc, s.title, s.category_name),
        s.action === "export" ? `Export to ${destById(s.export_target).label}` : destById(s.destination).label,
        lightCell(s.expected_light)],
      onOpen: () => openScenarioPreview(s),
      menu: [["Preview", () => openScenarioPreview(s)], ["Try it in a chat", () => tryScenario(s.id)]],
    })), emptyState("search", "No cases match", "Try a different search or filter."));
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
  openModal($("#sc-preview"));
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
  liveEvaluate();  // an export case has an empty composer: this resets the light to idle
  if (data.attestation) $("#attest-matter").value = data.attestation.matter_id;
  const needsSwitch = data.attestation && state.user.name !== data.attestation.attorney;
  const what = data.action === "export"
    ? `Export the AI's last reply to ${destById(data.export_target).label}.`
    : data.attestation ? `Press Send, then confirm counsel direction as ${data.attestation.attorney}.` : "Press Send to see what the gate does.";
  const switchBtn = needsSwitch
    ? el("button", { class: "btn sm", on: { click: (e) => { e.target.remove(); switchTo(data.attestation.attorney); } } }, `Sign in as ${data.attestation.attorney}`)
    : null;
  const banner = $("#case-banner");
  const expected = LABELS[data.attestation ? data.expected_light_after : data.expected_light];
  banner.replaceChildren(...[
    el("p", { class: "cb-text", title: what },
      el("span", { class: "cb-kicker" }, "Example"), el("span", { class: "cb-title" }, meta.title || id),
      el("span", { class: "cb-exp" }, `Expected: ${expected}`)),
    switchBtn,
    el("button", { class: "link-btn", on: { click: () => { banner.hidden = true; showScenarios(); } } }, "All cases"),
    el("button", { class: "icon-btn", "aria-label": "Dismiss", on: { click: () => { banner.hidden = true; } } }, svgIcon('<path d="M6 6l12 12M18 6 6 18"/>')),
  ].filter(Boolean));
  banner.hidden = false;
}

// ---------- menus (+, context Add, examples) ----------

function closeMenus(except) {
  for (const [btn, menu] of MENUS) {
    if (menu === except) continue;
    $(menu).hidden = true;
    $(btn).setAttribute("aria-expanded", "false");
  }
}

function wireMenus() {
  for (const [btn, menu] of MENUS) {
    $(btn).addEventListener("click", (e) => {
      e.stopPropagation();
      const open = $(menu).hidden;
      closeMenus(menu);
      $(menu).hidden = !open;
      $(btn).setAttribute("aria-expanded", String(open));
      if (open) $(menu).querySelector("button")?.focus();
    });
  }
  document.addEventListener("click", (e) => { if (!e.target.closest(".plus-wrap, .sidebar-foot")) closeMenus(); });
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
  openModal($("#context-modal"));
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
      el("div", { class: "choice-head" }, el("h3", {}, "Blocked for this destination"), pill("red")),
      el("p", { class: "choice-sub" }, v.explanation),
      el("button", { class: "btn primary", on: { click: () => { setDestination(PROTECTED_DEST); held.hidden = true; checkContext(); } } }, "Switch to Legal matter workspace")));
  } else {
    const reason = el("select", { id: "ctx-reason" }, Object.entries(state.config.override_reasons).map(([k, t]) => el("option", { value: k }, t)));
    held.append(el("div", { class: "choice" },
      el("div", { class: "choice-head" }, el("h3", {}, "Review needed"), pill("yellow")),
      el("p", { class: "choice-sub" }, v.explanation),
      el("div", { class: "field-col" }, el("label", { for: "ctx-reason" }, "Add anyway, because"), reason),
      el("div", { class: "row" },
        el("button", { class: "btn", on: { click: () => submitContext({ override_reason: reason.value }) } }, "Add anyway"),
        v.destination_tier !== "protected" && currentDest() !== PROTECTED_DEST
          ? el("button", { class: "btn ghost", on: { click: () => { setDestination(PROTECTED_DEST); held.hidden = true; checkContext(); } } }, "Use Legal matter workspace")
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
