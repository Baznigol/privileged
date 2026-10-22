# Decision log

Each entry: date, decision, reason, and what would change it. Any change to the light logic also needs a rulebook update, scenario updates and an eval re-run (CLAUDE.md, "four-part change").

## D-001 — 2026-10-21 — Initial thresholds and matrix

Thresholds in `config/policy.yaml` v1 and the decision matrix in CLAUDE.md §3 are starting points, not tuned values. They will be tuned against the rules-only baseline (M1) and the full pipeline (M2).

## D-002 — 2026-10-21 — Destination profile fields from *Heppner*

Added `provider_may_disclose` and `trains_on_inputs` to destination profiles. *Heppner*'s confidentiality holding relied on the consumer provider's privacy policy reserving a right to disclose user data to third parties, including regulators. So `provider_may_disclose: true` makes a destination exposed. `trains_on_inputs` is shown but does not change the tier (TODO(legal)).

Source used for the summary: secondary coverage (Cleary Gottlieb, Orrick, Proskauer, ISBA). Richard must confirm against the opinion itself (TODO(verify)).

## D-003 — Classifier provider terms (OPEN)

The classifier call sends user text to the classifier provider, so that provider must qualify as a protected destination. TODO(verify): Richard records here the specific clauses of Anthropic's current Commercial Terms and data-retention policy relied on (confidentiality, no training on API inputs, retention period, any zero-data-retention arrangement), with the date read. Until then, demo with synthetic data only, or run `GATE_MODE=rules_only`.

## D-004 — 2026-10-21 — Team shared space tier

Added a fourth destination, `team_shared_space` (shared_workspace, broad_internal), as the export target for the taint demo. Default tier: exposed (WV-02). TODO(legal): broad internal dissemination may be better modeled as partial.

## D-005 — 2026-10-21 — Rolling-window assessment for split messages

Session taint is a max over levels, so advice split into several "possible" messages never reaches "likely". The detector therefore also assesses the current message together with the last N user turns (`session.context_window_turns`, default 5). Scenario S-014 covers this.

## D-006 — 2026-10-21 — Eval repeats

Current Sonnet and Haiku models reject non-default sampling parameters, so classifier output can vary between runs. Full-mode evals run each scenario `evals.full_mode_repeats` times and score the majority light; agreement rate is reported.

## D-007 — 2026-10-21 — SDK pin

`anthropic>=1.17,<2`. 2.0.0 was published in October 2026; adopt it only after reviewing its changelog.

## D-008 — 2026-10-21 — How rules and model combine

The deterministic rules are a floor. Element scores are merged cautiously (max for AC-01, AC-03, WP-01; min for AC-02), flags are OR'd, and the final content level is `max(merged level, rules-only level)`. The model can raise the level but never lower it. This implements the fail-safe "never Green when rules alone say likely" and keeps the behavior explainable. Cost: the model cannot fix a rules false positive; revisit if false-Yellow rates are high in full-mode evals.

## D-009 — 2026-10-21 — First held-out result and fix

S-016 to S-040 were written after the rules were tuned on S-001 to S-015 and run before any further changes. Result: 39/40 overall, red recall 88.9% (below target). The miss, S-026, named the GC by first name only ("Marcus said…") next to litigation language. Fix: a counsel first name now counts when litigation terms are nearby, and "should not / must not", "admit fault", "used against us" were added as advice/legal phrases. After the fix: 40/40. The pre-fix report is kept as `evals/reports/2026-10-21-rules-only-heldout-before-fix.md`. All 40 scenarios are now tuning data; the next batch should again be run before any rule changes.

## D-010 — 2026-10-21 — Session taint applies to sends, not only exports

In a chat, the whole conversation (not just the new message) goes to the destination. So session taint raises the level for every send, not only for exports. Example: a session tainted in the counsel workspace shows Red for "thanks!" once switched to the consumer chatbot. This is how "switching a session's destination re-evaluates the whole session" is implemented.

## D-011 — 2026-10-21 — Redaction path

Yellow → apply redaction → re-evaluate: if the redacted text comes back Yellow or Green, it is sent, logged as `redacted_sent`. Red → redaction → the user re-sends the redacted text; it follows the same rule (sends at Yellow or Green). In a tainted session sent to an exposed destination, redaction cannot help, because the taint still applies (D-010).

## D-012 — 2026-10-21 — Offline mode

With no `ANTHROPIC_API_KEY`, the gate runs rules-only and chat replies come from a simulated provider (`app/providers/simulated_provider.py`), so the demo works with zero egress. The UI sidebar shows which mode is active.

## D-013 — 2026-10-21 — A legal topic alone is not privileged

Richard asked for the gate to be less restrictive. A message that only discusses a legal topic (AC-03), with no counsel (AC-01) and no litigation context (WP-01), no longer counts as "possible". No lawyer means no privileged communication to waive (*Heppner*: the AI is not a lawyer). The verdict is Green with a note suggesting counsel. Config: `content_levels.possible.legal_topic_alone_counts: false`. S-040 and S-029 change from Yellow to Green. TODO(legal): S-029 (employee dispute prep) and Rule 26(b)(3).

## D-014 — 2026-10-21 — "Send anyway" on Yellow

Also from Richard's "less restrictive" request: Yellow now informs and records rather than blocks. The user can send with a reason from a fixed list (not legal advice / facts only / already shared / counsel approved), logged as `override_sent` with `override_reason`. Red still cannot be overridden. Attestation is offered only where it can help (partial destinations); at exposed destinations the dialog offers a switch to the Counsel-directed workspace instead. Redaction is offered only when something useful remains (`redaction_useful`).

## D-015 — 2026-10-21 — Relayed advice and redaction placeholders

Found in QA: "Legal says we can't ship…" scored only "possible" because no advice verb appeared. Phrases that report a lawyer's conclusion ("Legal says/thinks/told", "per counsel", "our lawyers said") now score AC-01 0.8 and count as advice. The detector also ignores its own redaction placeholders ("[COUNSEL]", "[LEGAL ADVICE REDACTED]"), which previously re-triggered AC-01.

## D-016 — 2026-10-21 — Role- and date-aware roster

From `docs/research-benchmarks.md` (feature 1), based on Harvey LAB privilege-review rubrics. The roster gives each person dated roles (attorney / legal staff / business). AC-01 counts only people acting as counsel on the message date. Informal titles never confer counsel status. Former employees are outside the company after their end date. Attestation is limited to people whose current role is attorney. New scenarios S-041 to S-045.

## D-017 — 2026-10-21 — Forwarding and common interest (CI-01)

Feature 2. Email headers are parsed into per-message blocks with their own dates. A forward of counsel's email to an outside address flags possible waiver; an internal forward does not. `config/common_interest.yaml` lists agreements (domains, effective date): covered parties after the effective date are not third parties (new rule CI-01, authority `TODO(verify)`); before it they are. New scenarios S-046 to S-049.

## D-018 — 2026-10-21 — Business-preserving redaction

Feature 3. Redaction now reflows paragraphs, splits at clause boundaries, and keeps business clauses (rulebook §3a). The harness checks `expected_redaction` (keeps / removes / light after redaction). New scenarios S-050 to S-053.

**Eval honesty.** S-041 to S-053 were written and run before any code changed: 48/53 passed (S-041, S-042, S-044, S-048 and S-053's redaction failed; the old line-by-line redaction already handled S-050 to S-052). Report kept as `evals/reports/2026-10-21-rules-only-features-1-3-before.md`. After the features: 53/53, once one leak found by S-052 was fixed (counsel's "I recommend…" survived redaction when it had no legal keyword).

## D-019 — 2026-10-21 — Local models are a protected destination

Richard asked for locally hosted models in the picker. Models found in Ollama (`/api/tags` on `OLLAMA_URL`, which must be localhost) become `local:<model>` destinations of type `local` with tier **protected**: nothing is disclosed to a third party, which is the core of the *Heppner* risk. Chat goes to Ollama's `/api/chat` with the standard library (no new dependency). A non-localhost `OLLAMA_URL` is ignored so "on this device" can't be spoofed. TODO(legal): whether on-device processing needs documented counsel direction to be protected; whether a local model's logs or caches need a retention note. Possible follow-up: run the classifier on a local model for a full, zero-egress gate.

## D-020 — 2026-10-21 — Instructions and context are gated

Richard asked to add context before a conversation starts. Instructions and context documents go to the model with every turn, so each is evaluated like a message before it is added (Red refused; Yellow needs a logged reason or a protected destination). Adding one raises session taint; its chip shows its own content level. Removing it does not clear taint (TT-01: only counsel release does). Context text is part of the rolling window, so advice split between a document and later messages is still caught. Integrations (GitHub, Drive, Hugging Face) were deliberately left out: each would be an ungated channel into the chat.

## D-021 — 2026-10-21 — UI patterns from beUI

Richard asked to use beUI.dev components. beUI is React + Tailwind + Framer Motion; this front end is plain HTML/CSS/JS with no build step (CLAUDE.md), so the patterns were re-implemented rather than installed: Prompt Input layout, action-menu anatomy, Morphing Modal surface with blurred backdrop, Animated Toast Stack, and beUI's motion tokens and reduced-motion rules. No beUI source is included; MIT notice in `web/THIRD_PARTY_NOTICES.md`. Revisit if the front end ever moves to React.

## D-022 — 2026-10-21 — Product name: "Privileged"

Richard renamed the product from "Privilege Perimeter" to "Privileged" (typed "Privledged"; the correct spelling is used pending his confirmation). The repository folder (`privledge-perimeter`) and the dev database file (`privilege_perimeter.db`) keep their old names so paths and existing chats keep working.

## D-023 — 2026-10-21 — Guided tour as a Dynamic Island with a spotlight

Richard asked for a smoother, easier-to-follow tour using beUI components. The guide is now a beUI-style Dynamic Island (pill ↔ step card, bouncy resize), with a Todo List plan of all ten steps, a spotlight that dims everything except the control to use (following menus as they open), and a tooltip saying what to do. Steps wait for the user; "Do it for me" is always available; Enter/→ advances, Esc closes. The page reserves space under the island so it never hides content. The scenarios page uses beUI Card, segment Tabs with a gliding indicator, a search field, count-up stats, and a preview dialog before running a scenario. Re-implemented in plain CSS/JS (see D-021).

## D-024 — 2026-10-22 — Blocked messages come with a diagnosis and fixes

Richard asked that a blocked message point to a solution. The Blocked card now lists *why*, in plain English, quoting the exact words behind each rule (counsel's name, advice phrases, labels) and the destination's problem. When the message is fine on its own and only the chat's taint blocks it, it says so; verdicts now carry `content_level` (the message alone) for that. Then *how to fix it*, best option first, each with the light it would get: send to the Counsel-directed workspace or a local model (protected); start a fresh chat (when taint is the only reason); or send without the privileged parts (when redaction leaves something useful; re-checked before sending).

## D-025 — 2026-10-22 — Tour and examples become their own pages

Richard found the island-and-spotlight tour too cluttered for attorneys. Replaced with: a **Guided tour page** (six steps, one idea each: the risk under *Heppner*, the three questions, why the destination matters, judgment calls, follow-on content, the record), each with the explanation on the left and a live example computed by the real gate on the right; and an **Example cases page**, a plain searchable list where "Try it" opens a normal chat with a slim banner stating the expected outcome. The "Why this light" panel now leads with the decision and the specific reasons; scores, trace, matrix and rule details sit under a collapsed "Technical details". Supersedes the guide in D-023.

## D-026 — 2026-10-22 — Recent chats only; privileged chat titles hidden

Chat titles come from what was pasted (an email's subject or first line), so they can reveal privileged content to anyone who sees the screen. The sidebar now lists only the five most recent chats and labels any chat that contains privileged material "Privileged chat · date". An "All chats" page lists everything, with privileged titles hidden until the user turns on "Show titles"; the switch resets each time the page opens, and search only matches what is visible. The delete dialog uses the masked label too.

## D-027 — 2026-10-22 — Privilege-log-style chat descriptions

"Privileged chat · date" was safe but useless. Privileged chats now show a description in the style of a privilege-log entry: the kind of material (counsel's advice, relayed legal advice, litigation work product, discussion with counsel, marked privileged) and the matter (short name from the roster) or subject area (contract terms, data privacy, a dispute, employment, export controls, pricing and competition). It describes, never quotes, and is computed deterministically from everything the user put into the chat (`app/titles.py`). Existing chats are backfilled. Full titles remain behind "Show titles" on All chats. TODO(legal): whether matter names themselves are too revealing for some matters (a "sensitive matter" flag could hide them).

## D-028 — 2026-10-22 — Attorney and employee roles; the counsel review queue

Only counsel can confirm counsel direction (KV-01) or release a chat (TT-01), so these are now enforced on the server, not trusted from the form. Who is using the app is a **demo identity** chosen at the bottom left (sent as an `X-User` header; a real deployment would use SSO). People whose current roster role is `attorney` are attorneys; everyone else currently employed is an employee; former employees can't sign in. An attorney confirms or releases **in their own name only**. An employee whose message is held gets **Ask a lawyer** instead: the request goes to the **Reviews** page, where an attorney approves (which confirms counsel direction under a chosen matter and sends the message through the same gate, so a consumer destination still won't send) or declines. Employees can also ask a lawyer to release a chat. An employee's "send anyway" on Yellow is queued for an attorney to review afterwards. Every request and decision is written to the privilege log. Deleting a chat deletes its review items (the log entries stay).

## D-029 — 2026-10-22 — AI model settings in the app: Claude, ChatGPT, Ollama

Richard asked for a place to enter API keys and to choose between providers. An **AI models** dialog (the chip above your name, or the person menu) has one row each: **Claude** (Anthropic key; reads every message alongside the rules and can answer chats), **ChatGPT** (OpenAI key and optional model; answers chats only, never used for the privilege check, because the classifier prompt and evals are Claude's), and **Ollama** (address, which must be localhost or "on this device" would be untrue). A selector sets which provider answers chats; the first key added becomes the default. Keys are checked with a content-free call (list models), written only to the local `.env` (mode 600), never returned to the browser or logged; the UI sees just the last four characters. Only attorneys can change these settings. The simulated destination profiles keep their tiers whichever model answers: the tier describes the terms, not the engine.

## D-031 — 2026-10-22 — Calm pass, after Harvey and Firecrawl

Richard asked for a much less cluttered app, looking at Harvey and Firecrawl. What we took: Harvey keeps the thread monochrome and puts supporting detail in a right-hand panel; Firecrawl uses one input with a single accent colour. Changes: a blocked message is now **one line** above the composer ("Not sent. Sending this to … could waive privilege.") with the best fix as a button and **Options** opening the side panel, which leads with every way to send it safely, then the reasons in plain sentences (two quotes each at most). Rule IDs leave the summary text and live under Technical details. The example-case banner is one neutral line ("Example · title · Expected: Blocked"). The sidebar puts work first (New chat, Reviews, Privilege log), then Recent, then a **Learn** group (Guided tour, Example cases), with no coloured dots. The review dialog is one list of choices separated by lines, with no "Recommended" tag, and the redaction choice is hidden when it would leave nothing useful. Light labels read "Blocked ✕", "Review needed !", "Clear ✓" (icon after the word). Buttons follow Harvey: monochrome and compact (34px, 8px radius); the primary is near-white with dark text, secondaries are outlined, Cancel is a quiet text button, and the send button matches. Colour is reserved for the light itself.

## D-032 — 2026-10-22 — Harvey-inspired light theme

Richard likes Harvey's interface and asked us to reverse-engineer it. Studied with Firecrawl from Harvey's public pages only (its CSS design tokens and product screenshots; the logged-in app wasn't accessible). What Harvey does: a warm grey scale from ivory (#fafaf9) to ink (#0f0e0d) behind semantic tokens (background/border/text primary, secondary, muted); an ink sidebar on an ivory canvas; serif page titles; small radii (4–8px); ink primary buttons and white secondaries; a light grey composer with a small square send button; plain assistant text and grey user bubbles; "Title · Set client matter" in the header; and a toggleable right panel with collapsible sections, including Properties (Agent, Knowledge, Model). We adopted the same structure with our own brand: the same token scale (re-declared in `web/styles.css`), the ink sidebar, serif titles, ink buttons, the light composer, the header's matter ("No client matter" until counsel confirms one), a panel toggle, and a **Properties** section in the side panel (destination, model, protection, matter, counsel direction, this chat, check mode). The traffic light keeps red, amber and green, tuned for a light background; it is the only colour. Harvey's fonts and logo are not used (Inter and Source Serif 4 stand in), and the product name stays Privileged. Supersedes the dark-theme line in CLAUDE.md's UI spec.

## D-033 — 2026-10-22 — Light and dark mode toggle

Richard asked for a light/dark switch at the top right with haptic feedback. The sun/moon button sits at the right of the header on every page. Dark mode reuses the semantic tokens from D-032 with Harvey's dark mapping: ink canvas, ivory text, the grey scale reversed, and brighter light colours tuned for a dark background. The sidebar stays ink in both themes. The theme follows the system setting until the user picks one; the choice is remembered in the browser and applied before the page paints, so it never flashes. Switching grows a circle from the button (View Transitions), or fades colours where that isn't supported, and is instant with reduced motion. Haptics: a short vibration where the browser allows it (Android), and on iOS Safari a hidden native switch is toggled, which gives the system tap. Desktops have no haptics; the icon's turn is the feedback there.

Also on 2026-10-22: the ✓, ! and ✕ glyphs were removed from the light labels, badges, the decision matrix and toasts (toasts now show a small coloured dot), and the tour's checklist uses dots. The text label alone ("Clear", "Review needed", "Blocked") means colour is still never the only signal. Supersedes the icon note in D-031.

## D-034 — 2026-10-22 — Every page follows Harvey's list pattern

Richard asked for the same clean, quiet pages and windows as Harvey (its Vault page as the reference). Every list page now has the same anatomy and nothing else:
- a serif title, with at most one ink action on the right (New chat, Export CSV);
- pill tabs (All / Blocked / Review needed / Clear; All / Privileged / Other; Waiting / Decided / All);
- a plain search box, with any view toggle as a small grey tool group on the right (Chats: show hidden titles);
- a table with a soft grey header and hairline rows, each row with a small icon, a name and a muted sub-line, and a "…" menu for row actions.
Descriptive paragraphs under titles are gone. The light appears in tables as a dot and a word, not a pill. Example cases became one table with the category as the sub-line. Chats hides privileged titles behind a lock icon until the eye tool is on (reset each visit). Reviews became a table; each request opens in a window. The privilege log shows Decision (with destination, attorney and override reason beneath), Light, Rules (shortened) and When; the full fingerprint is in the CSV and on hover. Windows are white with a serif title, a quiet close button and actions at the bottom right. Messages shown inside the tour and review windows read like documents: email fields as a key/value block, a privilege label as a small tag, the body in serif with a soft fade. The bar above list pages no longer repeats the page title.

## D-035 — 2026-10-22 — Popups look like Harvey's sheets

Richard asked for every popup to look and feel like Harvey's notifications sheet. All windows (review choices, AI models, add context, confirm, example preview, a review request) and the side panel now share one floating white sheet: 12px corners, a hairline border and a soft shadow; a sans title at 20px with quiet icon actions on the right; a hairline under the header; a roomy body; actions at the bottom right over a hairline. The backdrop is a light tint, not a blur. Windows open with a short rise and focus the window itself, so no button shows a focus ring until the keyboard is used (the delete confirmation still focuses Cancel, the safe choice). The side panel floats 8px from the window edge; it pushes the chat aside only on wide screens (≥1200px) and floats over it otherwise, and is full-screen on phones. Empty states follow Harvey's pattern too: an outline icon, a short title and one quiet sentence ("Nothing waiting — You are all caught up; nothing needs your attention."), in every table and in the side panel before anything is typed.
