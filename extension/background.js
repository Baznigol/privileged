// Privileged browser extension: background service worker (D-062).
//
// Holds the sign-in token and makes every call to the Privileged server, so the AI sites'
// pages never see the token. The server makes every decision; this only carries messages.
// It also relays the Privileged web app's requests to Ollama on this computer, so the online
// app can use local models without any Ollama setup.

const DEFAULT_SERVER = "https://privileged-demo.fly.dev";
const SERVERS = ["https://privileged-demo.fly.dev", "http://localhost:8000", "http://127.0.0.1:8000"];
const OLLAMA = "http://localhost:11434";

const DEFAULTS = { server: DEFAULT_SERVER, token: null, connected: false, local: false, me: null, config: null,
  destinations: [], siteDest: {}, sessions: {} };

const load = () => chrome.storage.local.get(DEFAULTS);
const save = (patch) => chrome.storage.local.set(patch);

// Ollama refuses requests whose Origin it doesn't know. For this extension's own requests to
// it (tabIds -1: not from any web page), say they come from http://localhost, which it allows.
async function ollamaOriginRule() {
  const rule = (id, host) => ({
    id, priority: 1,
    action: { type: "modifyHeaders", requestHeaders: [{ header: "origin", operation: "set", value: "http://localhost" }] },
    condition: { urlFilter: `|http://${host}:11434/`, tabIds: [-1] },
  });
  await chrome.declarativeNetRequest.updateSessionRules({ removeRuleIds: [1, 2], addRules: [rule(1, "localhost"), rule(2, "127.0.0.1")] });
}
chrome.runtime.onInstalled.addListener(ollamaOriginRule);

// Chrome only adds content scripts to pages opened after the extension is installed or reloaded.
// Add them to the tabs already open, so an open AI site is checked without reloading it.
async function addToOpenTabs() {
  const groups = chrome.runtime.getManifest().content_scripts || [];
  for (const g of groups) {
    for (const tab of await chrome.tabs.query({ url: g.matches })) {
      chrome.scripting.executeScript({ target: { tabId: tab.id }, files: g.js }).catch(() => {});
    }
  }
}
chrome.runtime.onInstalled.addListener(() => { addToOpenTabs().catch(() => {}); });
chrome.runtime.onStartup.addListener(ollamaOriginRule);
ollamaOriginRule().catch(() => {});

async function api(method, path, body) {
  const s = await load();
  if (!s.connected) return { ok: false, status: 0, data: { detail: "Not connected to Privileged." } };
  const headers = { "Content-Type": "application/json" };
  if (s.token) headers.Authorization = `Bearer ${s.token}`;
  try {
    const r = await fetch(s.server + path, { method, headers, credentials: "omit", body: body === undefined ? undefined : JSON.stringify(body) });
    const data = await r.json().catch(() => ({}));
    if (r.status === 401) await save({ connected: false, token: null, me: null });
    return { ok: r.ok, status: r.status, data };
  } catch (e) {
    return { ok: false, status: 0, data: { detail: "Couldn't reach Privileged." } };
  }
}

/** Who we are, what the server offers, refreshed from the server. */
async function refresh() {
  const s = await load();
  if (!s.connected) return status();
  const [me, config, dests] = await Promise.all([api("GET", "/api/me"), api("GET", "/api/config"), api("GET", "/api/destinations")]);
  if (me.ok && config.ok && dests.ok) {
    await save({
      me: { name: me.data.name, role: me.data.role, title: me.data.title, email: me.data.email || null, onboarded: me.data.onboarded !== false },
      config: { override_reasons: config.data.override_reasons, matters: config.data.matters, attorneys: config.data.attorneys },
      destinations: dests.data.filter((d) => d.type !== "local").map((d) => ({ id: d.id, label: d.label, tier: d.tier })),
    });
  }
  return status();
}

async function status() {
  const s = await load();
  return { connected: s.connected, server: s.server, local: s.local, me: s.me, config: s.config, destinations: s.destinations, siteDest: s.siteDest };
}

async function connect(server, code) {
  server = (server || DEFAULT_SERVER).replace(/\/+$/, "");
  if (!SERVERS.includes(server)) return { error: `Use one of: ${SERVERS.join(", ")}` };
  try {
    const r = await fetch(`${server}/api/extension/connect`, { method: "POST", credentials: "omit",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code: code || "" }) });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) return { error: typeof data.detail === "string" ? data.detail : "That didn't work." };
    await save({ server, token: data.token || null, local: !!data.local, connected: true, sessions: {} });
    return refresh();
  } catch (_) {
    return { error: `Couldn't reach ${server}.` };
  }
}

async function ollama(path, body, timeoutMs) {
  if (!/^\/api\/(tags|chat)$/.test(path)) return { ok: false, error: "Not allowed." };
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), Math.min(timeoutMs || 10000, 240000));
  try {
    const r = await fetch(OLLAMA + path, body
      ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal: abort.signal }
      : { signal: abort.signal });
    if (!r.ok) return { ok: false, error: `Ollama answered ${r.status}` };
    return { ok: true, data: await r.json() };
  } catch (_) {
    return { ok: false, error: "Couldn't reach Ollama on this computer." };
  } finally {
    clearTimeout(timer);
  }
}

const fromServerPage = (sender) => {
  try { return SERVERS.includes(new URL(sender.url).origin); } catch (_) { return false; }
};

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  (async () => {
    switch (msg.type) {
      case "status": return msg.refresh ? refresh() : status();
      case "api": return api(msg.method, msg.path, msg.body);
      case "connect": return connect(msg.server, msg.code);
      case "disconnect": {
        const s = await load();
        if (s.token) await api("POST", "/api/account/signout");
        await save({ connected: false, token: null, me: null, config: null, sessions: {} });
        return status();
      }
      case "setSiteDest": {
        const s = await load();
        await save({ siteDest: { ...s.siteDest, [msg.site]: msg.destination } });
        return status();
      }
      case "getSession": return (await load()).sessions[msg.key] || null;
      case "setSession": {
        const s = await load();
        await save({ sessions: { ...s.sessions, [msg.key]: msg.id } });
        return true;
      }
      case "openPrivileged": {
        // "Open in Privileged": hand the held message to a new chat there. The text travels in the
        // request body; the link carries only a one-time id.
        const r = await api("POST", "/api/extension/handoff", { site: msg.site, text: msg.text });
        if (!r.ok) return r;
        const s = await load();
        await chrome.tabs.create({ url: s.server + r.data.path, index: sender.tab ? sender.tab.index + 1 : undefined });
        return r;
      }
      case "ollama":
        if (!fromServerPage(sender)) return { ok: false, error: "Not allowed." };
        return ollama(msg.path, msg.body, msg.timeout);
      default: return null;
    }
  })().then(reply);
  return true; // reply asynchronously
});
