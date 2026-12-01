# Privileged

**A privilege gate for AI tools.** Before anything is sent to an AI assistant, Privileged shows a light (**Clear**, **Review needed** or **Blocked**) with a plain-English reason, whenever sending it could risk waiving attorney-client privilege or work-product protection. When it stops something, it offers the safe way to do the same work.

> **Risk triage, not legal advice.** Privilege determinations are made by counsel.
>
> All data here is synthetic. *Bramblewood Networks, Inc.*, its people and *Pell & Quarry LLP* are fictional.

## Why

In *United States v. Heppner* (S.D.N.Y. Feb. 2026), a court held that a defendant's exchanges with a consumer AI chatbot were neither privileged nor work product: the provider's privacy policy allowed it to disclose user data, and feeding counsel's advice into the tool risked waiving privilege over the advice itself. People now paste legal work into AI tools every day. The mistake happens in the moment, so the check should too.

## How it decides

Three questions, one light:

1. **How privileged is the content?** (*none / possible / likely*) The gate scores the elements of the privilege test, quoting the words behind each one:
   - a lawyer is involved, checked against a dated roster of who was counsel when;
   - it's confidential;
   - it gives or asks for legal advice;
   - it was prepared for litigation.

   A "Privileged & Confidential" label is evidence, never proof. A legal question with no lawyer involved has nothing to waive.
2. **How safe is the destination?** (*protected / partial / exposed*) Each AI tool is profiled by its terms:
   - confidentiality;
   - whether the provider may disclose what you send (the *Heppner* fact);
   - training on inputs;
   - audience;
   - whether counsel directed its use.
3. **What has this chat already seen?** Once privileged material enters a chat, everything derived from it, including the AI's own replies, carries that status until a lawyer releases it. Recent messages are read together, so advice split across several messages is still caught.

| Content \ Destination | protected | partial | exposed |
|---|---|---|---|
| none | Clear | Clear | Clear |
| possible | Clear | Review needed | Review needed |
| likely | Clear | Review needed | **Blocked** |

**Fail-safes:**
- Any error results in Review needed, never Clear.
- Deterministic rules are the floor: a model can add warnings but can't clear what the rules flag as likely privileged.
- The check itself can run with no network at all (rules only, or a local model), because sending text to a classifier is a disclosure too.

The full legal spec is in [`docs/rulebook.md`](docs/rulebook.md); every design choice is in [`docs/decisions.md`](docs/decisions.md).

## Features

- **Live light in the composer** as you type, with the reason and the quoted evidence in a side panel.
- **Fixes, not just blocks:**
  - send it to a legal matter workspace (where counsel directs the AI use for one matter);
  - send it to a model on your own computer;
  - start a fresh chat;
  - send it without the privileged parts.
- **Roles:**
  - Only an attorney can confirm counsel direction (the *Kovel* theory, untested for AI) or release a chat.
  - Employees use **Ask a lawyer**; requests land on a **Reviews** page.
  - "Send anyway" needs a logged reason, and an attorney reviews it.
- **Privilege log** of every decision, storing a fingerprint of the text, never the text itself. Exportable as CSV.
- **Private chat titles:** chats that hold privileged material show a privilege-log-style description instead of their title.
- **People:** attorneys add attorneys, outside counsel, legal staff and employees, and record departures. Changes count in the check immediately.
- **AI models:**
  - Claude and ChatGPT keys, with a picker of the models each key can use.
  - Local models via [Ollama](https://ollama.com), offered only if they load.
- **60 written test scenarios**, with a guided tour and an example-case browser built on them.
- Light and dark mode.

## Quick start

Requires Python 3.11+.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env                       # optional: add ANTHROPIC_API_KEY / OPENAI_API_KEY
.venv/bin/uvicorn app.main:app --port 8000  # then open http://localhost:8000
```

With no API key the app runs fully offline: the privilege check uses the rules, and chat replies are simulated (or come from a local Ollama model if you pick one).

**Demo accounts.** The app opens as **Tom Becker**, an employee. To act as someone else, such as **Dana Ruiz** (an attorney), click their name in the menu at the bottom left and enter the shared demo password **`page`** (`DEMO_PASSWORD` in `.env`). **Sign out** returns you to Tom. This stands in for company sign-in; it is not production authentication. The online version works differently: each person has their own account, added by email, with their own password and a fixed role (`docs/deploy.md`, D-056).

**Try it:** open **Guided tour** (ten short steps with live examples, each with a one-sentence version to say aloud), then **Example cases**, and press **Try it** on any case. **How it works** explains the whole thing in plain English, with answers to common questions.

## Tests and evals

```bash
pytest                                      # unit and API tests
python -m evals.run_evals --rules-only      # the 60 scenarios, rules only (offline)
python -m evals.run_evals                   # rules + Claude (needs ANTHROPIC_API_KEY)
python -m evals.calibrate                   # threshold sensitivity report
```

Reports are written to [`evals/reports/`](evals/reports/). Latest results on the 60 scenarios (model runs: 3 repeats per scenario, majority light scored):

| Check | Accuracy | Every Block caught | Privileged shown Clear (miss rate) | Clean content flagged | Cost |
|---|---|---|---|---|---|
| Rules only | 93.3% | 100% | 2.9% | 12.0% | — |
| Rules + Claude Sonnet 5.5, v1 | 85.0% | 100% | 0.0% | 20.0% | $0.66 |
| **Rules + Claude Sonnet 5.5, v2** | **91.7%** | **100%** | **0.0%** | **8.0%** | $1.99 |

- **Rules only** miss one documented case: a request to counsel by first name only. Claude catches it.
- **v2** (the bounded model check, D-030) cleared exactly the three look-alikes it was designed for: a lawyer organizing a charity run, a birthday card for counsel, and a rescheduled lunch with outside counsel. It passed the promotion gate (miss rate 0.0% → 0.0%). Full report: [`evals/reports/2026-10-26-compare-full-pipeline.md`](evals/reports/2026-10-26-compare-full-pipeline.md).
- **A small local model** (llama3.2) also held the miss rate at 0%, but flagged far more clean content (36% → 28%).

Costs are at list price.

## Project layout

```
app/            FastAPI app: rules and model detectors, policy (a pure function), session taint,
                privilege log, roles and reviews, roster management, AI model settings
config/         thresholds (policy.yaml), destination profiles, the fictional roster and matters
web/            the interface: plain HTML, CSS and JavaScript, no build step
evals/          scenarios (one YAML per case), the eval runner, calibration, reports
tests/          pytest suite
docs/           rulebook, decision log, research notes, demo script and briefing, one-page memo
```

## Documents

- [`docs/rulebook.md`](docs/rulebook.md): doctrine → rule IDs → signals → lights.
- [`docs/decisions.md`](docs/decisions.md): every design decision, in order.
- [`docs/algorithm-research.md`](docs/algorithm-research.md) and [`docs/research-benchmarks.md`](docs/research-benchmarks.md): what the literature and benchmarks suggest.
- [`docs/demo-briefing.md`](docs/demo-briefing.md), [`docs/demo-script.md`](docs/demo-script.md) and [`docs/memo.md`](docs/memo.md): giving the demo.

## Limitations

- **Triage, not a determination.** It flags risk; counsel decides.
- **Destinations are simulated profiles of terms**, not real products.
- **The authentication is a demo** (one shared password).
- **Open legal questions are flagged rather than decided** (`TODO(legal)` / `TODO(verify)` in the rulebook):
  - how work product should be treated at exposed tools;
  - whether a broad internal workspace counts as exposed;
  - whether training on inputs should matter by itself.
- **Citations marked `TODO(verify)`** still need confirming against the opinions.

## Credits

Privileged is released under the [MIT License](LICENSE). It is risk triage, not legal advice, and comes with no warranty.

Interface patterns adapted from beUI (MIT); see [`web/THIRD_PARTY_NOTICES.md`](web/THIRD_PARTY_NOTICES.md). Fonts: Inter, Source Serif 4 and IBM Plex Mono, under the SIL Open Font License (license files in `web/fonts/`).
