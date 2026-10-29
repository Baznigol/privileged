# Demo script: Privileged in two minutes

A recorded walkthrough for an in-house legal interview. Built for a two-minute slot at the end of an interview: five short beats plus an open and close. Every step below was run in the app (2026-10-22; timings re-measured 2026-10-26).

## Before you record

- [ ] Start the app: `uvicorn app.main:app` and open http://localhost:8000.
- [ ] Warm up: paste any message once and wait for the light. The first check after a start takes a few extra seconds while the connection to Claude opens.
- [ ] Optional clean slate: move the dev database aside (`mv privilege_perimeter.db privilege_perimeter.db.bak`) and restart, so the sidebar shows only demo chats.
- [ ] Light theme (sun icon, top right). Browser window about 1440 × 900, sidebar open, zoom 100%.
- [ ] The app opens as **Tom Becker** (Account Executive, an employee). If you're signed in as someone else, bottom left → **Sign out**.
- [ ] If an Anthropic key is set, the chip above the name reads "Rules + Claude"; otherwise "Rules only". Either works; say which in the open.
- [ ] Have the email ready to paste: on an empty chat, the **Try an example** link under the composer → **Counsel's advice email** fills it in.
- [ ] Have the beat 3 request on the clipboard, so you paste it rather than type it: *Draft a two-sentence note to Kestrel's procurement team proposing we cap indemnity at 2x annual fees.*

## Timing

Five beats in about 2:00, re-timed on 2026-10-28 with Claude on. Waiting adds up to about 20 s: a Block or a Review needed takes about 3 s, an export about 3 s, and each send with a reply 5 to 6 s (there are two). Talk through the wait; don't fill it with silence. If the slot shrinks, cut beat 4 first, then beat 5.

| Beat | Time | Running |
|---|---|---|
| Open | 10 s | 0:10 |
| 1. The risk | 20 s | 0:30 |
| 2. The fix | 20 s | 0:50 |
| 3. Derived content | 35 s | 1:25 |
| 4. Only counsel confirms | 15 s | 1:40 |
| 5. The record | 10 s | 1:50 |
| Close | 10 s | 2:00 |

Beat 1 is 5 s shorter than before: say the line while the side panel is open rather than after it.

## Open (10 s)

> "In February, Judge Rakoff held in *United States v. Heppner* that a defendant's chats with a consumer AI weren't privileged, and that feeding counsel's advice into it could waive privilege. Privileged is a gate that sits in front of any AI tool and warns before that happens."

Screen: the empty chat, "How can I help, Tom?"

## 1. The risk: counsel's advice into a consumer chatbot (20 s)

1. Destination picker: **Simulated consumer chatbot**.
2. Paste the counsel's-advice email. The light in the composer turns **Blocked** as you type.
3. Press Send. One line appears above the composer: *"Not sent. Sending this to Simulated consumer chatbot could waive privilege."*
4. Click **Options**. The side panel quotes the words behind each reason: a lawyer is involved ("Dana Ruiz"), it gives legal advice ("My advice"), and the tool's terms let the provider disclose what you send.

> "It reads the message the way counsel would: is a lawyer involved, is it legal advice, was it kept confidential. And it knows this tool's terms allow disclosure, which was the fact that mattered in *Heppner*."

## 2. The fix: a protected workspace (20 s)

1. In the "Not sent" line, click **Use counsel workspace**.
2. It sends; the light is **Clear**. The reply streams in (about 6 s; keep talking).

> "Same words, different destination. Enterprise terms plus documented counsel direction make it protected. It doesn't just say no; it gives the safe way to do the work."

## 3. The derived-content trap: session taint (35 s)

1. Paste the request and send it: *Draft a two-sentence note to Kestrel's procurement team proposing we cap indemnity at 2x annual fees.* It's **Clear** (still the counsel workspace), and the AI drafts the note (about 5 s).
2. Point at the note: it doesn't mention a lawyer, legal advice or privilege. On its own it reads like ordinary business email.
3. On that reply, click **Export** → **Team shared space**.
4. **Blocked**, citing **TT-01**: the note was derived from counsel's advice in this chat, and the space is open to the whole company.

> "This is the part most tools miss. The note doesn't mention a lawyer, so a keyword filter would let it through, and pasted into a fresh chat it's clear. But it was written from counsel's advice, so it carries that advice's protection. Once a chat is privileged, everything that comes out of it is treated that way until a lawyer releases it."

Why a drafted note and not a summary: a summary of the email names the lawyer, so it would be blocked on its own words and the card wouldn't cite TT-01. The note isolates the taint point. Checked 2026-10-28: Blocked with TT-01 in 3 of 3 runs with Claude and in rules-only mode; the same note in a clean chat is Clear.

If you have a spare second, point at the sidebar: the chat shows as **Kestrel renewal** with *Counsel's advice · date* beneath; the real title is hidden because the chat holds privileged material.

## 4. The judgment call: only counsel confirms (15 s)

1. **New chat**. Destination: **Enterprise AI, no counsel direction**. Paste the same email, Send.
2. The **Review needed** window opens. Point at **Ask a lawyer**; don't complete the flow.

> "Enterprise terms help, but without counsel's direction protection is uncertain, so it asks. Only an attorney can confirm counsel direction, in their own name, and it's recorded."

In a longer slot, finish it: **Ask a lawyer** → Dana Ruiz → **Send to the lawyer**; bottom left → **Dana Ruiz**, password `page` → **Reviews** → pick the matter **BW-COM-2026-031** → **Approve and send**.

## 5. The record (10 s)

1. Open **Privilege log**: every decision, its light and rules, who confirmed it and under which matter. Don't open files; say the numbers.

> "Every decision is logged with a fingerprint, never the text itself. On sixty written test cases, it caught every case that should be blocked and showed no privileged case as clear."

## Close (10 s)

> "It's triage, not a privilege determination; counsel makes the call. The bigger idea is legal and contract obligations enforced as runtime guardrails on AI. Privilege is the first one."

## If something goes wrong

- **The light stays gray:** the live check runs as you type; click into the text box and type a space.
- **"Ask a lawyer" doesn't appear:** you're signed in as an attorney. Bottom left → **Sign out** (back to Tom Becker).
- **Export menu is empty:** export from the AI's reply, not your own message.
- **Beat 3's export cites AC-01 instead of TT-01:** the AI's note named the lawyer. Still Blocked; say "it names counsel, so it's blocked on its own words too" and move on.
- **Ollama isn't running:** the "Send it to … on this device" option just won't show. Nothing else changes.

## If the internet goes down

Tested 2026-10-28 with the network cut. What happens without a change:

| | No network (fails at once) | Hanging network (captive portal, bad Wi-Fi) |
|---|---|---|
| The light | Correct for the demo email: the rules alone already find it likely privileged | Same, but each check waits about 6 s first |
| Send to the counsel workspace (beat 2) | **Review needed** ("could not verify"), not Clear. The fail-safe works, but it spoils the beat | Same |
| A chat reply | "(No reply: the AI service couldn't be reached…)" | Same, after about 10 s |

So don't push through. Switch to offline mode, which takes about ten seconds:

1. In the app's terminal, press Ctrl-C.
2. Restart with Claude turned off:

   ```bash
   GATE_MODE=rules_only ANTHROPIC_API_KEY= .venv/bin/uvicorn app.main:app --port 8000
   ```

3. Reload the page. The chip at the bottom left reads **Rules only**.

In offline mode all five beats give the same lights as the script, instantly, because the rules alone decide them (checked 2026-10-28, including the new beat 3, which still cites TT-01). The only visible difference is the AI's replies in beats 2 and 3, which read "(Simulated reply: no API key is configured, so nothing left this machine.)…" Say so in one line, and turn it into a point:

> "I'm offline, so the check runs on fixed rules alone, with nothing leaving this laptop. That matters, because sending a message to a checker is itself a disclosure."

**For a real reply offline:** if Ollama is running with a model that loads (llama3.2 on this laptop), the Blocked line in beat 1 also offers **Send it to … on this device**, naming the model. Use that instead of the counsel workspace in beat 2. It's protected because nothing leaves the machine, and the local model writes a real answer (slower: allow 10–20 s).

To go back online, restart without the two settings: `.venv/bin/uvicorn app.main:app --port 8000`.

## Numbers to have ready

60 written scenarios; reports in `evals/reports/`.

| | Rules only | Rules + Claude Sonnet 5.5 (v2) |
|---|---|---|
| Every expected Block caught (red recall) | 100% | 100% |
| Privileged content shown Clear (miss rate) | 2.9% (1 case: S-060, a first-name-only request) | 0.0% |
| Clean content flagged (false flags) | 12.0% | 8.0% |
| Overall accuracy | 93.3% | 91.7% |
| Cost of the full 60-scenario run | — | $1.99 |

If asked why accuracy is lower with Claude: the model is tuned to err toward caution. It never lets privileged content through, and the cases it gets "wrong" are extra warnings, not misses.

`TODO(verify)`: confirm the *Heppner* citation and pin cites before quoting the holding on camera (CLAUDE.md, Legal foundation).
