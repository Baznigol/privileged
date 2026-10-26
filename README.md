# Privileged

A traffic-light gate that sits between a user and an AI assistant. Before content reaches the model, it shows 🟢 **Clear**, 🟡 **Review needed** or 🔴 **Blocked**, with a plain-English reason, when sending it could risk waiving attorney-client privilege or work-product protection.

> **Risk triage only. Not legal advice. Privilege determinations are made by counsel.**

All data in this repository is synthetic. "Bramblewood Networks, Inc." and "Pell & Quarry LLP" are fictional.

## Status

Working end to end: rules detector, Claude detector (used when an API key is set), pure policy engine, session taint, privilege log, and the chat test bench. 40 eval scenarios. Rules-only baseline: see `evals/reports/`.

Not yet: a full-pipeline eval run with the Claude detector (needs an API key), the demo script and recording (M4), and the open `TODO(legal)` / `TODO(verify)` items in `docs/rulebook.md`.

## Layout

- `docs/rulebook.md`: the legal spec (doctrine → rule IDs → signals → lights)
- `docs/decisions.md`: decision log
- `config/`: thresholds, destination profiles, fictional legal team
- `evals/scenarios/`: one YAML file per test scenario
- `app/`, `web/`: the gate and the chat test bench (Milestones 2–3)

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env            # add ANTHROPIC_API_KEY to enable the model; leave blank for offline mode
python -m app.check_api         # confirms the key works (one short fictional sample)
uvicorn app.main:app --reload   # http://localhost:8000
pytest
python -m evals.run_evals --rules-only
```

## Signing in

The app opens as **Tom Becker**, an employee, so you can start straight away. To act as someone else (an attorney, say), open the menu at the bottom left, click their name and enter the shared demo password **`privileged`** (set by `DEMO_PASSWORD` in `.env`). **Sign out** returns you to Tom. This is a demo stand-in for company sign-in (SSO); the server still enforces who may do what. Attorneys can add people (bottom-left menu → **Add person**) and mark them as having left; people added in the app are stored in `config/roster_local.yaml`, which is not committed.

## Local models

If [Ollama](https://ollama.com) is running on this machine, its installed models appear in the destination picker under "On this device". They count as a protected destination, because nothing leaves your computer.

## Try it

Open **Guided tour** in the sidebar: six short steps explain the risk and how the gate decides, with live examples. Then open **Example cases** and press **Try it** on any case to run it in a chat.
