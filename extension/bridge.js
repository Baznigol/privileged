// Privileged browser extension: runs on the Privileged web app itself (D-062).
//
// Lets the web app use the Ollama models on this computer. A website can't reach Ollama
// unless Ollama is told to allow it (OLLAMA_ORIGINS); the extension can, so it relays the
// app's two Ollama requests (list models, chat) and nothing else.

document.documentElement.dataset.privilegedExtension = "1";

window.addEventListener("message", async (event) => {
  if (event.source !== window || event.origin !== location.origin) return;
  const msg = event.data;
  if (!msg || msg.type !== "privileged-ollama-request" || typeof msg.id !== "string") return;
  let out;
  try {
    out = await chrome.runtime.sendMessage({ type: "ollama", path: msg.path, body: msg.body || null, timeout: msg.timeout });
  } catch (_) {
    out = { ok: false, error: "The Privileged extension didn't answer. Reload this page." };
  }
  window.postMessage({ type: "privileged-ollama-response", id: msg.id, ...(out || { ok: false, error: "No answer." }) }, location.origin);
});
