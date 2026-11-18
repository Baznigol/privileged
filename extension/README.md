# Privileged browser extension

Puts the Privileged light on other AI sites (chatgpt.com and claude.ai for now) and holds each
send until the Privileged server says it may go. It also lets the online web app use the Ollama
models on your computer. Decision D-062 in `docs/decisions.md`.

## Install (Chrome or Edge)

1. Open `chrome://extensions` (Edge: `edge://extensions`).
2. Switch on **Developer mode**.
3. Click **Load unpacked** and choose this `extension` folder.
4. Pin the Privileged icon (puzzle-piece menu → pin).

## Connect

- **Online:** sign in to https://privileged-demo.fly.dev, open the account menu → **Browser extension**,
  and click **Make a code**. Click the Privileged icon, keep the online address, type the code, **Connect**.
- **On this computer:** run the app (`uvicorn app.main:app`), choose `localhost:8000` in the popup,
  leave the code empty, **Connect**.

Then open chatgpt.com or claude.ai. The light sits just above the Send button.

## What happens on Send

| Light | What you can do |
|---|---|
| Clear | It sends. |
| Review needed | Use the suggested redaction, or send anyway with a reason (an employee's reason is reviewed by a lawyer afterwards), or cancel. |
| Blocked | Use the redaction, or **Ask a lawyer** (employees) / **Override as attorney** with a reason and matter (attorneys), or cancel. |

Everything is logged in the same privilege log as the app, as hashes, never the text.

## When a site changes its page

The selectors for each site's message box and Send button are at the top of `content.js` (`SITES`).
If the light stops appearing or sends slip through, update them there.
