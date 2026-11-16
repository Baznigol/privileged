# Demo briefing: Privileged

Everything you need to give a confident demo to a legal team. Read it once end to end, then use the checklists the day of. The step-by-step script is in [demo-script.md](demo-script.md); the one-page leave-behind is [memo.md](memo.md).

*Current as of 2026-10-26. Items marked `TODO(verify)` must be confirmed by you before you say them out loud.*

---

## 1. The pitch (30 seconds)

> "Lawyers and the people they advise now paste work into AI tools every day. In *Heppner* this February, a court held that a defendant's chats with a consumer AI weren't privileged, and that feeding counsel's advice into it could waive privilege. Privileged is a gate in front of any AI tool. Before anything is sent, it asks the questions counsel would ask: is a lawyer involved, is it legal advice, is it confidential, and is this tool safe to send it to. Then it shows a light: Clear, Review needed, or Blocked, with the reason and the safe alternative. Counsel still makes the call; this catches the mistake in the moment."

Three things to land:
1. **The risk is real and new.** *Heppner* turned on the AI provider's terms allowing disclosure.
2. **It reasons like a lawyer, in the open.** Every light quotes the words that triggered it and cites a rule.
3. **It helps rather than just blocks.** It offers the protected way to do the same work, and routes judgment calls to an attorney.

---

## 2. Before the interview (checklist)

**The day before**
- [ ] **Local model check.** The app only offers local models that Ollama can actually load, so the "on this device" option uses `llama3.2:latest`; the `gpt-oss` models are hidden (your Ollama 0.40.6 can't read them). Optional: update Ollama (`brew upgrade ollama`) to get them back. Make sure Ollama is running if you want that option to appear.
- [ ] **Decide: rules only, or with Claude?** Without a key, replies are simulated ("Simulated reply: no API key is configured…"), and the check runs on rules alone. That's fine and fully offline. If you add a key (bottom left → AI models), run `python -m app.check_api` first and do one full rehearsal.
- [ ] **Confirm citations** in §6 marked `TODO(verify)`, especially the *Heppner* cite.
- [ ] Rehearse the 2-minute script twice with a timer.

**Thirty minutes before**
- [ ] Start the app **in your own terminal** (from the project folder): `.venv/bin/uvicorn app.main:app --port 8000`, then open http://localhost:8000. Servers started for you inside the Claude app can be stopped when idle, which shows up as "Can't reach the Privileged server".
- [ ] Optional clean slate: move the dev database aside so the sidebar shows only demo chats: `mv privilege_perimeter.db privilege_perimeter.db.bak`, then restart.
- [ ] Light theme (sun icon, top right). Browser at 100% zoom, window about 1440×900, sidebar open.
- [ ] You should see **"How can I help, Tom?"**: the app opens as **Tom Becker**, an employee. If not, bottom left → **Sign out**.
- [ ] The demo password for every other account is **`page`**.
- [ ] Close other tabs and notifications. Have [memo.md](memo.md) ready to share.

---

## 3. The 2-minute demo (condensed)

Full script with exact clicks: [demo-script.md](demo-script.md).

| # | Do | Point to make |
|---|---|---|
| Open | Empty chat as Tom | "Here's a business user about to use an AI tool." |
| 1 | Destination **Simulated consumer chatbot**. **Try an example → Counsel's advice email**. Watch the light turn **Blocked** as it fills. Press Send. | "It reads it the way counsel would: a lawyer wrote it, it's advice, it's marked. And this tool's terms let the provider disclose what you send, the fact that mattered in *Heppner*." Click **Options** to show the reasons, each quoting the words. |
| 2 | In the "Not sent" line, **Use legal matter workspace** → it sends, **Clear**. Note the badge top right: **Privileged · protected** (green). | "Same words, different destination. It doesn't just say no; it gives the safe way to do the work." |
| 3 | **New chat** → **Enterprise AI, no counsel direction** → same email → Send → **Ask a lawyer** (Dana Ruiz). Bottom left → click **Dana Ruiz** → password `page`. **Reviews** → open the request → matter **BW-COM-2026-031** → **Approve and send**. | "Confidential enterprise terms help, but without counsel's direction it's uncertain, so it asks. An employee can't confirm counsel direction; only an attorney can, in their own name, and it's logged." |
| 4 | Back to the chat from step 2 → on the AI's reply, **Export → Team shared space** → **Blocked**. | "The AI's summary of counsel's advice inherits the privilege. Once a chat is privileged, everything derived from it is, until a lawyer releases it." |
| 5 | **Privilege log** → **Export CSV**. | "Every decision is recorded with a fingerprint, never the text. And the rules are tested against 60 written scenarios." |
| Close | | "It's triage, not a privilege determination. The bigger idea is legal obligations enforced as runtime guardrails on AI; privilege is the first one." |

Timing: about 20 seconds per beat. If you're short on time, drop beat 4; if they're engaged, beat 4 is the one that impresses lawyers most.

---

## 4. If they want more (extended tour)

Pick based on the room. All of these are one or two clicks away.

- **Guided tour** (sidebar → Learn): ten steps, each with a live example and an "In one sentence" line you can read aloud. Click the dots to jump to any step. Good if someone joins late.
- **Example cases** (sidebar → Learn): 60 scenarios with expected lights. Search, filter by light, preview, **Try it in a chat**. Good for "what about X?" questions: there's probably a case for it (dual-purpose emails, labels on lunch plans, forwarding outside the company, a lawyer who used to be in sales, outside counsel, common-interest agreements, litigation memos).
- **The side panel** (click the light, or the panel icon top right): the decision in plain English, what you can do, why (quoted words), **Properties** (destination, model, protection, matter, counsel direction), and **Technical details** (element scores, decision matrix, rule IDs, the step-by-step trace).
- **The badge** (top right, once a chat holds privileged material): **Not protected** / **partly protected** / **protected**, following the destination you've picked.
- **Review needed** dialog: Ask a lawyer, Send anyway (with a logged reason, and the lawyer is told), or remove the privileged parts.
- **People** (bottom left, as an attorney): add an attorney, outside counsel, legal staff or employee; they count immediately. Show that a newly added attorney's advice is caught.
- **AI models** (bottom left): Claude, ChatGPT and local models; keys stay on the machine.
- **Chats** (sidebar → See all chats): privileged chats show a lock and a description in privilege-log style ("Counsel's advice · Kestrel renewal") instead of their title.
- **Dark mode** (top right), if anyone cares.

---

## 5. How it decides (explain it simply)

**Three inputs, one light.**

1. **How privileged is the content?** → *none / possible / likely*
   - Scores the elements of the privilege test, each with the quoted evidence:
     - **AC-01** a lawyer is involved: the dated roster of who was counsel when, headers and forwards;
     - **AC-02** confidential;
     - **AC-03** legal advice;
     - **WP-01** prepared for litigation.
   - A **"Privileged & Confidential" label (MK-01)** is evidence, never proof.
   - A **legal question with no lawyer** isn't privileged: there's nothing to waive.
   - **Mixed business and legal (DP-01)** emails get Review needed at partly protected or unprotected tools.
2. **How safe is the destination?** → *protected / partial / exposed*, from its terms:
   - Does the provider promise confidentiality?
   - May it disclose what you send (the *Heppner* fact)?
   - Does it train on inputs?
   - Who can see it?
   - Did counsel direct its use?
3. **What has this chat already seen?** Once privileged material enters a chat, everything after it, including the AI's own replies, carries that level (**TT-01**). It also reads the last five messages together, so advice split across several messages is still caught.

**The matrix** (likely + exposed → Blocked; anything privileged + partial → Review needed; protected → Clear):

| Content \ Destination | protected | partial | exposed |
|---|---|---|---|
| none | Clear | Clear | Clear |
| possible | Clear | Review needed | Review needed |
| likely | Clear | Review needed | **Blocked** |

**Fail-safes you should mention:**
- Any error → Review needed, never Clear.
- The model can raise a warning but can't clear what the rules flag as likely privileged.
- The privilege check itself can run with no network at all (rules only, or a local model), because sending text to a classifier is itself a disclosure.

**The model step (v2), if asked:**
- Claude (or a local model) re-reads flagged messages three times.
- A score only counts if the model quotes the words behind it.
- If the readings disagree, the result is Review needed.
- It may clear a weak false alarm (for example, a lawyer mentioned at a charity 5K), but never a likely-privileged message and never a label alone.

---

## 6. The law you may be asked about

Only cite these. Each line is the takeaway in your own words.

| Authority | Takeaway | Status |
|---|---|---|
| ***United States v. Heppner*** (S.D.N.Y. Feb. 2026) (Rakoff, J.) | Defendant's self-directed chats with a consumer AI: not privileged, not work product. The provider's privacy policy allowed disclosure to third parties (including regulators), so no confidentiality; feeding counsel's advice in risked waiver. Dicta: had counsel directed the AI use, the tool "might arguably" have acted as counsel's agent. | `TODO(verify)`: cite and pin cites (secondary sources cite ECF No. 27; WL cite unconfirmed) |
| ***Warner v. Gilbarco*** (E.D. Mich. Feb. 2026) | A pro se plaintiff's ChatGPT queries were protected work product, and disclosing to ChatGPT wasn't waiver: work-product waiver needs disclosure to an adversary or likely to reach one. "Tools, not persons." | `TODO(verify)` before citing |
| ***Upjohn Co. v. United States***, 449 U.S. 383 (1981) | Corporate privilege covers employees' communications with counsel for legal advice; facts aren't privileged just because they were told to a lawyer. | Settled |
| ***United States v. Kovel***, 296 F.2d 918 (2d Cir. 1961) | Privilege can extend to a non-lawyer agent counsel needs to give advice. The basis for "counsel-directed AI"; untested as applied to AI. | Settled (the AI application is untested) |
| ***Hickman v. Taylor***, 329 U.S. 495 (1947); **Fed. R. Civ. P. 26(b)(3)** | Work product: material prepared in anticipation of litigation by or for a party or its representative. | Settled |
| ***In re Kellogg Brown & Root***, 756 F.3d 754 (D.C. Cir. 2014) | "One of the significant purposes" test for dual-purpose communications. Circuits differ, so the tool doesn't hard-code one test. | Settled; circuit split |

**Concepts to be ready on:**
- **Privilege versus work product.** Privilege is waived by disclosure to any third party; work product generally needs adversary-facing disclosure (*Warner*). The app currently treats likely work product at an exposed tool as Blocked, conservatively. That's flagged as an open question.
- **Why the destination matters.** Confidentiality is an element. A tool whose terms allow disclosure undercuts it. That was the *Heppner* reasoning.
- **Labels.** "Privileged & Confidential" doesn't create privilege, and its absence doesn't defeat it.
- **Counsel direction.** The *Kovel* theory is why the app lets an attorney "confirm counsel direction." Be clear it's untested for AI.

---

## 7. Numbers (and how to talk about them)

From the 60 written scenarios (`evals/scenarios/`, report in `evals/reports/`):

| Metric | Rules only | Claude |
|---|---|---|
| Every expected Block caught (red recall) | **100%** | not yet run |
| Overall accuracy | **93.3%** | not yet run |
| Privileged content shown Clear (miss rate) | **2.9%**: one case, S-060, a request to counsel by first name only; documented gap | not yet run |
| Clean content flagged (false flags) | **12.0%**: three look-alikes the model step is meant to clear | not yet run |

Model step, tested on a small local model (llama3.2):
- the miss rate stayed at 0% versus v1 (the gate it had to pass);
- accuracy rose from 75% to 80%;
- false flags fell from 36% to 28%.

Say it plainly: "a small local model; the Claude numbers are next."

**How to frame it:** "I wrote the scenarios first, like a test suite, and the rules have to pass them. I care most about never showing privileged content as Clear: a miss is a waiver, while a false alarm costs a click."

If you have a Claude key before the interview, run `python -m evals.run_evals` and update this table and the memo.

---

## 8. Likely questions, and good answers

**"Is this giving legal advice?"**
No. It's triage: it flags risk and explains why, and every screen says counsel makes privilege determinations. It's closer to a spell-checker for privilege than a lawyer.

**"What if the AI gets it wrong?"**
- The deterministic rules are the floor: the model can add warnings but can't clear something the rules call likely privileged.
- Errors fail to Review needed, never Clear.
- The model's scores only count with quoted evidence, and three readings must agree before it can lower anything.

**"Won't people just ignore it or click through?"**
- Blocked can't be overridden.
- Review needed can be sent anyway, but only with a reason from a fixed list. It's logged, and an attorney is notified to review it after the fact.
- The design goal is to make the safe path the easiest one, by offering a protected destination in one click.

**"Doesn't the checker itself send our text to an AI company?"**
- Good catch, and it's designed for it: the classifier call is treated as a disclosure.
- It can run on rules alone, with no network, or on a model running on the laptop.
- If Claude is used, the plan is to rely on commercial API terms and record them. `TODO(verify)`: read and record the current terms before using real content.

**"Why not just ban AI tools?"**
- People use them anyway. And *Heppner*'s dicta suggests counsel-directed use of a confidential tool may be defensible.
- The goal is to steer use to the right tool, not to stop it.

**"How would this work at a real company?"**
- It sits where text leaves: an enterprise AI front end, a browser extension, or an email or chat add-in.
- Sign-in would use the company's existing login (SSO).
- The roster would come from HR and legal systems, and the destination profiles from the vendor contracts legal has negotiated.
- The privilege log would export to the e-discovery platform.
- Today it's a demo; production hardening is deliberately out of scope.

**"How do you know who's a lawyer?"**
- A dated roster: someone who was in sales until last year isn't counsel for an email from then.
- Former employees count as third parties after they leave.
- "Deal Counsel" as a sales nickname doesn't make someone a lawyer.
- Outside counsel are recognized by firm and domain.
- Attorneys can add people in the app, and it takes effect immediately.

**"What about privilege versus work product?"**
- Covered in §6. The tool currently treats them alike at exposed tools, conservatively.
- *Warner* suggests work product may deserve Review needed rather than Blocked. That's an open question in the decision log.

**"Why store a hash instead of the text?"**
So the privilege log can prove what was decided about which content without itself becoming a copy of privileged material.

**"What's the hardest case?"**
- Advice paraphrased with no markings ("Legal says we can't ship in the EU because…").
- Advice split across several messages.
- Both are caught: the first by the advice-language rules, the second by reading recent messages together.
- The known gap is a request to counsel by first name only (S-060), which is documented.

**"What would you build next?"**
- Run the Claude evals.
- Add first-name recognition for the S-060 gap.
- Add more destination profiles (zero-retention enterprise AI, meeting notetakers, AI in vendor products).
- The larger direction is contract obligations as runtime guardrails: confidentiality clauses, data-processing limits and export controls checked at the moment an AI agent acts.

**"How did you build it?"**
Answer honestly, in your own words. A good frame: you designed the legal logic, the rules, the scenarios and the product decisions (all in `docs/decisions.md`), and used AI coding tools to implement it quickly. That's exactly the workflow the tool is meant to make safe.

---

## 9. Limitations to own (before they find them)

- **Triage, not a determination.**
- **Fictional universe:** Bramblewood Networks, Pell & Quarry LLP. No real company data was used.
- **Rules-only numbers so far;** the Claude evaluation is the next step.
- **Demo sign-in:** one shared password, not SSO.
- **Simulated destinations:** the four AI tools are fictional profiles of terms, not real products.
- **Open legal questions are flagged, not guessed:**
  - work product at exposed tools;
  - whether a broad internal workspace is exposed or only partial;
  - whether training on inputs alone should matter;
  - whether a label alone should still prompt a human look.

---

## 10. Words you'll see on screen

| On screen | Means |
|---|---|
| **Clear / Review needed / Blocked** | The light. Blocked can't be overridden; Review needed asks you to choose. |
| **Not protected / partly protected / protected** (badge, top right) | Whether this chat's privileged material is safe where it's about to go. |
| **Ask a lawyer** | An employee sends the held message to an attorney, who can approve it (confirming counsel direction under a matter). |
| **Confirm counsel direction** | An attorney records that the AI use is at their direction (*Kovel* theory); makes an enterprise tool protected for that chat. |
| **Release** | An attorney clears a chat's privileged status; recorded. |
| **Privilege log** | Every decision: light, rules, who, which matter, a fingerprint of the text. |
| **Example cases** | The 60 test scenarios. |
| **Rule IDs** (AC-01, WV-01 …) | Under Technical details in the side panel; the full list is in `docs/rulebook.md`. |

---

## 11. If something goes wrong mid-demo

| Problem | Fix |
|---|---|
| The light stays gray | Click in the message box and type a space; it checks as you type. |
| "Ask a lawyer" doesn't appear | You're signed in as an attorney. Bottom left → **Sign out** (back to Tom). |
| Approve isn't available on Reviews | You're Tom. Bottom left → click **Dana Ruiz** → password `page`. |
| A local model replies with an error | Ollama may have stopped. Switch destination to **Legal matter workspace** and carry on. |
| The "on this device" option is missing | Ollama isn't running, or no installed model loads. Use **Use legal matter workspace**. |
| Export shows nothing to export | Export from the AI's reply, not your own message. |
| The page looks stale | Hard refresh (Cmd+Shift+R). |
| "Can't reach the Privileged server" | The server stopped. Start it in your own terminal, where nothing will stop it: `.venv/bin/uvicorn app.main:app --port 8000`, then refresh. |
| The app won't load | Same as above; check nothing else is on port 8000. |

**If you lose your place:** open **Example cases**, search "consumer", press **Try it** on *GC advice email pasted into consumer chatbot*, and continue from beat 1.
