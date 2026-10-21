# Privilege Perimeter

A traffic-light gate that sits between a user and an AI assistant. Before content reaches the model, it shows 🟢 **Clear**, 🟡 **Review needed** or 🔴 **Blocked**, with a plain-English reason, when sending it could risk waiving attorney-client privilege or work-product protection.

> **Risk triage only. Not legal advice. Privilege determinations are made by counsel.**

All data in this repository is synthetic. "Bramblewood Networks, Inc." and "Pell & Quarry LLP" are fictional.

## Status

Milestone 1 (in progress): legal rulebook, eval scenarios, eval harness, rules-only baseline.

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
cp .env.example .env
pytest
```
