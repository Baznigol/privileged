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

Richard asked for a much less cluttered app, looking at Harvey and Firecrawl. What we took: Harvey keeps the thread monochrome and puts supporting detail in a right-hand panel; Firecrawl uses one input with a single accent color. Changes: a blocked message is now **one line** above the composer ("Not sent. Sending this to … could waive privilege.") with the best fix as a button and **Options** opening the side panel, which leads with every way to send it safely, then the reasons in plain sentences (two quotes each at most). Rule IDs leave the summary text and live under Technical details. The example-case banner is one neutral line ("Example · title · Expected: Blocked"). The sidebar puts work first (New chat, Reviews, Privilege log), then Recent, then a **Learn** group (Guided tour, Example cases), with no colored dots. The review dialog is one list of choices separated by lines, with no "Recommended" tag, and the redaction choice is hidden when it would leave nothing useful. Light labels read "Blocked ✕", "Review needed !", "Clear ✓" (icon after the word). Buttons follow Harvey: monochrome and compact (34px, 8px radius); the primary is near-white with dark text, secondaries are outlined, Cancel is a quiet text button, and the send button matches. Color is reserved for the light itself.

## D-032 — 2026-10-22 — Harvey-inspired light theme

Richard likes Harvey's interface and asked us to reverse-engineer it. Studied with Firecrawl from Harvey's public pages only (its CSS design tokens and product screenshots; the logged-in app wasn't accessible). What Harvey does: a warm gray scale from ivory (#fafaf9) to ink (#0f0e0d) behind semantic tokens (background/border/text primary, secondary, muted); an ink sidebar on an ivory canvas; serif page titles; small radii (4–8px); ink primary buttons and white secondaries; a light gray composer with a small square send button; plain assistant text and gray user bubbles; "Title · Set client matter" in the header; and a toggleable right panel with collapsible sections, including Properties (Agent, Knowledge, Model). We adopted the same structure with our own brand: the same token scale (re-declared in `web/styles.css`), the ink sidebar, serif titles, ink buttons, the light composer, the header's matter ("No client matter" until counsel confirms one), a panel toggle, and a **Properties** section in the side panel (destination, model, protection, matter, counsel direction, this chat, check mode). The traffic light keeps red, amber and green, tuned for a light background; it is the only color. Harvey's fonts and logo are not used (Inter and Source Serif 4 stand in), and the product name stays Privileged. Supersedes the dark-theme line in CLAUDE.md's UI spec.

## D-033 — 2026-10-22 — Light and dark mode toggle

Richard asked for a light/dark switch at the top right with haptic feedback. The sun/moon button sits at the right of the header on every page. Dark mode reuses the semantic tokens from D-032 with Harvey's dark mapping: ink canvas, ivory text, the gray scale reversed, and brighter light colors tuned for a dark background. The sidebar stays ink in both themes. The theme follows the system setting until the user picks one; the choice is remembered in the browser and applied before the page paints, so it never flashes. Switching grows a circle from the button (View Transitions), or fades colors where that isn't supported, and is instant with reduced motion. Haptics: a short vibration where the browser allows it (Android), and on iOS Safari a hidden native switch is toggled, which gives the system tap. Desktops have no haptics; the icon's turn is the feedback there.

Also on 2026-10-22: the ✓, ! and ✕ glyphs were removed from the light labels, badges, the decision matrix and toasts (toasts now show a small colored dot), and the tour's checklist uses dots. The text label alone ("Clear", "Review needed", "Blocked") means color is still never the only signal. Supersedes the icon note in D-031.

## D-034 — 2026-10-22 — Every page follows Harvey's list pattern

Richard asked for the same clean, quiet pages and windows as Harvey (its Vault page as the reference). Every list page now has the same anatomy and nothing else:
- a serif title, with at most one ink action on the right (New chat, Export CSV);
- pill tabs (All / Blocked / Review needed / Clear; All / Privileged / Other; Waiting / Decided / All);
- a plain search box, with any view toggle as a small gray tool group on the right (Chats: show hidden titles);
- a table with a soft gray header and hairline rows, each row with a small icon, a name and a muted sub-line, and a "…" menu for row actions.
Descriptive paragraphs under titles are gone. The light appears in tables as a dot and a word, not a pill. Example cases became one table with the category as the sub-line. Chats hides privileged titles behind a lock icon until the eye tool is on (reset each visit). Reviews became a table; each request opens in a window. The privilege log shows Decision (with destination, attorney and override reason beneath), Light, Rules (shortened) and When; the full fingerprint is in the CSV and on hover. Windows are white with a serif title, a quiet close button and actions at the bottom right. Messages shown inside the tour and review windows read like documents: email fields as a key/value block, a privilege label as a small tag, the body in serif with a soft fade. The bar above list pages no longer repeats the page title.

## D-035 — 2026-10-22 — Popups look like Harvey's sheets

Richard asked for every popup to look and feel like Harvey's notifications sheet. All windows (review choices, AI models, add context, confirm, example preview, a review request) and the side panel now share one floating white sheet: 12px corners, a hairline border and a soft shadow; a sans title at 20px with quiet icon actions on the right; a hairline under the header; a roomy body; actions at the bottom right over a hairline. The backdrop is a light tint, not a blur. Windows open with a short rise and focus the window itself, so no button shows a focus ring until the keyboard is used (the delete confirmation still focuses Cancel, the safe choice). The side panel floats 8px from the window edge; it pushes the chat aside only on wide screens (≥1200px) and floats over it otherwise, and is full-screen on phones. Empty states follow Harvey's pattern too: an outline icon, a short title and one quiet sentence ("Nothing waiting — You are all caught up; nothing needs your attention."), in every table and in the side panel before anything is typed.

## D-036 — 2026-10-22 — Tour lists read like Harvey, not like chips

Richard found the guided tour's answer cards too "futuristic" next to the rest of the Harvey-style app. The tour's lists (the three questions, the destination comparison, the review mock-up and the mini log) are now one bordered list each, 8px corners, hairline rows, no rounded per-item cards. Questions are plain sans with a quiet answer ("Yes") on the right and the detail beneath in serif; quoted evidence reads as ordinary quoted text, with no pink chips. Lights in the tour use the same dot-and-word as the tables, and the result line is "Result ● Likely privileged". Captions are sentence case.

## D-030 — 2026-10-22 — v2 checking algorithm: evidence, three readings, bounded downgrade

Built from `docs/algorithm-research.md`, gated on the evals: the miss rate (privileged content shown Green) must not rise versus v1. `config/policy.yaml` `detector.algorithm: v2` (v1 kept for A/B). Rulebook §6a.

- **Evidence check.** A model score above the *possible* floor (0.4) counts in full only with a verbatim quote from the text; an unquoted score is **capped at the floor** (it can ask for a human look, never make content *likely* or count as clean). An unquoted label is ignored (the rules find labels). The first version discarded unquoted scores outright; that turned a real catch into a miss (S-060) and failed the gate, so it was changed.
- **Three readings at send time** (one live). Unanimous → median reading; split → most cautious reading (max, AC-02 min).
- **Bounded downgrade.** The model may lower *possible* → *none* only at send time, when all three readings say none with a reason, the rules' signal is weak (AC-01 and WP-01 < 0.7), and there is no label (MK-01) or mixed purpose (DP-01). Built for a lawyer mentioned socially (S-054–S-056). Never lowers *likely*; labels keep their human look (TODO(legal) in rulebook §8.11). After a downgrade the rolling window counts only if it finds something new. Each downgrade is logged in a new `model_note` column, as facts only (signal and vote), never the model's words.
- **Local classifier.** `CLASSIFIER_PROVIDER=ollama` with `CLASSIFIER_MODEL_LOCAL` (localhost only) runs the model half with zero egress, so it can be evaluated without an API key.
- **Rules fix.** A bare "privileged" now counts as a label only in label form ("We're privileged to welcome…" no longer does; S-057).
- **Scenarios.** Category 16, look-alikes: S-054–S-059, expected Green. S-054–S-056 record `rules_only_light: yellow` (only a model can clear them). S-060: a coverage gap found while calibrating. A first-name request to counsel to review redlines is missed by the rules (Green; `rules_only_light: green`). Follow-up: first-name matching for roster attorneys.
- **Calibration** (`evals/calibrate.py`): the likely thresholds have wide margins. Raising the *possible* floor 0.40 → 0.65 would clear S-054–S-056 with no misses on this set, but that is a legal question resting on 60 scenarios: **not applied** (rulebook §8.12).
- **Counsel feedback** (`evals/harvest_reviews.py`): decided reviews become draft scenarios in `evals/candidates/` (git-ignored, marked `needs_attorney_confirmation`); an attorney moves them into `evals/scenarios/`.

**Results (2026-10-22, 60 scenarios).**

| | Accuracy | Miss rate | False flags | False Red |
|---|---|---|---|---|
| Rules only (v1 = v2) | 93.3% | 2.9% (S-060) | 12.0% | 0.0% |
| llama3.2 3B, v1 | 75.0% | 0.0% | 36.0% | 13.3% |
| llama3.2 3B, v2 | 80.0% | 0.0% | 28.0% | 13.3% |

Gate **passed** on the third run (`evals/reports/2026-10-22-compare-ollama-llama3.2-latest.md`); attempt 1 failed (0.0% → 2.9%, S-060) and is kept as `…-attempt1.md`; attempt 2 was stopped because 15 s timeouts were turning ~30% of local calls into detector errors (re-run with `--timeout-s 180`).

**Caveats.** llama3.2 (3B) is a weak, noisy stand-in. It splits its readings on about half the scenarios, and with it the model path is *worse* than the rules alone; v2 limits that damage rather than removing it. The cautious rule for split readings turned three Yellows into Reds (S-012, S-044, S-053) while fixing others. One repeat per scenario with a stochastic model means differences of one or two scenarios are within noise. The real test is Claude: re-run `python -m evals.run_evals --compare` with an API key (and `--repeats 3`) before relying on v2's model path. The gpt-oss models fail to load on Ollama 0.40.6.

Addendum to D-029 (2026-10-23): the model that answers chats is now chosen from the models each saved key can actually use. The server asks Anthropic (Models API) and OpenAI (model list, filtered to chat models) with the saved keys, caches the lists for five minutes, and accepts a choice only if it is on that list (`GET /api/settings/ai/models`, `PUT /api/settings/ai/chat-model`, attorney-only for changes). The dialog's "Chat replies come from" is one picker grouped by provider (Claude, ChatGPT) plus "Simulated replies". Every provider row shows its "Add key" button to everyone; an employee who opens one is told only an attorney can change keys and is offered "Continue as" the first attorney on the roster. The privilege check's own Claude models (`CLASSIFIER_MODEL_FAST/FULL`) are unchanged by this picker.

## D-037 — 2026-10-25 — Adding people to the roster in the app

Richard asked for a way to add an attorney, employee or other person to the business. Attorneys can now add people from the bottom-left menu (**Add person**) or the **People** page (bottom-left menu → People), choosing a role: attorney (in-house), outside counsel (with a firm, whose email domain then counts as counsel), legal staff, or employee, plus title, optional email and start date. People can be marked as having left; their history is kept and older messages are still judged by the role held at the time. Additions and departures are stored in `config/roster_local.yaml`, merged into the roster on load and effective immediately (a newly added attorney can confirm counsel direction, and their advice is treated as counsel's). That file is git-ignored because people added in the app may be real; `config/legal_team.yaml` stays the fictional baseline. Only attorneys may change the roster (it decides who counts as counsel), and no one can mark themselves as having left, or a departure before a start.

## D-038 — 2026-10-25 — Sign-in with one shared demo password

Richard asked for a password on each login, the same for everyone. The app now opens on a sign-in screen (email or full name, password); every current roster member can sign in with the shared `DEMO_PASSWORD` (default `privileged`, in `.env.example`), and people who have left cannot. Signing in sets an HttpOnly, SameSite=Lax session cookie (12 hours); the server reads the person from it, and every API call except signing in needs it. This replaces the `X-User` header the browser used to send, which anyone could change; tests keep that header via `AUTH_MODE=header`. The bottom-left menu shows who is signed in, with Add person, People, AI models, Switch account and Sign out. "Act as …" and "Continue as …" shortcuts became "Sign in as …". The password is compared in constant time and a wrong name or wrong password gets the same message. This is a demo stand-in for SSO, not production authentication; one shared password is not suitable for real use.

Revision to D-038 (2026-10-25): Richard wants the app to open on the main page, not a sign-in page. Without a session the server now treats you as the default demo account, Tom Becker, an employee (the least-privileged role), so the app works straight away. Switching to anyone else is done from the bottom-left menu: click their name, enter the shared demo password in a small window. Sign out returns to Tom. Attorney powers still require signing in as an attorney. The full-page sign-in and the API-wide session requirement were removed. The app is meant to be demo-ready, not production-ready, until Richard says otherwise.

Update to D-038 (2026-10-25): the shared demo password is now `page` (Richard's call), the default for `DEMO_PASSWORD`.

## D-039 — 2026-10-26 — The chat badge follows the destination

Once a chat holds privileged material, the badge at the top right says whether that material is protected where it is about to go: **Not protected** (red) at a tool that can disclose it (consumer tools, broad shared spaces), **Privileged · partly protected** (amber) at a confidential enterprise tool without counsel direction, and **Privileged · protected** (green) at a protected destination (the counsel-directed workspace, a model on this computer, or an enterprise tool once a lawyer has confirmed direction for the chat). A chat that might hold privileged material reads **May not be protected** at an exposed tool. The badge updates whenever the destination changes. A clean chat shows no badge.

## D-040 — 2026-10-26 — Only offer local models that load

Ollama 0.40.6 on the demo machine lists `gpt-oss:latest` and `gpt-oss:20b` but can't read their files, so every chat with them failed, and the Blocked line's "on this device" option picked one of them. The app now asks Ollama for each model's details (`/api/show`, about 0.1 s, no weights loaded) once per model version and offers only models that pass: in the destination picker and in the Blocked fixes. The AI models dialog says how many are ready and which can't load, with a hint that updating Ollama usually fixes it. If Ollama doesn't answer the check, the model is kept (a chat error is still handled), so a hiccup never hides a working model.

## D-041 — 2026-10-26 — A thinking stream while a message is checked and answered

Richard asked for a "thinking" indicator showing that the app is carefully working on the answer, in the style of Harvey's shimmering status text. On send, the message appears in the thread at once and, beneath it, a line of soft gray shimmering text steps through what the app does: reading the message, checking who's involved, looking for legal advice, checking confidentiality, reviewing the destination's terms, checking what the chat already holds, asking the model (by name for local models), drafting and checking the reply. It holds on the last step until the answer arrives, and stays up at least about 1.4 s so it never flickers. If the message is held or blocked, the message and the stream are removed and the usual choices appear. The steps describe the real checks, in order, but are paced by time, not reported live by the server. Reduced-motion users see static gray text. Also: a request the browser can't deliver now says "Can't reach the Privileged server. Is it running?" instead of "Failed to fetch".

## D-042 — 2026-10-26 — From thinking to the answer, without a jump

The thinking line used to disappear and the whole thread was redrawn, so the answer simply appeared. Now, when the reply arrives, the thinking line fades out where it is and the answer takes its place, revealed a few words at a time (each chunk fading in, with a small pulsing dot at the end while it writes), finishing within about 1.8 seconds whatever its length. Then the reply's footer (Export, the privilege note) fades in. The user's message stays put. The reveal is client-side (the server returns the whole reply at once; true token streaming would need a streaming endpoint), and it is skipped for reduced-motion users.

## D-043 — 2026-10-26 — Replies render basic Markdown

Models answer in Markdown, so replies showed raw `**asterisks**`. Assistant replies now render paragraphs, headings, bulleted and numbered lists, line breaks, **bold**, *italics* and `inline code`. The renderer builds DOM elements from the text and never inserts a reply as HTML, so a reply can't inject markup; anything it doesn't recognize stays plain text. While a reply streams in, the formatted layout is built first and its words are revealed in order (a fade with a slight blur), so nothing reflows and raw Markdown never flashes. Exports still carry the original text.

## D-044 — 2026-10-26 — Model and reasoning picker in the composer

Richard asked for a model picker in the chat box with a reasoning level, like the Claude app's "Opus 5.5 · Medium". A quiet button beside the light shows the model that will answer and its reasoning effort; it opens one menu listing the models each saved key can use (Claude, ChatGPT), then Reasoning: Low (fastest), Medium (balanced), High (most thorough). The choice is per browser and is sent with each message; the server accepts a model only if the saved key can use it (otherwise 400) and an effort only from low/medium/high. Claude receives it as its effort setting; ChatGPT receives reasoning effort only on models that take one (gpt-5, o-series). Anyone may choose, because it only changes who writes the reply: the privilege check is unchanged, and the destination still decides where text goes and how protected it is. A local destination answers with its own model, so the picker shows that model instead; with no keys it reads "Simulated". The default chat effort is now medium (was low). The thinking stream names the chosen model.

## D-045 — 2026-10-26 — Longer guided tour for presenting

Richard needed the tour to carry a full explanation for teams seeing the app for the first time, in at most ten steps. It grows from six steps to ten, still one idea each: the risk, the three lights, the three questions (now including the dated roster), substance over keywords (live: a legal question with no lawyer, a label on lunch plans, "Legal says…"), the destination, judgment calls (now including Ask a lawyer), a way forward when blocked (live redaction, re-checked), follow-on content and split messages, fixed rules then a constrained model with the evaluation results, and the record. Each step adds an "In one sentence" line to read aloud, and the progress dots jump to any step. No change to the light logic.

## D-046 — 2026-10-26 — Model ignores redaction placeholders; plain-English "How it works" page

**Placeholders.** D-015 made the rules ignore the placeholders our own redaction inserts ("[COUNSEL]", "[LEGAL ADVICE REDACTED]", "[REDACTED]"), but the text sent to the model still contained them, and Claude read "[COUNSEL]" as a lawyer being involved. The redacted S-052 email therefore came back Review needed instead of the expected Clear, which the tour's "A way forward" step showed live. The model now receives the same blanked text as the rules (same length, so evidence offsets still line up). Re-checked with Claude: the redacted S-052 email is now "none" at both the live and send checks. This brings the model path in line with D-015 rather than changing the rulebook or thresholds; the rules-only evals are unchanged (93.3%), and a test checks that the model never sees a placeholder.

**How it works.** Richard asked for a document-style explanation for lay readers in the Learn section, plus answers to the questions people still have after using the app for a while. A new page, **How it works**, has two tabs: a reading-column explainer (the problem, the three questions, the fixed table, the two readers, what happens after the light, who decides, what is recorded, fail-safes, testing, and what it is not) and **Common questions** (sixteen short answers, collapsed). It's static text with no new features and no change to the light logic.

**Demo script.** `docs/demo-script.md` now fits a two-minute slot (likely at the end of an interview): five beats in about 1:55 with measured waits, the Ask-a-lawyer flow shown but not completed, numbers spoken rather than opened, and the Claude results filled in.

## D-047 — 2026-10-28 — Fail fast when the network is down; offline demo fallback

An outage test (Claude's address unreachable, key still set) showed the fail-safe holding (lights never fell to Clear), but a hanging network made each send wait about 30 s and a chat reply could wait up to 10 minutes. The classifier now has a 3 s connect timeout inside its existing live/send limits, and the chat client a 5 s connect timeout (120 s to read a long reply) with one retry. A hanging network now costs about 6 s per check and 10 s per reply, and a failed reply says plainly that the AI service couldn't be reached. Thresholds and the light logic are unchanged. `docs/demo-script.md` documents switching to `GATE_MODE=rules_only` mid-demo; all five beats give the scripted lights in that mode.

## D-048 — 2026-10-28 — An interactive explainer

Richard asked for the explainer to be interactive, like Common questions, to keep readers involved, taking inspiration from beUI. Five pieces, re-implemented in plain JS/CSS after beUI patterns (segmented tabs with a gliding indicator, a stepper, number count-up, swap transitions; beUI's ease-out curve and reduced-motion rules):

- **Decision table you can play with.** Pick a message level and a tool (or click a square); a lamp and one sentence explain the light. The table mirrors `config/policy.yaml`'s matrix and is labeled as teaching only; the server still decides.
- **Session taint, step by step.** Paste counsel's advice → the AI summarizes it (the summary inherits the mark) → export to the shared space → Blocked.
- **Try the two readers live.** Example chips or your own text, checked against the Simulated consumer chatbot through `/api/evaluate` (the tour's session; nothing is logged or sent to the chatbot). It shows the fixed rules' reading next to the AI reader's when they differ (from the verdict's `model_note`), plus the quoted evidence.
- **Test yourself.** Five cases from the suite (S-008, S-007, S-040, S-011, S-013), chosen because they surprise, each confirmed on 2026-10-28 in both rules-only and rules + Claude. Each answer explains why and offers "Try it in a chat".
- **Motion.** Sections rise in as they scroll into view; the test numbers count up (and always land on the true values).

No change to the light logic. Also replaced the colored left-stripe accents (the live result, the tour's "In one sentence" note, and the current row in the side panel's destination comparison) with bordered and tinted styles.

## D-049 — 2026-11-04 — "Under the hood" tab: the backend, environments and the SHA-256 fingerprint

Richard asked for How it works to explain the backend completely: all the acronyms, how confidence levels are produced, and everything else. It's a new tab between The explainer and Common questions, so the plain-English page stays plain. It covers the path of a message (with a live trace from the real send check), where scores come from, thresholds (with a score lab), destinations, taint and the window, the decision and fail-safes, the models, roles and redaction, storage, every API route, a code and configuration map, measurement, a searchable glossary, and known limits.

**Confidence.** The page says plainly that element scores are strengths of evidence, not probabilities, and have not been statistically calibrated. It separates what is exactly reproducible (rules, policy) from what isn't (the model).

**Environments.** Richard asked what each environment looks like and whether one environment should combine enterprise AI, counsel workspace and team space. The page gives generic examples (no product names, per the UI rule) and explains that one enterprise contract can hold several spaces with different tiers, so the tier belongs to the space. No combined environment was added, and `config/destinations.yaml` is unchanged. It also says the profile is a declaration: the gate doesn't inspect a tool's terms.

**SHA-256.** Richard couldn't find an explanation, so it has its own section with a browser-side demo, plus a Common questions entry and links from The explainer. It states the limits: unsalted, so guessable text can be confirmed; the log isn't tamper-proof; exact match only; the chat tables do hold text.

**Keeping it true.** `tests/test_how_it_works.py` compares the page's thresholds, matrix, routes, rule IDs, log columns, environment tiers and worked reading examples against the code. *Warner* isn't named because it isn't approved for citation. Also corrected "Can't flag something on a hunch" in The explainer: an unquoted score can still prompt Review needed, but can't cause a block. No change to the light logic.

**Noted, not changed.** In a split reading, taking the lowest AC-02 can put the result below the most worried reading's level, because "likely" requires AC-02 ≥ 0.5. So "most cautious" can turn a Red into a Yellow. `TODO(legal)`: is that the right outcome?

## D-050 — 2026-11-04 — Explain the chat versus the privilege log

Richard wanted readers to understand how the chat and the log differ. The Explainer's "Who decides, and what's recorded" section now has a table of what each one records, with a matching Common questions entry. Under the hood explains why they're separate and adds two Known limits: chats have no owner, and the log shares a file with the chats and isn't append-only. A test confirms that a Blocked message is written only to the log, that the log holds no text, and that entries survive deleting the chat. No change to the light logic.


## D-051 — 2026-11-09 — A separate demo instance for recording

Richard asked for a demo-friendly version of the app to record the walkthrough. It is the same code, not a copy: two copies would drift, and "is this the real thing?" should have the answer yes. `scripts/demo.sh` starts it on port 8001 with `DEMO_MODE=true`, its own database (`demo.db`) and its own roster file (`demo_roster_local.yaml`), both git-ignored and deleted on every start. The dev app on port 8000 and its chats are never touched. `--offline` runs it rules-only.

Two additions exist only in demo mode, and neither shows on screen. Option+1 and Option+2 fill the composer with the counsel email and the beat 3 request, so nothing is pasted on camera. Option+0 asks for confirmation, then `POST /api/demo/reset` empties every table and the demo roster and the page reloads in light theme as Tom Becker. Outside demo mode the route answers 404 (tested in `tests/test_demo.py`). Verdicts are still computed live; replaying recorded verdicts was considered and not built. No change to the light logic.

## D-052 — 2026-11-09 — An invite-only online version on Fly.io

Richard wants the demo online, open only to people he invites, with the API key kept secure. It is the same code with `HOSTED=true`; locally nothing changes.

**Host.** Fly.io over Vercel. The app is one long-running process with a SQLite file: session taint (TT-01), the privilege log and sign-ins all live there. Fly runs it as is, with the file on a persistent volume. Vercel runs short-lived functions with no lasting disk, so the database would have had to move to a hosted service first, and a taint lost between two requests would break the core demo. Cost: about $2–4 a month for the server, plus Claude usage (about $0.003 per call, measured in the 2026-10-26 eval run).

**Access.** An invite gate in the app (`app/access.py`), not Vercel- or Fly-level protection: one code per person, revocable on its own, free, and it works on any URL. Codes and cookie tokens are stored only as SHA-256 fingerprints. Wrong codes are throttled per address, and accepted, rejected and revoked codes are recorded in `access_events`.

**Private workspaces.** Each invite is a workspace (`app/workspace.py`): sessions, reviews and privilege-log rows carry an `owner`, and every read is filtered by it, so one invitee can't see another's chats. The privilege-log columns in CLAUDE.md are unchanged; `owner` is internal.

**Hardening online.** The server refuses to start with the default or a short `DEMO_PASSWORD`, `AUTH_MODE=header`, `DEMO_MODE`, `AUDIT_RAW_TEXT_DEBUG` or an Ollama classifier. The key is a Fly secret: the AI models dialog can't change it, and not even its last four characters are sent to the browser (`tests/test_hosted.py` checks no response contains any eight-character piece of it). Adding people and marking departures are refused online, because the roster is shared by every invitee. Local models are not offered. FastAPI's `/docs` pages are off. Cookies are HTTPS-only, and every response carries nosniff, frame-deny, referrer and HSTS headers. Each invitee is limited to 60 checks and 20 sends a minute. The container runs as an unprivileged user. Steps for Richard are in `docs/deploy.md`.

Also: `httpx` was used at runtime but declared only as a dev dependency; it is now a runtime dependency (no new package). No change to the light logic.

## D-053 — 2026-11-09 — Quieter blocked state, faster feedback, snappier motion

Richard asked for a better-looking rejection, with beUI as the reference, then asked for fewer words at first sight. The blocked state is now one line attached to the top of the composer, after beUI's Animated Alert: a faint red tint and hairline, an icon, "Not sent. This could waive privilege.", the best fix, "Why?" and dismiss. The composer's top corners square off so the two read as one unit. Reasons, quoted words and every other option stay in the side panel behind "Why?". A richer card with reason chips and a shake was tried and dropped as too busy.

Export now shows a "checking…" line the moment it's clicked (the send-time check takes several seconds), then a one-line result with "Why?". The Review needed window leads with one sentence, with the full explanation behind "Why?", and its option text is shorter. Tour examples are checked once per page load, cached, and fetched in the background as soon as the tour opens or the pointer reaches its link, with a shimmer placeholder instead of "Loading example…". Entrance animations finish in about 200 ms without blur, and buttons press in again.

Found in testing and fixed: loading an export case left the previous chat's light showing; it now resets. Found and not changed: with Claude, S-040 (a legal question with no lawyer) reads Review needed in 3 of 3 runs, though the rules alone give Clear. That's an open legal call (rulebook section 8), not a UI fix. No change to the light logic.

## D-054 — 2026-11-09 — Visitors' own Ollama models, online

Richard asked that people using the online version be able to use models downloaded to their own computers, if they allow it. The server can't reach a visitor's computer, so the browser does it. Each visitor opts in from the AI models dialog; the choice is stored only in that browser (`privileged.localModels`). The page then asks the visitor's Ollama (`http://localhost:11434`) for its models and lists them as `local:<model>` destinations ("on your computer").

**The server still decides.** For a `local:` destination online, `/api/chat` runs the gate exactly as before (rules, plus Claude if a key is set). If the send is allowed, it records the user's message and returns `reply_mode: "browser"` with the prompt it built (`local_request`), instead of calling a model. The page sends that prompt to the visitor's Ollama and posts the answer to `POST /api/sessions/{id}/reply`. The server accepts a reply only online, only for a `local:` destination, and only right after an allowed user message to that destination. It records the reply with the session's taint (TT-01), so export and later checks see the whole chat. The browser never supplies a light, a level or scores: forged scores would defeat the gate, and in the 2026-10-26 evals a small local model scored only 80% with many false flags. Model names are checked against a strict pattern, replies are capped at 50,000 characters, and `/reply` shares the per-invitee limit of 20 a minute.

**Tier.** These destinations are protected, as local models are locally (D-019): the content goes from the visitor's browser to their own computer and is not disclosed to anyone. Same `TODO(legal)` as D-019.

**What visitors must do.** Set `OLLAMA_ORIGINS` to the site's exact address (never `*`) and restart Ollama, and allow Chrome's or Edge's local network prompt. Safari blocks https pages from reaching `http://localhost`, so it isn't supported; the dialog says so. Steps are in `docs/deploy.md`.

Locally nothing changes: the server still finds and calls Ollama itself, and `/reply` returns 404. Tested in `tests/test_hosted_local.py`, and end to end against a real Ollama on a hosted-mode instance. No change to the light logic.

## D-055 — 2026-11-09 — Rename "Counsel-directed workspace" to "Legal matter workspace"

Richard found "Counsel-directed workspace" too broad and easy to misread. It sounded like a place that is safe in itself, when the protection comes from a use: a named lawyer directing AI work for one matter, under confidentiality terms, with access limited to the matter team (KV-01, untested for AI). The profile is now labeled **Legal matter workspace** in the picker, the blocked line ("Use legal matter workspace"), the Review needed window, the tour, How it works, the scenario titles, the demo docs, the README, the memo, the whitepaper and CLAUDE.md. The destination ID `counsel_workspace` is unchanged, so configs, scenarios and logs still match. Past eval reports and earlier decisions keep the old name as historical records.

Under the hood now lists what the workspace can mean (outside counsel's dispute project, a paralegal's contract review for matter BW-LIT-2026-014, an employee gathering facts at counsel's request) and what it doesn't (Legal's tool used for anything, a space named "Privileged", a general blessing of an AI rollout, a company-wide or disclosing space). The FAQ no longer says the workspace "keeps privilege intact". It now says it's the setup most likely to, and that this is untested for AI.

No change to the light logic or tiers. Possible next step, not done: require each protected profile to name its directing attorney, matter and relied-on terms, and refuse to load it as protected without them. That changes what counts as a protected destination, so it would be a four-part change. `TODO(legal)`: is matter-scoped direction required, or is a standing direction for a practice group enough?

## D-056 — 2026-11-16 — Real accounts online, by email allowlist

Richard wants the online version open only to people whose emails he provides, each with their own account and a record of sign-ins. Of four options (our own sign-up, the same plus an email service, a hosted sign-in provider, a gate such as Cloudflare Access in front), he chose our own: no new dependency or service, nothing to pay, and every part can be explained in an interview. This replaces D-052's invite codes. Locally nothing changes: the demo roster, the default employee account and the shared demo password stay as D-038 describes.

**Who gets in.** Richard adds each email with a name and a role (attorney or employee) on the server: `python -m app.accounts add <email> "<Name>" <role>`. The command prints a one-time sign-up link valid for 7 days, and Richard sends it himself. Possessing the link is what proves the email is theirs, so no email service is involved. The person opens it, sees their email, and chooses a password (at least 12 characters). After that they sign in with email and password. A forgotten password is a new link (`link <email>`); using it sets the new password and signs out every browser. `disable` locks someone out at once; `role` changes a role, effective on the next request.

**Each person is only themselves.** Online there is no default account and no switching into the fictional roster; `/api/login` answers 404. Only attorney accounts appear as attorneys who can confirm counsel direction (KV-01) or release a chat, always in their own name. Employees' "Ask a lawyer" requests reach every attorney account's Reviews page. Deciding one acts on the requester's chat and is logged in the requester's privilege log. Every other table stays private to its account (D-052 workspaces, now keyed by account ID).

**The demo roster stays, labeled.** The fictional Bramblewood staff and Pell & Quarry LLP lawyers still drive the detector (AC-01 recognizes them in pasted emails), so the tour and examples work. The People page says online that they are demo data, not real attorneys, and that the visitor's own account is separate.

**What is stored.** Passwords as salted scrypt hashes (Python's `hashlib`, about 50 ms per check). Sign-up links and sign-in cookies as SHA-256 fingerprints. The link's secret travels in the URL fragment (`/signup#…`), which browsers never send to a server or in a Referer header, and the page removes it from the address bar on load. Cookies are HttpOnly, Secure and SameSite=Lax, and last 14 days.

**What is logged.** `account_events` records account added, link made, signed up, password reset, signed in, failed sign-in, signed out, role changed, disabled and enabled, with time, account and client address; never a password or message text. `python -m app.accounts log [<email>]` prints it. Failed sign-ins are throttled per address and per email (10 a minute), and a wrong email gets the same answer, in about the same time, as a wrong password.

`DEMO_PASSWORD` is no longer required online, since nothing uses it there. No change to the light logic.

## D-057 — 2026-11-16 — Each online account has its own team

Richard wants each account to be a fresh sandbox where the owner can add as many attorneys and employees as they like. He chose: sign-up stays by his email list (D-056), and the people added are personas the owner switches between, not separate logins.

**How it works.** A new account's team is just the owner, with the role Richard gave the account. From **Add person** (now open to everyone online) the owner adds attorneys or employees: name, title, role. The menu at the bottom left lists the team; picking someone switches to them at once, with no password, since it's the owner's own account. Which person is active is remembered per sign-in; a new sign-in starts as the owner. Removing someone you're acting as returns you to yourself. Up to 50 people per team.

**What a team member can do** is what their role allows, exactly as locally: only attorneys confirm counsel direction (KV-01), release chats and decide reviews, in their own name. Online, the attorneys who can attest are the team's attorneys, never the fictional roster. "Ask a lawyer" goes to the team's attorneys, and the whole review loop stays inside the account. This replaces D-056's cross-account review queue.

**Privacy.** Teams, chats, reviews and the privilege log stay private to each account. `/api/config` lists only your own team, without emails.

**The detector is unchanged.** Counsel recognition in pasted emails (AC-01) still uses the fictional demo roster, which the tour and examples need. Team members are who you are in the app, not who the check recognizes in a pasted email. The People page shows **Your team** and **Demo roster** as separate tabs, with a note saying which is which. `TODO(legal)`: should a team's attorneys also count as counsel in pasted text? That would make the roster per-account and is a change to the light logic, so it waits for Richard.

No change to the light logic.

## D-058 — 2026-11-16 — Create an account from the sign-in page

Richard tried to sign in before setting a password and asked for a regular sign-up: anyone he has listed chooses any password they like, typed twice, with no link. The sign-in page now has **Sign in** and **Create account** tabs. Create account takes the email, a password (at least 12 characters) and a re-entered password, and works only for an email on the list that has no password yet. Signing in before creating a password now says to choose Create account, instead of "That email or password isn't right."

**Trade-off.** A link proved the email was the person's; this doesn't. Whoever uses a listed email first sets its password. The list still keeps everyone else out, and once a password is set nobody can claim the account again. Reset links (`python -m app.accounts link`) still work for forgotten passwords. Unlisted emails are told the email isn't on the invite list, which reveals whether an address is listed; acceptable for an invite-only demo. Attempts share the sign-in throttle (10 a minute per address and per email) and are logged (`signed_up`, `register_refused`).

**Look.** Both pages moved to a split layout: a fixed-ink brand panel ("Check before you paste." and the three lights) beside the form, which stacks to a slim header on phones. A sliding segmented control switches modes, password fields have show/hide buttons, two checks tick as the password is typed, and the button shows a spinner while it works. Motion is short and respects reduced-motion settings.

No change to the light logic.

## D-059 — 2026-11-16 — Sign in with Google and Apple

Richard asked for Google and Apple sign-in buttons, like a normal sign-in page. They sit above the email form as **Continue with Google** and **Continue with Apple**, and appear only when that provider's credentials are set as Fly secrets.

**The invite list still decides.** The provider only proves which email someone owns. A verified email on the list is signed in to that account (its first such sign-in activates it); any other email is turned away with the same message as Create account. An account activated this way can't later be claimed with a password from Create account; a password still comes from a reset link.

**How.** Server-side OpenID Connect authorization-code flow (`app/social.py`). A random `state` and `nonce` go to the provider and into a 10-minute HttpOnly, Secure cookie (SameSite=None, because Apple returns by cross-site form POST). On return the server checks `state`, exchanges the code over HTTPS, and accepts the ID token only if it is signed by the provider's published keys, issued for this app, unexpired, carries our `nonce`, and has a verified email. Apple's client secret is a five-minute ES256 token signed with Richard's Apple key. Nothing from the provider is stored but the sign-in event (`signed_in_google`, `apple_refused`, and so on).

**New dependency (approved by Richard): `pyjwt[crypto]`**, which brings in `cryptography`. It checks the providers' signatures and signs Apple's client secret. Hand-rolling either would be riskier. Apple's form is parsed with the standard library, so no form-parsing package is added.

**Branding exception.** CLAUDE.md forbids other companies' names and logos in the UI so the demo never imitates a product. Sign-in buttons are the standard exception: they name the provider the visitor is choosing, follow Google's and Apple's button guidelines, and imitate nothing. The rule stands everywhere else.

**Costs and steps for Richard.** Google is free; Apple needs the Apple Developer Program ($99 a year). Setup steps are in `docs/deploy.md`. Apple's "Hide My Email" relay addresses won't match the list, so invitees should share their email.

No change to the light logic.

## D-060 — 2026-11-16 — A privacy page, so Google sign-in can leave Testing

Google keeps a new sign-in app in "Testing" (only listed test users, at most 100) until its consent screen names a homepage and a privacy policy. Richard asked for the page. `/privacy` (open without signing in, online only, linked from the sign-in and sign-up pages) says in plain words what the online version keeps: the account (email, name, role, scrypt password hash), sign-in events with IP addresses, the 14-day cookie, what people type in their private workspace, and the hash-only privilege log. It says Google shares only a verified email, that Fly.io hosts the data, that text goes to the configured AI provider, and that people should use made-up content. Deletion is on request to the person who invited them; there is no self-serve delete yet. `TODO(legal)`: Richard to review the wording before inviting anyone outside his circle.

No change to the light logic.

## D-061 — 2026-11-16 — New accounts say who they are on a welcome screen

Richard: people shouldn't be made an attorney or an employee when they're invited; the first screen after signing up should ask what they are. Now `python -m app.accounts add <email> "<Name>"` takes no role. After the first sign-in (password, link or Google), every page sends the person to `/welcome` and every API call answers 403 until they choose one of: in-house attorney, outside counsel, legal staff (not an attorney), employee outside the legal team, or not with an organization. They can also give their organization (optional) and correct their name. Only the two attorney answers give the attorney role; the rest are employees, the least-privileged role. It is answered once: changing it afterwards is Richard's `role` or `profile-reset` command, and every answer is logged (`profile_set_<kind>`). Existing accounts see the screen at their next visit.

Self-declaring is safe enough here because each online account is its own sandbox (D-057): an attorney answer grants nothing outside the person's own workspace. `TODO(legal)`: should legal staff count as within the privileged circle for any purpose (Kovel-style agents of counsel)? Today they are employees.

No change to the light logic.

## D-062 — 2026-11-16 — A browser extension puts the light on other AI sites

Richard asked to build the browser extension, tested first on ChatGPT and Claude, with "block with a lawyer override" and sign-in required.

**What it does.** `extension/` is a Chrome (Manifest V3) extension in plain JavaScript, no build step. On chatgpt.com and claude.ai it shows the three-lamp light beside the site's Send button, checks while typing and on paste (live pass), and holds every send (Enter, the Send button, or a form submit) until the server's send-time verdict comes back. Green goes. Yellow goes with a redaction or a reason from the usual list; an employee's reason is queued for review afterwards, as in the app. **Red is blocked unless a lawyer overrides it:** an attorney may override in their own name with a reason and a matter (`extension_attorney_override_sent`), and an employee may **Ask a lawyer**, which files an `external` review; once an attorney on the team approves it under a matter, that exact message may be sent once (`extension_approved_sent`). In the app itself Red stays a hard block: the override exists only where Privileged can't move the message to a protected destination for you. If the check can't run, the card says so and treats it as Review needed (never Green). Each site conversation is its own Privileged chat ("On chatgpt.com"), so taint follows it (TT-01); only the person's own messages are recorded, not the site's replies.

**Sign-in required.** Online, the web app makes a one-time code (`/extension`, 10 minutes, stored as a SHA-256 fingerprint, throttled like sign-in); the extension trades it for its own account sign-in token and sends it as a bearer token. The token lives in the extension's storage, never in the AI site's page. Locally (no accounts) it connects without a code. Not connected, sends on a supported site are held with a "Sign in to Privileged to send" card and the light says "Not connected" (never fail open). It is still a guardrail for people acting in good faith, not data-loss prevention: switching the extension off gets around it. If a site changes its page, the extension falls back to any visible message box and Send button.

**How each site is judged.** Each site maps to an existing destination profile, chosen in the extension's popup; both default to **Simulated consumer chatbot** (exposed), because a personal account's terms are the *Heppner* fact pattern. An enterprise account should be mapped to the enterprise profile by the legal team. `TODO(legal)`: decide each provider's tier from its current terms (the provider-terms registry idea).

**Naming exception.** CLAUDE.md keeps other companies' names and logos out of the UI so the demo never imitates a product. The extension names only the two sites' addresses (chatgpt.com, claude.ai), where it runs; it uses no logos and imitates nothing.

**Local models online.** Ollama turns away websites it hasn't been told about, which is why the online app couldn't see Richard's models (403 for the site's Origin). The extension relays the web app's two Ollama requests (list models, chat) from its background worker, which Ollama accepts, so with the extension installed the online app finds and uses local models with no `OLLAMA_ORIGINS` setup, and does so automatically unless the visitor switched it off. Only pages on the Privileged server's own addresses can ask, and only for those two requests.

No change to the light logic (the matrix and thresholds are unchanged); the new actions and the extension-only Red override are logged with their own `action_taken` values.

Addendum to D-062 (2026-11-16): **Open in Privileged.** On Yellow and Red the card's first button takes the message to Privileged instead: the extension posts the text to `POST /api/extension/handoff`, which makes a new chat ("From chatgpt.com") and holds the text in server memory for five minutes; the new tab's link carries only a one-time id, never the text. The web app picks it up once (`GET /api/extension/handoff/{id}`, only the chat's owner), sets the Legal matter workspace and puts the text in the composer. Nothing is sent until the person sends it there. The other site's held send is logged as `extension_moved_to_privileged`. **Look:** the light is a small capsule in the composer's button row, or just above the composer when the row has no room; it never covers the message. The card opens above the composer, or below it when there is more room there, and scrolls with its buttons pinned at the bottom when the window is short, so it never covers the message either. Clicking the light on Yellow or Red shows the same choices as a held send (Open in Privileged first), with Close in place of Cancel. The look follows the app (D-032), with its own fonts shipped in `extension/fonts/` (SIL OFL). Version 0.2.2 was checked on signed-in ChatGPT, signed-out ChatGPT (whose chats live at `/uc/…`) and signed-in Claude: Enter and the Send button are both held, and the light sits in each site's button row.

## D-063 — 2026-11-16 — Anyone can set the AI keys and models, not only attorneys

Richard's call: adding an API key or choosing the chat model isn't a privilege decision, so it shouldn't need an attorney. Locally, anyone signed in can add, change or remove the Claude and ChatGPT keys, pick the chat model and set the Ollama address (`/api/settings/ai/...`; the dialog no longer offers "Sign in as" an attorney). This replaces the attorney-only rule in D-029. Online (D-052), the server's keys are still set only on the server, because one person's change would apply to everyone; the dialog says so instead of naming attorneys. Confirming counsel direction and releasing taint stay attorney-only.

## D-064 — 2026-11-18 — Anyone can download the browser extension

**Decision:** The extension is a public download at `/extension/privileged-extension.zip`, linked from the `/extension` page and the sign-in page. Neither the page nor the download needs an account; making a connect code still does, so the extension is only useful to people with an account. The zip is built from `extension/` at request time (cached per manifest version), so it always matches the deployed code. Install is Chrome's Load unpacked (Developer mode), with steps on the page.

**Why:** Richard wants anyone he gives an account to be able to use the light on ChatGPT and Claude without a copy of the repository. The extension's code holds no secrets: the server makes every decision and holds every key.

**Not yet:** one-click install needs a Chrome Web Store listing, which needs Richard's developer account, a privacy policy URL and Google's review. Until then, Load unpacked is the route, and Chrome may show a "developer mode extensions" notice on start-up.
