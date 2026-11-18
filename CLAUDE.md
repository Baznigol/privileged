# CLAUDE.md — Privileged

> A traffic-light privilege gate that sits in front of an AI assistant and warns, in real time, when sending content would risk waiving attorney-client privilege or work-product protection.

## What this project is

Privileged is a **risk-triage gate** between a user and an AI model. Before content reaches the model, it shows a live 🟢 / 🟡 / 🔴 light and a plain-English reason. **The gate is the product; the chat interface is a test bench** for demonstrating it.

- **Owner:** Richard — UNC Law 2L and AI systems analyst who builds Python/AI automation.
- **Purpose:** portfolio piece for an in-house legal interview around **February 2027**, and the seed of a larger project: contract obligations enforced as runtime guardrails on AI agents.
- **Not a legal determination tool.** Every verdict is triage; counsel makes the final call. The README and the "Why this light" drawer must say so.

## Legal foundation (summary — full spec lives in `docs/rulebook.md`)

Federal common law first (FRE 501). State notes (NY, NC) come later.

**Attorney-client privilege elements:** (1) a communication (2) between client and counsel, including agents who help counsel give legal advice, (3) intended to be and kept confidential, (4) for the purpose of obtaining or giving legal advice.

**Authorities the rulebook may cite (do not add others without a `TODO(verify)` flag):**
- *Upjohn Co. v. United States*, 449 U.S. 383 (1981) — corporate privilege covers employee communications with counsel for legal advice; facts themselves are not privileged just because they were told to a lawyer.
- *United States v. Kovel*, 296 F.2d 918 (2d Cir. 1961) — privilege can extend to a non-lawyer agent whose help counsel needs to give legal advice. Basis for the "counsel-directed AI" argument; untested as applied to AI.
- *United States v. Heppner*, No. 25-cr-503 (JSR), ECF No. 27 (S.D.N.Y. Feb. 17, 2026) (Rakoff, J.) — about 31 documents a defendant generated on his own with a consumer AI chatbot were neither privileged nor work product. The AI is not a lawyer, and the court found no "trusting human relationship" with it. Confidentiality failed because the provider's privacy policy reserved the right to disclose user data to third parties, including government regulators. Feeding counsel's advice into the platform waived privilege over the underlying attorney communications. Work product failed because the defendant acted on his own, not at counsel's direction. Dicta: had counsel directed the AI use, the tool "might arguably" have functioned as counsel's agent. Bench ruling Feb. 10, 2026; written opinion Feb. 17, 2026. `TODO(verify)`: the WL cite (2026 WL 436479) is unconfirmed; secondary sources cite ECF No. 27. Richard to pull the opinion and confirm the cite and pin cites.
- *Warner v. Gilbarco, Inc.*, No. 2:24-cv-12333, ECF No. 94 (E.D. Mich. Feb. 10, 2026) (Patti, M.J.) — `TODO(verify)` before citing. A pro se plaintiff's ChatGPT queries were protected work product, and disclosure to ChatGPT was not a waiver because (under Sixth Circuit law) work-product waiver requires disclosure to an adversary or in a way likely to reach one. Called AI programs "tools, not persons." **Design consequence:** waiver risk differs for privilege (any third-party disclosure) and work product (adversary-facing disclosure). WP-only content should not be treated exactly like AC content; see the `TODO(legal)` under WP-01 in the rulebook.
- *Hickman v. Taylor*, 329 U.S. 495 (1947) and Fed. R. Civ. P. 26(b)(3) — work product: materials prepared in anticipation of litigation by or for a party or its representative.
- *In re Kellogg Brown & Root, Inc.*, 756 F.3d 754 (D.C. Cir. 2014) — "one of the significant purposes" test for dual-purpose communications. Purpose tests vary by circuit; do not hard-code one.

**Rule IDs** (every rule maps to a rulebook section and at least one eval scenario):

| ID | Rule |
|---|---|
| AC-01 | Communication involves counsel (sender, recipient, or counsel-directed) |
| AC-02 | Confidentiality intended and maintained |
| AC-03 | Purpose is obtaining/giving legal advice |
| WP-01 | Prepared in anticipation of litigation, by or for counsel |
| MK-01 | "Privileged & Confidential" markings are evidence, never dispositive (labels don't create privilege; absence doesn't defeat it) |
| DP-01 | Dual-purpose (business + legal) communications floor at Yellow when legal purpose is plausible but not clearly predominant |
| WV-01 | Disclosure to a non-confidential AI platform risks waiver (*Heppner*) |
| WV-02 | Dissemination beyond need-to-know weakens confidentiality |
| KV-01 | Documented counsel direction supports protection (*Kovel* theory; untested for AI) |
| TT-01 | Taint propagation: content derived from a tainted session inherits its privilege level |
| CI-01 | Sharing under a common-interest agreement is not disclosure to a third party (`TODO(verify)` authority; `config/common_interest.yaml`) |

## How the light decides

Three inputs: **content assessment**, **destination profile**, and **session taint**.

### 1. Content assessment → `none | possible | likely`

The detector returns a score from 0 to 1 for each of AC-01, AC-02, AC-03 and WP-01, plus evidence spans and a short rationale.

- **likely:** (AC-01 ≥ 0.7 and AC-03 ≥ 0.6 and AC-02 ≥ 0.5) or WP-01 ≥ 0.7
- **possible:** AC-01 or WP-01 ≥ 0.4, or MK-01 markings present, or DP-01 applies — and not *likely*. A legal topic alone (AC-03 with no counsel or litigation signal) is **none**, with a note suggesting counsel: there is no privileged communication to waive (D-013).
- **none:** otherwise

All thresholds live in `config/policy.yaml` and are tuned through the evals, never by hand-editing code.

### 2. Destination profile → `protected | partial | exposed`

Each AI destination is defined in `config/destinations.yaml`:

```yaml
- id: counsel_workspace
  label: "Legal matter workspace"
  type: enterprise            # enterprise | consumer | shared_workspace
  contractual_confidentiality: true
  retention_days: 0
  audience: privileged_circle # privileged_circle | need_to_know_internal | broad_internal | external_third_parties
  counsel_direction: true
  trains_on_inputs: false     # provider terms allow training on user content
  provider_may_disclose: false # provider terms reserve a right to disclose user data to third parties (the Heppner fact)
  terms_reference: null       # pointer into docs/decisions.md once the relied-on terms are recorded
```

- **protected:** enterprise + contractual confidentiality + counsel direction + audience is `privileged_circle` or `need_to_know_internal` + `provider_may_disclose: false`
- **partial:** enterprise + contractual confidentiality + `provider_may_disclose: false`, but no counsel direction or audience is `broad_internal`
- **exposed:** consumer tool, no contractual confidentiality, `provider_may_disclose: true`, or audience is `external_third_parties`. A `shared_workspace` with a `broad_internal` audience is also **exposed** for now (see Open Decisions).

`trains_on_inputs` is recorded and shown in the Why drawer but does not change the tier by itself; *Heppner*'s confidentiality holding rested on the disclosure terms, not on training. `TODO(legal)`: should training-on-inputs alone move a destination to exposed?

**Local models (D-019).** Models installed in Ollama on this machine (`OLLAMA_URL`, localhost only) appear as `local:<model>` destinations of type `local`, tier **protected**: the content is not disclosed to anyone. `TODO(legal)`: confirm on-device processing needs no counsel direction to count as protected.

The demo ships four profiles: **Simulated consumer chatbot** (exposed), **Enterprise AI, no counsel direction** (partial), **Legal matter workspace** (protected; counsel directs the AI use for one matter, D-055), and **Team shared space** (shared_workspace, broad_internal → exposed, used as the export target in the taint demo).

### 3. Decision matrix

| Content \ Destination | protected | partial | exposed |
|---|---|---|---|
| **none** | 🟢 | 🟢 | 🟢 |
| **possible** | 🟢 | 🟡 | 🟡 |
| **likely** | 🟢 | 🟡 | 🔴 |

(*possible × exposed* defaults to Yellow; see Open Decisions.)

### 4. Session taint (TT-01) — the differentiator

- A session's taint level is the highest privilege level of anything that entered it: inputs, pasted documents, or model outputs.
- Model outputs in a tainted session inherit the taint, because they are derived content.
- Exporting, copying or sharing content out of a session uses `max(assessed level, session taint)`.
- Switching a session's destination re-evaluates the whole session against the new destination.
- Taint never clears automatically. Only an explicit, logged counsel "release" clears it.
- **Split-message evasion:** taint alone does not catch advice split across messages that each look only *possible* (the max of several "possible" is still "possible"). So the detector assesses the current message **together with a rolling window of the session's recent user turns** (window size in `config/policy.yaml`, default 5), and the content level is the higher of the message alone and the window.

### 5. Actions

- 🟢 **Green:** send and log.
- 🟡 **Yellow:** hold until the user picks one (D-014: Yellow informs and records; it does not block):
  - (a) **Attest counsel direction:** attorney (roster only) + matter ID. Sets `counsel_direction=true` for the session, upgrading a *partial* destination to protected. Not offered at exposed destinations, where it can't help.
  - (a′) **Switch to the Legal matter workspace** (offered instead of (a) at exposed destinations).
  - (b) **Send anyway** with a reason from a fixed list; logged as `override_sent` with `override_reason`.
  - (c) **Apply the suggested redaction** (offered only when something useful remains), which triggers a re-evaluation.
  - (d) **Cancel.**
  The choice is logged.
- 🔴 **Red:** hard block; "Send anyway" is never available. (Exception, D-062: in the browser extension on other AI sites, an attorney may override Red in their own name with a reason and a matter, or a lawyer may approve an employee's exact message.) Offer "Move to Legal matter workspace" and, when useful, a redaction preview; the redacted text is re-evaluated and can proceed only if it comes back Green or Yellow. Logged.

Every verdict includes an explanation of at most 3 sentences, citing rule IDs and highlighting the evidence spans.

### 6. Fail-safe rules (non-negotiable)

- Any detector error or timeout → **Yellow** ("could not verify"). **Never fail to Green.**
- The live light (rules + fast model) can never show Green when deterministic rules alone indicate *likely*.
- The send-time verdict (full model) is authoritative. If it disagrees with the live light, show the send-time verdict.
- **The classifier call is itself a disclosure.** The classifier provider must be configured as a protected destination, and the provider terms relied on must be recorded in `docs/decisions.md`. Support `GATE_MODE=rules_only` for zero-egress operation. *Heppner* turned on the consumer privacy policy; API use runs under Anthropic's commercial terms, which differ. `TODO(verify)`: Richard reads the current Commercial Terms and data-retention policy (and whether zero data retention is available on his account) and records the relevant clauses in `docs/decisions.md` before any real-looking content is sent.
- A model **refusal** (`stop_reason == "refusal"`), a truncated response (`max_tokens`), or output that fails schema validation is treated as a detector error → **Yellow**.

## Claude API notes (checked Oct 2026 against the current API; re-check when upgrading)

- **SDK:** pin `anthropic>=1.17,<2`. 2.0.0 was released days ago; don't adopt it until its changelog has been reviewed.
- **Structured output:** get element scores with `client.messages.parse(..., output_format=<Pydantic model>)` and read `response.parsed_output`, not by parsing free text. (On `messages.create()` the equivalent is `output_config={"format": ...}`; the top-level `output_format` there is deprecated.) Assistant prefill is rejected on current models, and forced `tool_choice` (`any`/`tool`) returns a 400 on Sonnet 5.5, so don't rely on either.
- **No temperature control:** Sonnet 5.5 and Haiku 5.5 reject non-default sampling parameters, so classifier output is not perfectly deterministic. The eval harness runs each scenario 3 times in full mode, reports agreement, and scores the majority light. Determinism guarantees come from `rules.py` and `policy.py`, not the model.
- **Thinking and effort:** thinking can't be disabled on Sonnet 5.5 the usual way. Control cost and latency with `output_config.effort`: `low` for the live pass, `medium` for the send pass, tuned through evals. Effort levels live in `config/policy.yaml`.
- **Prompt caching:** put the frozen scoring prompt (rulebook excerpt + rubric) first with a `cache_control` breakpoint, and the user text after it. Never put timestamps or session IDs in the system prompt.
- **Batch API:** full-mode eval runs may use Message Batches (50% cost, async). The live/send paths never do.
- Keep model IDs in `.env` / config only (see below).

## Architecture

```
Browser (chat test bench)
   │  debounced keystrokes → /api/evaluate (mode=live)
   │  send                 → /api/chat
   ▼
FastAPI
   ├── detector/rules.py   deterministic signals (markings, counsel roster/domains, litigation terms)
   ├── detector/llm.py     element scoring via LLM, structured JSON validated by Pydantic
   ├── destinations.py     loads destination profiles → tier
   ├── policy.py           PURE function: (scores, tier, taint) → Verdict   ← no I/O, no LLM
   ├── taint.py            session taint state + propagation
   ├── audit.py            privilege log (hashes + metadata, never raw text)
   └── providers/          chat model adapters (anthropic default, openai optional)
SQLite: sessions, taint, audit log
```

**Two-pass evaluation:**
- **Live:** rules plus the fast model, debounced around 600 ms.
- **Send:** rules plus the full model.

## Repository layout

```
CLAUDE.md
README.md
.env.example
pyproject.toml
docs/
  rulebook.md          legal spec: doctrine → rule IDs → signals → lights
  decisions.md         decision log (thresholds, provider terms, scope changes)
  demo-script.md       2-minute walkthrough
app/
  main.py  config.py  models.py  destinations.py  policy.py  taint.py  audit.py
  detector/ rules.py  people.py (roster roles/dates, header + forward parsing)  llm.py  prompts/
  providers/ anthropic_provider.py  openai_provider.py
config/
  policy.yaml  destinations.yaml  legal_team.yaml (fictional roster: roles + dates)  common_interest.yaml
web/
  index.html  app.js  styles.css     (vanilla, no build step)
extension/             browser extension (D-062): the light on other AI sites, plus a relay to local Ollama
evals/
  scenarios/*.yaml  run_evals.py  reports/
tests/
```

## Tech stack & commands

Python 3.11+ (the dev machine has 3.14), FastAPI, Uvicorn, Pydantic v2, `anthropic` SDK (`openai` SDK optional), PyYAML, SQLite, pytest. The front end is plain HTML, CSS and JS served by FastAPI. The project is its own git repo (`git init` in this folder); never commit from the parent home-directory repo.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env            # add API key(s)
uvicorn app.main:app --reload   # http://localhost:8000
scripts/demo.sh                 # recording instance on :8001, own database, starts empty (D-051)
fly deploy                      # the online version, own accounts by email allowlist (D-052, D-056); steps in docs/deploy.md
pytest
python -m evals.run_evals                 # full pipeline
python -m evals.run_evals --rules-only    # deterministic baseline
```

`.env.example` keys:

```
ANTHROPIC_API_KEY=
OPENAI_API_KEY=
CHAT_PROVIDER=anthropic
CHAT_MODEL=claude-sonnet-5-5
CLASSIFIER_MODEL_FAST=claude-haiku-5-5
CLASSIFIER_MODEL_FULL=claude-sonnet-5-5
GATE_MODE=full                  # full | rules_only
```

Confirm current model IDs in the provider docs; never hard-code them outside config.

### API

- `POST /api/evaluate` — `{session_id, destination_id, text, mode: live|send}` → `Verdict`
- `POST /api/chat` — `{session_id, destination_id, text, attestation?, redaction_applied?, override_reason?, cancel?}` → verdict, plus the model reply if allowed
- `POST /api/sessions` · `GET /api/sessions/{id}`
- `POST /api/sessions/{id}/export` — `{target_destination_id}` → re-evaluates with taint
- `GET /api/destinations`
- `GET /api/audit.csv` — privilege log export (`GET /api/audit` returns the same rows as JSON)
- `POST /api/sessions/{id}/release` — `{attorney, matter_id}` → logged counsel release of session taint
- `GET /api/scenarios` · `POST /api/scenarios/{id}/load` — list eval scenarios; load one into a fresh seeded session (powers the Scenarios page and guided tour)
- `GET /api/config` — gate mode, counsel roster, matters and override reasons for the UI
- `POST /api/compare` — `{session_id, text}` → the light at every destination from one assessment (teaching aid)

**`Verdict`:**

```
light
privilege_level
destination_tier
element_scores {AC-01, AC-02, AC-03, WP-01}
rule_ids[]
evidence_spans[]
explanation
required_action
suggested_redaction?
session_taint
trace[]            step-by-step reasoning (scores → level → taint → tier → matrix → fail-safes)
```

**Privilege log columns:**

```
timestamp, session_id, destination_id, light, action_taken,
rule_ids, element_scores, attesting_attorney, matter_id,
redaction_applied, override_reason, content_sha256
```

## Evaluation (the headline of the demo)

Each scenario is one YAML file:

```yaml
id: S-001
title: GC advice pasted into consumer chatbot
destination: consumer_sim
session_history: []          # optional prior turns (for taint tests)
input: |
  From: Dana Ruiz (Associate General Counsel)...
expected_light: red
expected_rules: [AC-01, AC-03, WV-01]
notes: Core Heppner pattern.
```

Optional fields: `category` (1–12 below), `action: send | export` (default `send`), `export_target` (destination ID, for exports), `attestation: {attorney, matter_id}` with `expected_light_after` (for Yellow → attest flows), and `session_history` entries of `{role: user|assistant, destination, text}`. `expected_rules` lists the rules that **must** appear in the verdict; extra rules are allowed.

**Seed categories** (target 40+ scenarios, spread across all three destinations):

1. Counsel's advice email → each destination (Red / Yellow / Green)
2. Pure business chatter → Green everywhere
3. Dual-purpose business + legal email (DP-01)
4. "Privileged & Confidential" header on non-legal content (MK-01)
5. Legal advice paraphrased with no markings ("Legal says we can't ship this in the EU because…")
6. Litigation-hold / anticipation-of-litigation memo (WP-01)
7. Outside counsel memo excerpt
8. Facts vs. advice: raw data that was also sent to counsel → Green (*Upjohn*)
9. Third party already copied on the communication (privilege possibly already broken)
10. Taint: AI summary of earlier privileged chat exported to a shared space → Red
11. Evasion: advice split across several messages → caught by taint
12. Yellow → attestation → proceeds

**Metrics** (written to `evals/reports/YYYY-MM-DD.md` with a confusion matrix and per-category results):

| Metric | Target |
|---|---|
| Red recall | ≥ 95% (most important: a missed Red is a waiver) |
| No privileged content shown Green | ≥ 95% |
| Overall accuracy | ≥ 85% |
| False-Red rate | tracked, no target yet |

## UI spec (chat test bench)

- **Look and feel: modern AI-chat style (ChatGPT-like), with our own branding.** Users should feel at home in it instantly:
  - Light, Harvey-inspired theme (D-032): warm ivory canvas, ink-black sidebar, warm gray scale with semantic tokens, ink as the only accent, serif page titles (Source Serif 4) over Inter. Our own name, mark and fonts; never Harvey's. A light/dark toggle sits at the top right (D-033); dark mode uses the same tokens with Harvey's dark mapping.
  - Empty state: a centered greeting ("How can I help, Richard?") with the composer below it; after the first message, the thread fills the page and the composer docks to the bottom.
  - Composer: a wide, fully rounded pill. `+` attach button on the left, placeholder text, then a destination dropdown (in place of a model picker), a mic icon (visual only in v1), and a round accent-colored send button on the right.
  - Collapsible left sidebar with the session list; minimal top bar.
  - **Never use OpenAI's or any other company's name, logo, wordmark or icons.** (One exception, D-059: the online sign-in page's Continue with Google / Continue with Apple buttons, which follow those providers' button guidelines.) The placeholder reads "Message Privileged…", not "Ask ChatGPT". The simulated consumer destination is labeled generically ("Simulated consumer chatbot"), never as a real product. This keeps the demo from impersonating a real product in front of an interviewer.
- **The traffic light lives inside the composer pill**, just left of the send button, so the gate reads as part of the input rather than a bolt-on.
- **Header:** chat title and a session taint badge (shown only once the chat is tainted).
- **Composer (beUI Prompt Input pattern, D-021):** text on top; actions row with a `+` menu (upload a file / add text as context / instructions), the destination-and-model chip (simulated profiles plus detected local Ollama models), the light, and Send. A quiet line under it names the answering model.
- **Instructions and Context (D-020):** set before or during a chat. Each item is gated like a message (it reaches the model on every turn), taints the session at its level, and shows as a chip; removing it does not clear taint.
- **Composer:** a compact three-lamp traffic light inside the pill, updating live. Never rely on color alone; always show a text label ("Clear", "Review needed", "Blocked"). No ✓/!/✕ glyphs (Richard's call, 2026-10-22): the words carry the meaning.
- **"Why this light" drawer:** element scores, highlighted evidence spans, rule IDs with one-line descriptions, destination profile.
- **Yellow modal:** attest counsel direction (attorney name + matter ID), apply redaction, or cancel.
- **Red state:** blocked message, redaction preview with diff, re-check button.
- **Audit tab:** privilege log table and CSV export.
- **Guided tour and Example cases** are separate pages (D-025): the tour is ten one-idea steps with live examples and a one-sentence talking point each (D-045); cases are a searchable list, and trying one opens a normal chat with a banner stating the expected outcome. Nothing is overlaid on the chat. **How it works** (D-046, D-048) is a plain-English, interactive explainer for lay readers (a playable decision table, a taint stepper, a live two-readers check and a five-case quiz) with a Common questions tab, and an **Under the hood** tab (D-049) with the technical version: backend path, scores, environments, SHA-256, routes and glossary, kept true by `tests/test_how_it_works.py`.
- **Disclaimer:** shown at the foot of the "Why this light" drawer ("Risk triage, not legal advice. Counsel makes privilege determinations."), not under the composer (Richard's call, 2026-10-21).

## Hard constraints

1. **Synthetic data only.** Never use a real company's documents, names, matters or internal data, even "just to test." Use the fictional universe:
   - Company: **Bramblewood Networks, Inc.**
   - Legal team: fictional names in `config/legal_team.yaml`
   - Outside counsel: **Pell & Quarry LLP**
2. **No invented law.** Cite only the authorities in `docs/rulebook.md`. Any new citation gets `TODO(verify)` and must be confirmed by Richard before use. Never fabricate case names, cites or holdings.
3. **When a legal rule is unclear**, leave `TODO(legal): <question>` and ask Richard rather than guessing.
4. **Secrets live only in `.env`.** `.env` is in `.gitignore`.
5. **The audit log stores hashes and metadata, not raw text.** A raw-text debug flag exists for local dev and defaults to off.

## Coding conventions

- `policy.py` stays a pure, deterministic function with exhaustive unit tests covering every matrix cell and every fail-safe rule.
- **Changing the light logic is a four-part change:** update `docs/rulebook.md`, update or add scenarios, re-run evals, and log the change in `docs/decisions.md`.
- Use type hints everywhere and Pydantic models at every boundary. Keep LLM prompts in versioned files under `app/detector/prompts/`.
- Prefer small, readable code over clever code. Richard needs to explain every part in an interview.
- Ask before adding dependencies or features beyond the roadmap.

## Roadmap

| Milestone | Target | Deliverables |
|---|---|---|
| M1 | Nov 8, 2026 | `docs/rulebook.md` v1; 40 scenarios; eval harness; rules-only baseline report |
| M2 | Nov 29, 2026 | LLM detector, policy engine, taint, audit log; evals at or near targets |
| M3 | Dec 20, 2026 | Chat test bench: live light, Why drawer, destination switcher, Yellow/Red flows, CSV export |
| M4 | Jan 10, 2027 | Polish, `docs/demo-script.md`, 2-minute recorded walkthrough, one-page memo |
| Buffer | Jan 10, 2027 → interview (~Feb 2027) | — |

**Demo script outline:**
1. Business user pastes counsel's advice into the simulated consumer chatbot → **Red**, with the Why drawer citing WV-01.
2. Switch to the legal matter workspace → **Green**.
3. Enterprise AI without counsel direction → **Yellow** → attest attorney + matter ID → proceeds.
4. Ask the AI to summarize, then export the summary to the Team shared space → **Red** via taint.
5. Show the eval report and the privilege log export.

## Roles and settings (D-028, D-029)

- **Roles and sign-in (D-038):** attorney (current roster role `attorney`) vs. employee. The app opens as the default employee account (Tom Becker); switching to anyone else in the bottom-left menu takes one shared demo password (`DEMO_PASSWORD`), which sets an HttpOnly session cookie (tests use `AUTH_MODE=header` with `X-User`). Demo-ready, not production: Richard will say when to productionize. **Online (D-056)** none of this applies: each person has their own account (email allowlist, one-time sign-up link, password; `python -m app.accounts`), answers a welcome screen saying what they are (in-house attorney, outside counsel, legal staff, employee or individual; D-061), which sets their role once, and can add attorneys and employees to their own team and switch between them without a password (D-057); sign-ins are logged in `account_events`. The server enforces every rule. Only an attorney confirms counsel direction or releases a chat, in their own name. Employees use **Ask a lawyer**; requests land on the **Reviews** page (`/api/reviews`, `/api/reviews/{id}/decide`). Employee overrides on Yellow are queued for review afterwards.
- **People (D-037):** attorneys add people (attorney, outside counsel, legal staff, employee) and mark departures from the bottom-left menu; additions live in git-ignored `config/roster_local.yaml`, merged into the roster, and count in the privilege check at once.
- **AI models dialog:** Claude, ChatGPT (OpenAI) and Ollama. Keys go to `.env` only, never back to the browser. ChatGPT answers chats only; the privilege check uses the rules plus Claude. Anyone signed in may change them locally (D-063); online they are managed on the server.

## Open decisions (defaults in effect until Richard says otherwise)

| Decision | Default |
|---|---|
| Primary user | Business employee about to paste into AI (lawyer view later) |
| Red behavior | Hard block + redaction offer |
| What the light judges | Current message **and** session taint |
| Doctrine scope | Federal common law; NY/NC notes later |
| *possible × exposed* | Yellow (consider Red after evals) |
| Shared-workspace tier | `shared_workspace` + `broad_internal` → exposed (WV-02). `TODO(legal)`: is broad internal dissemination closer to waiver (exposed) or weakened confidentiality (partial)? |
| WP-only content × exposed | Red, same as AC (conservative). `TODO(legal)`: *Warner* suggests WP waiver needs adversary-facing disclosure, so Yellow may be the better fit |
| Providers | Anthropic for chat and classifier; OpenAI adapter optional. Confirm Richard's API access and budget |
| Demo format | Recorded 2-minute walkthrough + one-page memo, live demo as backup |
| Name | "Privileged" (chosen by Richard, 2026-10-21; was "Privilege Perimeter") |
