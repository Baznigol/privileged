# Demo script: Privileged in two minutes

A recorded walkthrough for an in-house legal interview. Five beats, about 20 seconds each, plus a short open and close. Every step below was run in the app on 2026-10-22 and behaves as described.

## Before you record

- [ ] Start the app: `uvicorn app.main:app` and open http://localhost:8000.
- [ ] Optional clean slate: move the dev database aside (`mv privilege_perimeter.db privilege_perimeter.db.bak`) and restart, so the sidebar shows only demo chats.
- [ ] Light theme (sun icon, top right). Browser window about 1440 × 900, sidebar open, zoom 100%.
- [ ] Sign in as **Tom Becker** (Account Executive, an employee): `t.becker@bramblewood.example`, password `privileged` (the shared demo password).
- [ ] If an Anthropic key is set, the chip above the name reads "Rules + Claude"; otherwise "Rules only". Either works; say which in the open.
- [ ] Have the email ready to paste: on an empty chat, the **Try an example** link under the composer → **Counsel's advice email** fills it in.

## Open (10 s)

> "In February, Judge Rakoff held in *United States v. Heppner* that a defendant's chats with a consumer AI weren't privileged, and that feeding counsel's advice into it could waive privilege. Privileged is a gate that sits in front of any AI tool and warns before that happens."

Screen: the empty chat, "How can I help, Tom?"

## 1. The risk: counsel's advice into a consumer chatbot (20 s)

1. Destination picker: **Simulated consumer chatbot**.
2. Paste the counsel's-advice email. The light in the composer turns **Blocked** as you type.
3. Press Send. One line appears above the composer: *"Not sent. Sending this to Simulated consumer chatbot could waive privilege."*
4. Click **Options**. The side panel lists why, quoting the words: a lawyer is involved ("Dana Ruiz", "General Counsel"), it gives legal advice ("indemnity", "My advice"), and the tool's terms let the provider disclose what you send.

> "It reads the message the way counsel would: is a lawyer involved, is it legal advice, was it kept confidential. And it knows this tool's terms allow disclosure, which was the fact that mattered in *Heppner*."

## 2. The fix: a protected workspace (15 s)

1. In the "Not sent" line, click **Use counsel workspace**.
2. It sends; the light is **Clear**. The reply appears.

> "Same words, different destination. Enterprise terms plus documented counsel direction make it protected. The tool doesn't just say no; it gives the safe way to do the work."

## 3. The judgment call: only counsel confirms (30 s)

1. **New chat**. Destination: **Enterprise AI, no counsel direction**. Paste the same email, Send.
2. The window **Choose how to proceed** opens (Review needed). As Tom, choose **Ask a lawyer** → Dana Ruiz, note "For the Kestrel call" → **Send to the lawyer**.
3. Bottom left → **Switch account** → sign in as **Dana Ruiz** (`d.ruiz@bramblewood.example`, same password). Open **Reviews**; the request is waiting. Click it, pick the matter **BW-COM-2026-031**, **Approve and send**.

> "Enterprise terms help, but without counsel's direction the protection is uncertain, so it asks. An employee can't confirm counsel direction; the server only lets an attorney do that, in their own name, and it's recorded."

## 4. The derived-content trap: session taint (20 s)

1. Back to the chat from step 2. In the sidebar it shows as **Kestrel renewal** with *Counsel's advice · date* beneath: the real title is hidden because the chat holds privileged material.
2. On the AI's reply, click **Export** → **Team shared space**.
3. Blocked: the reply was derived from privileged material, and the space is open to the whole company.

> "This is the part most tools miss. The AI's summary of counsel's advice inherits the privilege. Once a chat is privileged, everything that comes out of it is treated that way until a lawyer releases it."

## 5. The record and the evidence (15 s)

1. Open **Privilege log**: every decision, the light, the rules, who confirmed and under which matter. Click **Export CSV**.
2. Show `evals/reports/` (the latest rules-only report): 60 scenarios, every expected Block caught.

> "Every decision is logged with a fingerprint, never the text itself. And the rules are tested against sixty written scenarios, including look-alikes that shouldn't be flagged."

## Close (10 s)

> "It's triage, not a privilege determination; counsel makes the call. The bigger idea is contract and legal obligations enforced as runtime guardrails on AI. Privilege is the first one."

## If something goes wrong

- **The light stays grey:** the live check runs as you type; click into the text box and type a space.
- **"Ask a lawyer" doesn't appear:** you're signed in as an attorney. Bottom left → **Switch account** → Tom Becker.
- **Export menu is empty:** export from the AI's reply, not your own message.
- **Ollama isn't running:** the "Send it to … on this device" option just won't show. Nothing else changes.

## Numbers to have ready (update after the Claude evals)

| | Rules only (2026-10-22) | Rules + Claude |
|---|---|---|
| Scenarios | 60 | TBD |
| Every expected Block caught (red recall) | 100% | TBD |
| Overall accuracy | 93.3% | TBD |
| Privileged content shown Clear (miss rate) | 2.9% (1 case: S-060, a first-name-only request, documented) | TBD |
| Clean content flagged (false flags) | 12.0% (3 look-alikes the model step is meant to clear) | TBD |

`TODO(verify)`: confirm the *Heppner* citation and pin cites before quoting the holding on camera (CLAUDE.md, Legal foundation).
