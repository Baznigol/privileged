// Privileged browser extension: the light on other AI sites (D-062).
//
// Watches the site's message box, shows the three-lamp light beside its Send button, and holds
// every send until the Privileged server says it may go. Green goes. Yellow goes with a reason
// or a redaction. Red is blocked unless a lawyer overrides it. The server decides and logs;
// this script only asks and shows. If the extension isn't connected, sends are held until it is
// (never fail open), and the light says so.

(() => {
  // Each site's message box and Send button. Sites change their pages; when one does, update here.
  const SITES = {
    "chatgpt.com": {
      editor: "#prompt-textarea, div.ProseMirror[contenteditable='true'], textarea[name='prompt']",
      send: "button[data-testid='send-button'], #composer-submit-button, button[aria-label='Send'], button[aria-label='Send message']",
      conversation: /^\/u?c\/[\w-]+/,   // /c/… signed in, /uc/… signed out
    },
    "claude.ai": {
      editor: "div.ProseMirror[contenteditable='true'], [data-testid='chat-input'][contenteditable='true']",
      send: "button[aria-label='Send message'], button[aria-label='Send Message'], button[aria-label='Send']",
      conversation: /^\/chat\/[\w-]+/,
    },
  };
  const HOST = location.hostname.replace(/^www\./, "");
  const SITE = SITES[HOST];
  if (!SITE) return;
  // After the extension is reloaded or updated, an older copy of this script can still be on the
  // page, cut off from the extension. Each copy steps aside once it's cut off; the newest one works.
  const alive = () => { try { return !!chrome.runtime?.id; } catch (_) { return false; } };
  document.querySelectorAll("privileged-gate").forEach((e) => e.remove());
  console.info("[Privileged] watching this page for messages to check.");

  const LABELS = { green: "Clear", yellow: "Review needed", red: "Blocked" };

  // ---------- talking to the background worker ----------
  const bg = (msg) => new Promise((resolve) => {
    try { chrome.runtime.sendMessage(msg, (r) => resolve(chrome.runtime.lastError ? null : r)); } catch (_) { resolve(null); }
  });
  const api = (method, path, body) => bg({ type: "api", method, path, body }).then((r) => r || { ok: false, status: 0, data: {} });

  let state = { connected: false };
  async function loadStatus(refresh) {
    state = (await bg({ type: "status", refresh })) || { connected: false };
    render();
  }
  const destination = () => state.siteDest?.[HOST] || "consumer_sim";
  const destLabel = () => (state.destinations || []).find((d) => d.id === destination())?.label || destination();

  // ---------- the page: message box and Send button ----------
  // The site's own selectors first; if a redesign breaks them, any visible message box and Send button.
  const GENERIC_EDITOR = "textarea, [contenteditable='true'], [contenteditable='plaintext-only']";
  const GENERIC_SEND = "button[aria-label*='send' i], button[data-testid*='send' i], button[type='submit']";
  const visible = (e) => e.offsetParent !== null && e.getBoundingClientRect().width > 40;
  const editor = () => {
    let all = [...document.querySelectorAll(SITE.editor)].filter(visible);
    if (!all.length) all = [...document.querySelectorAll(GENERIC_EDITOR)].filter(visible);
    return all[all.length - 1] || null;
  };
  const sendButton = () => {
    let all = [...document.querySelectorAll(SITE.send)].filter((b) => b.offsetParent !== null);
    if (!all.length) {
      const form = editor()?.closest("form");
      all = [...(form || document).querySelectorAll(GENERIC_SEND)].filter((b) => b.offsetParent !== null);
    }
    return all[all.length - 1] || null;
  };
  const isSend = (t) => { const b = t.closest?.("button"); return !!b && (b.matches(SITE.send) || b === sendButton()); };
  const getText = (ed = editor()) => (ed ? (ed.value !== undefined && ed.tagName === "TEXTAREA" ? ed.value : ed.innerText) : "").trim();
  function setText(text) {
    const ed = editor();
    if (!ed) return;
    ed.focus();
    if (ed.tagName === "TEXTAREA") {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set.call(ed, text);
      ed.dispatchEvent(new Event("input", { bubbles: true }));
    } else {
      document.execCommand("selectAll", false);
      document.execCommand("insertText", false, text);
    }
  }

  // ---------- one Privileged chat per conversation on the site, so taint follows it ----------
  let sessionId = null, sessionKey = null;
  const convKey = () => { const m = location.pathname.match(SITE.conversation); return m ? HOST + m[0] : null; };
  async function ensureSession() {
    const key = convKey();
    if (sessionId && key === sessionKey) return sessionId;
    if (sessionId && !sessionKey && key) {        // a new chat just got its address: keep its session
      await bg({ type: "setSession", key, id: sessionId });
      sessionKey = key;
      return sessionId;
    }
    if (key) {
      const saved = await bg({ type: "getSession", key });
      if (saved) { sessionId = saved; sessionKey = key; return saved; }
    }
    const r = await api("POST", "/api/extension/session", { site: HOST });
    if (!r.ok) throw new Error(r.data?.detail || "Couldn't start a Privileged chat.");
    sessionId = r.data.id; sessionKey = key;
    if (key) await bg({ type: "setSession", key, id: sessionId });
    return sessionId;
  }
  let lastPath = location.pathname;
  setInterval(() => {
    if (location.pathname === lastPath) return;
    lastPath = location.pathname;
    const key = convKey();
    if (sessionKey && key !== sessionKey) { sessionId = null; sessionKey = null; }   // another conversation
    if (!key && sessionKey) { sessionId = null; sessionKey = null; }                  // a new chat
    light = null; closeCard(); render();
  }, 500);

  // ---------- the light and the card (in a shadow root, so the site's styles can't touch them) ----------
  const host = document.createElement("privileged-gate");
  host.style.cssText = "all: initial; position: fixed; z-index: 2147483647; top: 0; left: 0;";
  const root = host.attachShadow({ mode: "closed" });
  const sheet = new CSSStyleSheet();
  sheet.replaceSync(`
    /* The app's look (D-032): warm ivory, ink, hairlines, Inter over Source Serif 4. */
    :host {
      --bg: rgba(252, 251, 249, .92); --surface: #ffffff; --ink: #0f0e0d; --text: #2b2926; --muted: #75716b; --faint: #a19c95;
      --line: rgba(15, 14, 13, .09); --line-strong: rgba(15, 14, 13, .16); --tag: rgba(15, 14, 13, .05);
      --shadow: 0 24px 60px -18px rgba(15, 14, 13, .28), 0 2px 6px rgba(15, 14, 13, .06);
      --red: #ff4d4d; --amber: #f5b72a; --green: #2fd67b; --solid: #fcfbf9;
    }
    @media (prefers-color-scheme: dark) {
      :host {
        --bg: rgba(26, 25, 24, .92); --surface: #222120; --ink: #f5f3ef; --text: #dedad4; --muted: #9a958e; --faint: #6f6b65;
        --line: rgba(255, 255, 255, .08); --line-strong: rgba(255, 255, 255, .14); --tag: rgba(255, 255, 255, .06);
        --shadow: 0 24px 60px -18px rgba(0, 0, 0, .7), 0 0 0 1px rgba(255, 255, 255, .04); --solid: #1a1918;
      }
    }
    .chip, .card { font-family: "Privileged Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; font-size: 13px; line-height: 1.5;
      color: var(--text); -webkit-font-smoothing: antialiased; letter-spacing: -0.005em; box-sizing: border-box; }
    .chip *, .card * { box-sizing: border-box; }
    [hidden] { display: none !important; }

    /* The light: a quiet capsule in the composer's button row. */
    .chip { position: fixed; display: flex; align-items: center; gap: 7px; height: 26px; padding: 0 10px 0 4px; border-radius: 999px;
      background: var(--surface); color: var(--ink); border: 1px solid var(--line-strong); box-shadow: 0 1px 2px rgba(15, 14, 13, .06);
      cursor: pointer; white-space: nowrap; user-select: none; font-size: 12px; font-weight: 550; transition: border-color .15s, box-shadow .2s; }
    .chip:hover { border-color: var(--ink); box-shadow: 0 4px 14px -6px rgba(15, 14, 13, .3); }
    .lamps { display: inline-flex; gap: 3px; padding: 4px 6px; border-radius: 999px; background: #0b0a09; box-shadow: inset 0 0 0 1px rgba(255, 255, 255, .06); }
    .lamps i { width: 6px; height: 6px; border-radius: 50%; background: #2c2a27; display: block; transition: background .25s, box-shadow .25s; }
    [data-light="red"] .lamps .r { background: var(--red); box-shadow: 0 0 8px 1px rgba(255, 77, 77, .7); }
    [data-light="yellow"] .lamps .y { background: var(--amber); box-shadow: 0 0 8px 1px rgba(245, 183, 42, .65); }
    [data-light="green"] .lamps .g { background: var(--green); box-shadow: 0 0 8px 1px rgba(47, 214, 123, .6); }
    [data-light="busy"] .lamps i { animation: scan 1.1s ease-in-out infinite; }
    [data-light="busy"] .lamps .y { animation-delay: .15s; } [data-light="busy"] .lamps .g { animation-delay: .3s; }
    @keyframes scan { 40% { background: #8f8b85; box-shadow: 0 0 6px rgba(255, 255, 255, .35); } }

    /* The card. */
    .card { position: fixed; width: 380px; max-width: calc(100vw - 24px); padding: 14px 16px 12px; border-radius: 18px; overflow-y: auto; overscroll-behavior: contain;
      background: var(--bg); border: 1px solid var(--line-strong); box-shadow: var(--shadow);
      backdrop-filter: blur(24px) saturate(1.5); -webkit-backdrop-filter: blur(24px) saturate(1.5);
      animation: rise .18s cubic-bezier(.2, .8, .2, 1); }
    @keyframes rise { from { opacity: 0; transform: translateY(6px) scale(.985); } }
    .card::before { content: "Privileged"; display: block; margin-bottom: 8px; font-size: 10.5px; font-weight: 600; letter-spacing: .12em;
      text-transform: uppercase; color: var(--faint); }
    .head { display: flex; align-items: center; gap: 10px; margin: 0 0 6px; color: var(--ink);
      font-family: "Privileged Serif", Georgia, serif; font-weight: 600; font-size: 19px; letter-spacing: -0.01em; line-height: 1.25; }
    .head .lamps { padding: 4px 6px; }
    .why { margin: 0 0 10px; color: var(--text); font-size: 13px; }
    .rules { display: flex; flex-wrap: wrap; gap: 4px; margin: 0 0 10px; }
    .rules span { font: 500 10.5px/1 "Privileged Mono", ui-monospace, Menlo, monospace; letter-spacing: .02em; padding: 5px 7px; border-radius: 6px;
      background: var(--tag); color: var(--muted); border: 1px solid var(--line); }
    .redaction { margin: 0 0 4px; padding: 10px 12px; border-radius: 12px; background: var(--tag); border: 1px solid var(--line);
      max-height: 84px; overflow: auto; white-space: pre-wrap; font-size: 12px; line-height: 1.55; color: var(--text); }
    .redaction::before { content: "Suggested redaction"; display: block; margin-bottom: 6px; font-size: 10.5px; font-weight: 600; letter-spacing: .08em;
      text-transform: uppercase; color: var(--faint); }
    .row { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; align-items: center; }
    .row.inline { flex-wrap: nowrap; } .row.inline select { flex: 1 1 0; min-width: 0; }
    .row:empty { display: none; }
    /* The choices stay in view when a short window makes the card scroll. */
    .actions { position: sticky; bottom: -12px; margin: 10px -16px -12px; padding: 10px 16px 12px; background: var(--solid);
      border-top: 1px solid var(--line); border-radius: 0 0 18px 18px; }
    button { font-family: inherit; font-size: 12.5px; font-weight: 600; letter-spacing: -0.005em; height: 32px; padding: 0 14px; border-radius: 999px;
      border: 1px solid var(--line-strong); background: transparent; color: var(--ink); cursor: pointer; transition: background .15s, transform .1s, opacity .15s; }
    button:hover { background: var(--tag); }
    button:active { transform: scale(.98); }
    button.primary { background: var(--ink); color: var(--surface); border-color: transparent; }
    button.primary:hover { opacity: .88; background: var(--ink); }
    button:disabled { opacity: .5; cursor: default; }
    button:focus-visible, select:focus-visible { outline: 2px solid var(--ink); outline-offset: 2px; }
    select { font-family: inherit; font-size: 12.5px; height: 32px; padding: 0 10px; border-radius: 10px; border: 1px solid var(--line-strong);
      background: var(--surface); color: var(--ink); max-width: 100%; flex: 1 1 auto; }
    .note { margin: 10px 0 0; padding: 10px 12px; border-radius: 12px; background: var(--tag); color: var(--text); }
    .err { color: #d93636; }
    .meta { margin: 10px 0 0; padding-top: 8px; border-top: 1px solid var(--line); color: var(--faint); font-size: 11px; }
  `);
  // The app's fonts, shipped with the extension (SIL Open Font License, see fonts/).
  for (const [family, file, weight] of [["Privileged Inter", "inter-400-700.woff2", "400 700"],
    ["Privileged Serif", "source-serif-4-400-600.woff2", "400 600"], ["Privileged Mono", "ibm-plex-mono-500.woff2", "500"]]) {
    try { const f = new FontFace(family, `url(${chrome.runtime.getURL("fonts/" + file)})`, { weight }); document.fonts.add(f); f.load().catch(() => {}); } catch (_) {}
  }
  root.adoptedStyleSheets = [sheet];
  // Built element by element: some sites (ChatGPT among them) refuse innerHTML from scripts (Trusted Types).
  const lampsEl = () => {
    const l = document.createElement("span"); l.className = "lamps"; l.setAttribute("aria-hidden", "true");
    for (const c of ["r", "y", "g"]) { const i = document.createElement("i"); i.className = c; l.append(i); }
    return l;
  };
  const chip = document.createElement("div");
  chip.className = "chip";
  const chipLabel = document.createElement("span"); chipLabel.className = "label";
  chip.append(lampsEl(), chipLabel);
  const card = document.createElement("div");
  card.className = "card";
  card.hidden = true;
  root.append(chip, card);
  (document.body || document.documentElement).append(host);

  let light = null;           // the last verdict's light, or "busy"/"error"
  let lastVerdict = null;
  let redacted = null;        // text we put in the box from a suggested redaction

  function render() {
    const ed = editor();
    chip.hidden = !ed;
    if (!ed) { card.hidden = true; return; }
    const label = !state.connected ? "Not connected" : light === "busy" ? "Checking…" : light === "error" ? "Couldn't check"
      : LABELS[light] || "Ready";
    chip.dataset.light = state.connected ? (light === "error" ? "yellow" : light || "") : "";
    chip.querySelector(".label").textContent = label;
    chip.title = state.connected ? `Privileged · checked as: ${destLabel()}` : "Privileged · click its icon in the toolbar to connect.";
    place();
  }
  // The message box's frame: the nearest element holding both the box and its Send button.
  function composer() {
    const ed = editor(), b = sendButton();
    if (!ed) return null;
    let n = b || ed;
    // Skip layout-only wrappers (display: contents): they hold both but have no box to measure.
    const hasBox = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
    while (n && n !== document.body && !(n.contains(ed) && (!b || n.contains(b)) && hasBox(n))) n = n.parentElement;
    return n && n !== document.body ? n : ed;
  }
  // Sit in the composer's button row, just left of the buttons beside Send, so the light never
  // covers the message. If the row has no room, sit just above the composer's top-right corner.
  function place() {
    const box = composer();
    if (!box) return;
    const c = box.getBoundingClientRect();
    if (!c.width || !c.height) { chip.hidden = true; return; }   // nothing to sit beside: hide, never float in a corner
    const send = sendButton();
    const w = chip.offsetWidth || 120, h = chip.offsetHeight || 24;
    let top, left;
    if (send) {
      const s = send.getBoundingClientRect(), mid = s.top + s.height / 2;
      const mine = (e) => e === host || host.contains(e);
      const neighbours = [...box.querySelectorAll("button, [role='button']")].filter((b) => {
        if (mine(b) || b.offsetParent === null) return false;
        const r = b.getBoundingClientRect();
        return r.width > 0 && Math.abs(r.top + r.height / 2 - mid) < 14 && r.left > c.left + c.width / 2 && r.right <= s.right;
      });
      const right = Math.min(s.left, ...neighbours.map((b) => b.getBoundingClientRect().left)) - 8;
      const others = [...box.querySelectorAll("button, [role='button']")].filter((b) => !mine(b) && b.offsetParent !== null && !neighbours.includes(b) && b !== send)
        .map((b) => b.getBoundingClientRect()).filter((r) => Math.abs(r.top + r.height / 2 - mid) < 14 && r.right <= right);
      // The message text is off limits: in a one-line composer the box shares this row.
      const ed = editor().getBoundingClientRect();
      if (ed.top < mid + h / 2 && ed.bottom > mid - h / 2) others.push(ed);
      const roomFrom = Math.max(c.left + 8, ...others.map((r) => r.right + 8));
      if (right - w >= roomFrom) { top = mid - h / 2; left = right - w; }
    }
    if (top === undefined) { top = c.top - h - 8; left = c.right - w; }
    chip.style.top = `${Math.max(4, top)}px`;
    chip.style.left = `${Math.max(4, Math.min(window.innerWidth - w - 4, left))}px`;
    if (!card.hidden) placeCard(c);
  }
  // The card never covers the message: above the composer if it fits, else below, else on the
  // roomier side, scrolling inside the space it has.
  function placeCard(c) {
    const gap = 10, margin = 8, cw = Math.min(380, window.innerWidth - 24);
    card.style.maxHeight = "";
    const ch = card.scrollHeight;
    const above = c.top - gap - margin, below = window.innerHeight - c.bottom - gap - margin;
    const useAbove = ch <= above || (ch > below && above >= below);
    const room = Math.max(120, useAbove ? above : below);
    if (ch > room) card.style.maxHeight = `${room}px`;
    const h = Math.min(ch, room);
    card.style.top = `${useAbove ? c.top - gap - h : c.bottom + gap}px`;
    card.style.left = `${Math.max(margin, Math.min(window.innerWidth - cw - margin, c.right - cw))}px`;
  }
  const ticker = setInterval(() => { if (alive()) render(); else { clearInterval(ticker); host.remove(); } }, 400);
  window.addEventListener("resize", place);
  chip.addEventListener("click", () => {
    if (!state.connected) { notConnected(); return; }
    if (lastVerdict) showVerdict(lastVerdict, { info: true }); else showCard([el("div", "head", "Nothing checked yet"), el("p", "why", `Type or paste a message. It will be checked as going to: ${destLabel()}.`)], true);
  });

  function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function btn(text, onClick, primary) { const b = el("button", primary ? "primary" : "", text); b.type = "button"; b.addEventListener("click", onClick); return b; }
  function showCard(children, dismissable) {
    card.replaceChildren(...children);
    if (dismissable) { const row = el("div", "row"); row.append(btn("Close", closeCard)); card.append(row); }
    card.hidden = false;
    place();
  }
  function closeCard() { card.hidden = true; card.replaceChildren(); }
  function notConnected() {
    showCard([el("div", "head", "Sign in to Privileged to send"),
      el("p", "why", "Messages on this site are checked before they're sent. Click the Privileged icon in your browser's toolbar and enter a code from Privileged (account menu → Browser extension). Your message is still in the box.")], true);
  }

  // ---------- live check while typing ----------
  let liveTimer = null, liveSeq = 0;
  function scheduleLive(delay = 700) {
    clearTimeout(liveTimer);
    liveTimer = setTimeout(liveCheck, delay);
  }
  async function liveCheck() {
    if (!state.connected) return;
    const text = getText();
    if (!text) { light = null; lastVerdict = null; render(); return; }
    const seq = ++liveSeq;
    try {
      const sid = await ensureSession();
      const r = await api("POST", "/api/evaluate", { session_id: sid, destination_id: destination(), text, mode: "live" });
      if (seq !== liveSeq) return;
      if (!r.ok) { light = "error"; render(); return; }
      lastVerdict = r.data; light = r.data.light; render();
    } catch (_) { if (seq === liveSeq) { light = "error"; render(); } }
  }
  document.addEventListener("input", (e) => { const ed = editor(); if (ed && ed.contains(e.target)) { if (redacted !== null && getText() !== redacted) redacted = null; scheduleLive(); } }, true);
  document.addEventListener("paste", (e) => { const ed = editor(); if (ed && ed.contains(e.target)) scheduleLive(150); }, true);

  // ---------- holding the send ----------
  let releasing = false, pending = false;
  window.addEventListener("keydown", (e) => {
    if (releasing || e.key !== "Enter" || e.shiftKey || e.isComposing || e.altKey || e.ctrlKey || e.metaKey) return;
    const ed = editor();
    if (!ed || !ed.contains(e.target) || !alive()) return;
    e.preventDefault(); e.stopImmediatePropagation();
    state.connected ? gateSend() : notConnected();
  }, true);
  for (const type of ["click", "submit"]) {
    window.addEventListener(type, (e) => {
      if (releasing || !alive()) return;
      const t = e.target;
      const hit = type === "click" ? isSend(t) : (editor() && t.contains?.(editor()));
      if (!hit) return;
      e.preventDefault(); e.stopImmediatePropagation();
      state.connected ? gateSend() : notConnected();
    }, true);
  }

  function release() {
    releasing = true;
    closeCard();
    const b = sendButton();
    if (b && !b.disabled) b.click();
    else editor()?.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true, cancelable: true }));
    setTimeout(() => { releasing = false; }, 400);
    // Once the site has taken the message, the box is empty: back to Ready.
    setTimeout(() => { if (!getText()) { light = null; lastVerdict = null; redacted = null; render(); } }, 900);
  }

  async function decide(extra) {
    const text = getText();
    const sid = await ensureSession();
    return api("POST", "/api/extension/send", { session_id: sid, destination_id: destination(), site: HOST, text,
      redaction_applied: redacted !== null && text === redacted, ...extra });
  }

  async function gateSend() {
    if (pending) return;
    const text = getText();
    if (!text) return;
    pending = true; light = "busy"; render();
    try {
      const r = await decide({});
      if (!r.ok) { couldNotCheck(r.data?.detail); return; }
      lastVerdict = r.data.verdict; light = r.data.verdict.light; render();
      if (r.data.allowed) release();
      else showVerdict(r.data.verdict, { role: r.data.role });
    } catch (e) {
      couldNotCheck(e.message);
    } finally {
      pending = false;
    }
  }

  // Fail-safe: never fail to Green. If the check can't run, it's Review needed, and sending is the person's call.
  function couldNotCheck(detail) {
    light = "error"; render();
    showCard([
      el("div", "head", "Couldn't check this message"),
      el("p", "why", `${detail || "Privileged didn't answer."} Treat it as Review needed: send only if you're sure it holds no legal advice.`),
      (() => { const row = el("div", "row"); row.append(btn("Try again", () => { closeCard(); gateSend(); }, true), btn("Send without checking", release), btn("Cancel", closeCard)); return row; })(),
    ]);
  }

  function showVerdict(v, { role, info } = {}) {
    role = role || state.me?.role;
    const head = el("div", "head");
    const lamps = lampsEl();
    const wrap = el("span"); wrap.dataset.light = v.light; wrap.append(lamps);
    head.append(wrap, document.createTextNode(LABELS[v.light] || v.light));
    const parts = [head, el("p", "why", v.explanation)];
    if (v.rule_ids?.length) { const rules = el("div", "rules"); v.rule_ids.forEach((id) => rules.append(el("span", null, id))); parts.push(rules); }
    // Clear has nothing to decide. Review needed and Blocked show their choices even when the
    // card was opened by clicking the light, before any send.
    if (v.light === "green") { parts.push(el("p", "meta", `Checked as: ${destLabel()}. Risk triage, not legal advice.`)); showCard(parts, true); return; }

    const row = el("div", "row actions");
    const reasons = state.config?.override_reasons || {};
    const reasonSelect = () => { const s = el("select"); s.append(new Option("Choose a reason…", "")); Object.entries(reasons).forEach(([k, l]) => s.append(new Option(l, k))); return s; };
    if (v.suggested_redaction && v.suggested_redaction.trim() && v.suggested_redaction.trim() !== getText()) {
      parts.push(el("div", "redaction", v.suggested_redaction));
      row.append(btn("Use this redaction", () => { redacted = v.suggested_redaction.trim(); setText(redacted); closeCard(); scheduleLive(50); }));
    }
    let anyway = null;
    if (v.light === "yellow") {
      const sel = reasonSelect();
      const go = btn("Send anyway", async () => {
        if (!sel.value) { sel.focus(); return; }
        go.disabled = true;
        const r = await decide({ override_reason: sel.value });
        if (r.ok && r.data.allowed) release(); else { go.disabled = false; showError(r); }
      });
      anyway = el("div", "row inline"); anyway.append(sel, go);
    }
    if (v.light === "red") {
      if (role === "attorney") row.append(btn("Override as attorney", () => attorneyOverride(v, info)));
      else row.append(btn("Ask a lawyer", () => askLawyer(v)));
    }
    // Take it to Privileged's Legal matter workspace instead, where it can be sent safely.
    row.prepend(btn("Open in Privileged", () => openInPrivileged(), true));
    row.append(btn(info ? "Close" : "Cancel", async () => { closeCard(); if (!info) await decide({ action: "cancel" }); }));
    if (anyway) parts.push(anyway);
    const after = v.light === "yellow" && role !== "attorney" ? " Sending anyway is reviewed by a lawyer afterwards." : "";
    parts.push(el("p", "meta", `Checked as: ${destLabel()}.${after} Risk triage, not legal advice.`), row);
    showCard(parts);
  }

  async function openInPrivileged() {
    const text = getText();
    const r = await bg({ type: "openPrivileged", site: HOST, text });
    if (!r || !r.ok) { showError(r); return; }
    decide({ action: "moved" }).catch(() => {});
    closeCard();
    showCard([el("div", "head", "Opened in Privileged"),
      el("p", "why", "Your message is waiting in a new Privileged chat, set to the Legal matter workspace. Nothing was sent here or there. You can clear this box.")], true);
  }

  function showError(r) {
    const msg = typeof r?.data?.detail === "string" ? r.data.detail : "That didn't work.";
    card.append(el("p", "note err", msg)); place();
  }

  function attorneyOverride(v, info) {
    const sel = el("select"); sel.append(new Option("Choose a reason…", ""));
    Object.entries(state.config?.override_reasons || {}).forEach(([k, l]) => sel.append(new Option(l, k)));
    const matter = el("select"); matter.append(new Option("Choose the matter…", ""));
    (state.config?.matters || []).forEach((m) => matter.append(new Option(`${m.id} · ${m.name}`, m.id)));
    const go = btn("Override and send", async () => {
      if (!sel.value || !matter.value) return;
      go.disabled = true;
      const r = await decide({ override_reason: sel.value, matter_id: matter.value });
      if (r.ok && r.data.allowed) release(); else { go.disabled = false; showError(r); }
    }, true);
    const head = el("div", "head", "Override this block");
    const row1 = el("div", "row"); row1.append(sel);
    const row2 = el("div", "row"); row2.append(matter);
    const row3 = el("div", "row"); row3.append(go, btn("Back", () => showVerdict(v, { info })));
    showCard([head, el("p", "why", `You're overriding a Blocked light in your own name (${state.me?.name}). It goes in the privilege log with your reason and the matter.`), row1, row2, row3]);
  }

  async function askLawyer(v) {
    const text = getText();
    const sid = await ensureSession();
    const r = await api("POST", "/api/reviews", { kind: "external", session_id: sid, destination_id: destination(), text, note: `On ${HOST}` });
    if (!r.ok) { showError(r); return; }
    waitForLawyer(r.data.id, text, v);
  }

  function waitForLawyer(id, text, v) {
    const status = el("p", "note", "Waiting for a lawyer on your team. They'll see it on Privileged's Reviews page. You can keep this tab open.");
    showCard([el("div", "head", "Asked a lawyer"), status, (() => { const row = el("div", "row"); row.append(btn("Stop waiting", () => { clearInterval(poll); closeCard(); })); return row; })()]);
    const poll = setInterval(async () => {
      const r = await api("GET", `/api/reviews/${id}`);
      if (!r.ok) return;
      const item = r.data;
      if (item.status === "approved") {
        clearInterval(poll);
        const go = btn("Send now", async () => {
          if (getText() !== text) { setText(text); }
          go.disabled = true;
          const s = await decide({ review_id: id });
          if (s.ok && s.data.allowed) release(); else { go.disabled = false; showError(s); }
        }, true);
        const row = el("div", "row"); row.append(go, btn("Cancel", closeCard));
        showCard([el("div", "head", "Approved"), el("p", "why", `${item.reviewer} approved this message under ${item.matter_id}.${item.note ? " " + item.note : ""}`), row]);
      } else if (item.status === "declined") {
        clearInterval(poll);
        showCard([el("div", "head", "Declined"), el("p", "why", `${item.reviewer} declined.${item.note ? " " + item.note : ""}`)], true);
      }
    }, 4000);
  }

  // ---------- start ----------
  loadStatus(true);
  chrome.storage.onChanged.addListener((changes) => {
    if (changes.connected || changes.siteDest || changes.me) loadStatus(false).then(() => scheduleLive(50));
  });
})();
