// Privileged extension popup: connect to an account, and choose how each AI site is judged (D-062).
const $ = (id) => document.getElementById(id);
const SITES = ["chatgpt.com", "claude.ai"];
const send = (msg) => new Promise((resolve) => chrome.runtime.sendMessage(msg, resolve));

function show(s) {
  $("signed-out").hidden = s.connected;
  $("signed-in").hidden = !s.connected;
  if (s.server) $("server").value = s.server;
  if (!s.connected) return;
  const me = s.me || {};
  $("who").textContent = me.name ? `${me.name} · ${me.title || me.role}` : "Connected";
  $("where").textContent = s.local ? `${s.server} (this computer)` : `${me.email ? me.email + " · " : ""}${new URL(s.server).host}`;
  $("welcome").hidden = me.onboarded !== false;
  const box = $("sites");
  box.replaceChildren();
  for (const site of SITES) {
    const sel = document.createElement("select");
    for (const d of s.destinations || []) sel.append(new Option(`${d.label} (${d.tier})`, d.id));
    sel.value = (s.siteDest || {})[site] || "consumer_sim";
    sel.addEventListener("change", () => send({ type: "setSiteDest", site, destination: sel.value }));
    const wrap = document.createElement("div");
    wrap.className = "site";
    const name = document.createElement("b");
    name.textContent = site;
    wrap.append(name, sel);
    box.append(wrap);
  }
}

$("connect").addEventListener("click", async () => {
  $("err").textContent = "";
  $("connect").disabled = true;
  const out = await send({ type: "connect", server: $("server").value, code: $("code").value.trim() });
  $("connect").disabled = false;
  if (out?.error) { $("err").textContent = out.error; return; }
  show(out);
});
$("disconnect").addEventListener("click", async () => show(await send({ type: "disconnect" })));
$("get-code").addEventListener("click", (e) => { e.preventDefault(); chrome.tabs.create({ url: `${$("server").value}/extension` }); });
$("open").addEventListener("click", async () => { const s = await send({ type: "status" }); chrome.tabs.create({ url: s.server }); });

send({ type: "status", refresh: true }).then(show);
