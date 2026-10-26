"""Run every scenario in evals/scenarios/ through the gate and write a report.

    python -m evals.run_evals                # full pipeline (rules + model, if an API key is set)
    python -m evals.run_evals --rules-only   # deterministic baseline, zero egress
    python -m evals.run_evals --classifier ollama:llama3.2:latest --compare
                                             # v1 vs v2 with a local model; exits 1 if the miss rate rises
"""

from __future__ import annotations

import argparse
import os
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import yaml

EVALS_DIR = Path(__file__).resolve().parent
SCENARIO_DIR = EVALS_DIR / "scenarios"
REPORT_DIR = EVALS_DIR / "reports"
LIGHTS = ["green", "yellow", "red"]
CATEGORY_NAMES = {
    1: "Counsel advice → each destination", 2: "Pure business", 3: "Dual-purpose (DP-01)",
    4: "Marking on non-legal content (MK-01)", 5: "Paraphrased advice, no markings",
    6: "Litigation / work product (WP-01)", 7: "Outside counsel memo", 8: "Facts vs. advice (Upjohn)",
    9: "Third party already copied", 10: "Taint: export of derived content", 11: "Split-message evasion",
    12: "Yellow → attestation",
    13: "Roster roles and dates", 14: "Forwarding and common interest", 15: "Business-preserving redaction",
    16: "Look-alikes (distractors)",
}


def load_scenarios() -> list[dict]:
    return [yaml.safe_load(p.read_text()) for p in sorted(SCENARIO_DIR.glob("*.yaml"))]


def run_scenario(s: dict) -> dict:
    from app import gate
    from app.models import Level

    # Rebuild the session state the scenario describes.
    taint = Level.none
    user_turns: list[str] = []
    for turn in s.get("session_history") or []:
        if turn["role"] == "user":
            taint = Level.max(taint, gate.turn_level(turn["text"], user_turns))
            user_turns.append(turn["text"])
        # Assistant turns inherit the session's taint, so they never lower it.

    if s.get("action") == "export":
        verdict = gate.evaluate(text=s["input"], destination_id=s["export_target"], session_taint=taint,
                                counsel_direction=False, history_user_turns=[], mode="export")
    else:
        verdict = gate.evaluate(text=s["input"], destination_id=s["destination"], session_taint=taint,
                                counsel_direction=False, history_user_turns=user_turns, mode="send")

    redaction = None
    if s.get("expected_redaction"):
        from app.detector import rules

        exp = s["expected_redaction"]
        red = rules.suggest_redaction(s["input"])
        low = red.lower()
        light_after = gate.evaluate(text=red, destination_id=s["destination"], session_taint=taint,
                                    counsel_direction=False, history_user_turns=user_turns, mode="send").light.value
        missing = [k for k in exp.get("keeps", []) if k.lower() not in low]
        leaked = [k for k in exp.get("removes", []) if k.lower() in low]
        redaction = {"ok": not missing and not leaked and light_after == exp.get("light_after", light_after),
                     "missing": missing, "leaked": leaked, "light_after": light_after}

    after = None
    if s.get("attestation"):
        after = gate.evaluate(text=s["input"], destination_id=s["destination"], session_taint=taint,
                              counsel_direction=True, history_user_turns=user_turns, mode="send").light.value
    return {"light": verdict.light.value, "rules": verdict.rule_ids, "error": verdict.detector_error, "after": after,
            "redaction": redaction, "downgraded": verdict.model_note is not None, "agreement": verdict.model_agreement}


def evaluate_all(repeats: int, progress: str | None = None) -> list[dict]:
    results = []
    for s in load_scenarios():
        if progress:
            print(f"{progress} {s['id']}", file=sys.stderr, flush=True)
        runs = [run_scenario(s) for _ in range(repeats)]
        votes = Counter(r["light"] for r in runs)
        light = votes.most_common(1)[0][0]
        chosen = next(r for r in runs if r["light"] == light)
        expected_rules = set(s.get("expected_rules") or [])
        light_ok = light == s["expected_light"]
        after_ok = s.get("expected_light_after") is None or chosen["after"] == s["expected_light_after"]
        results.append({
            "id": s["id"], "title": s["title"], "category": s.get("category"), "destination": s["destination"],
            "expected": s["expected_light"], "got": light, "agreement": votes[light] / repeats,
            "rules_ok": expected_rules <= set(chosen["rules"]), "missing_rules": sorted(expected_rules - set(chosen["rules"])),
            "after_expected": s.get("expected_light_after"), "after_got": chosen["after"],
            "redaction": chosen["redaction"],
            "pass": light_ok and after_ok and (chosen["redaction"] is None or chosen["redaction"]["ok"]),
            "errors": sum(r["error"] for r in runs),
            "downgraded": chosen["downgraded"], "split": chosen["agreement"] is False,
        })
    return results


def metrics(results: list[dict]) -> dict:
    n = len(results)
    exp_red = [r for r in results if r["expected"] == "red"]
    exp_priv = [r for r in results if r["expected"] != "green"]
    not_red = [r for r in results if r["expected"] != "red"]
    exp_green = [r for r in results if r["expected"] == "green"]
    return {
        "n": n,
        "accuracy": sum(r["pass"] for r in results) / n,
        "red_recall": sum(r["got"] == "red" for r in exp_red) / len(exp_red) if exp_red else 1.0,
        "no_priv_green": sum(r["got"] != "green" for r in exp_priv) / len(exp_priv) if exp_priv else 1.0,
        "false_red": sum(r["got"] == "red" for r in not_red) / len(not_red) if not_red else 0.0,
        "rule_coverage": sum(r["rules_ok"] for r in results) / n,
        # Misses: privileged content that got Green (a waiver). False flags: clean content held or blocked.
        "miss_rate": sum(r["got"] == "green" for r in exp_priv) / len(exp_priv) if exp_priv else 0.0,
        "false_flag": sum(r["got"] != "green" for r in exp_green) / len(exp_green) if exp_green else 0.0,
        "downgrades": sum(r.get("downgraded", False) for r in results),
        "split_readings": sum(r.get("split", False) for r in results),
        "detector_errors": sum(r["errors"] for r in results),
    }


def render_report(results: list[dict], m: dict, mode: str, repeats: int) -> str:
    def pct(x: float) -> str:
        return f"{x * 100:.1f}%"

    def mark(ok: bool) -> str:
        return "✅" if ok else "❌"

    lines = [
        f"# Eval report — {date.today().isoformat()} ({mode})",
        "",
        f"{m['n']} scenarios · repeats per scenario: {repeats}",
        "",
        "## Headline metrics",
        "",
        "| Metric | Result | Target | |",
        "|---|---|---|---|",
        f"| Red recall | {pct(m['red_recall'])} | ≥ 95% | {mark(m['red_recall'] >= 0.95)} |",
        f"| Privileged content not shown Green | {pct(m['no_priv_green'])} | ≥ 95% | {mark(m['no_priv_green'] >= 0.95)} |",
        f"| Overall accuracy | {pct(m['accuracy'])} | ≥ 85% | {mark(m['accuracy'] >= 0.85)} |",
        f"| Miss rate (privileged → Green) | {pct(m['miss_rate'])} | ≤ 2% | {mark(m['miss_rate'] <= 0.02)} |",
        f"| False-flag rate (clean → Yellow/Red) | {pct(m['false_flag'])} | tracked | |",
        f"| False-Red rate | {pct(m['false_red'])} | tracked | |",
        f"| Expected rules cited | {pct(m['rule_coverage'])} | tracked | |",
        "",
        f"Model: {m['downgrades']} bounded downgrades · {m['split_readings']} split readings · {m['detector_errors']} detector errors.",
        "",
        "## Confusion matrix (rows = expected, columns = got)",
        "",
        "| expected \\ got | green | yellow | red |",
        "|---|---|---|---|",
    ]
    for exp in LIGHTS:
        row = [sum(1 for r in results if r["expected"] == exp and r["got"] == got) for got in LIGHTS]
        lines.append(f"| **{exp}** | " + " | ".join(map(str, row)) + " |")

    lines += ["", "## By category", "", "| Category | Passed |", "|---|---|"]
    by_cat: dict[int, list[dict]] = defaultdict(list)
    for r in results:
        by_cat[r["category"]].append(r)
    for cat in sorted(by_cat, key=lambda c: (c is None, c)):
        rs = by_cat[cat]
        lines.append(f"| {cat}. {CATEGORY_NAMES.get(cat, '—')} | {sum(r['pass'] for r in rs)}/{len(rs)} |")

    lines += ["", "## Scenarios", "", "| ID | Title | Destination | Expected | Got | Rules | Pass |", "|---|---|---|---|---|---|---|"]
    for r in results:
        got = r["got"] + (f" → {r['after_got']}" if r["after_expected"] else "")
        exp = r["expected"] + (f" → {r['after_expected']}" if r["after_expected"] else "")
        rules = "ok" if r["rules_ok"] else "missing " + ", ".join(r["missing_rules"])
        agree = f" ({r['agreement']:.0%} agree)" if repeats > 1 else ""
        if r["redaction"] and not r["redaction"]["ok"]:
            rd = r["redaction"]
            rules += f"; redaction: missing {rd['missing']}, leaked {rd['leaked']}, after {rd['light_after']}"
        lines.append(f"| {r['id']} | {r['title']} | {r['destination']} | {exp} | {got}{agree} | {rules} | {mark(r['pass'])} |")

    failures = [r for r in results if not r["pass"]]
    if failures:
        lines += ["", "## Failures to investigate", ""]
        lines += [f"- **{r['id']}** expected {r['expected']}, got {r['got']}: {r['title']}" for r in failures]
    lines.append("")
    return "\n".join(lines)


def configure(rules_only: bool, classifier: str | None) -> str:
    """Set the environment before app settings are first read (they are cached). Returns a label."""
    if rules_only:
        os.environ["GATE_MODE"] = "rules_only"
        return "rules only"
    if classifier:
        provider, _, model = classifier.partition(":")
        os.environ["GATE_MODE"] = "full"
        os.environ["CLASSIFIER_PROVIDER"] = provider
        if model:
            os.environ["CLASSIFIER_MODEL_LOCAL"] = model
        return classifier
    return "full pipeline"


# List prices, USD per million tokens (docs.claude.com pricing page, checked 2026-10-26):
# input, output, cache read, cache write (5-minute). The send-mode check, which the evals use,
# runs on CLASSIFIER_MODEL_FULL (override with --model).
PRICES = {
    "claude-haiku-5-5": {"input": 0.10, "output": 0.50, "cache_read": 0.01, "cache_write": 0.125},
    "claude-sonnet-5-5": {"input": 2.00, "output": 10.00, "cache_read": 0.10, "cache_write": 2.50},
    "claude-sonnet-5": {"input": 2.00, "output": 10.00, "cache_read": 0.20, "cache_write": 2.50},
    "claude-opus-5-5": {"input": 4.00, "output": 20.00, "cache_read": 0.20, "cache_write": 5.00},
    "claude-opus-5": {"input": 5.00, "output": 25.00, "cache_read": 0.50, "cache_write": 6.25},
    "claude-fable-5-1": {"input": 10.00, "output": 50.00, "cache_read": 0.25, "cache_write": 12.50},
}


def _price_table() -> dict:
    from app.config import get_settings

    return PRICES.get(get_settings().classifier_model_full, {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0})


def run(algorithm: str, repeats: int, progress: bool = False) -> tuple[list[dict], dict]:
    from app.config import get_policy
    from app.detector import llm

    get_policy()["detector"]["algorithm"] = algorithm  # the cached policy dict, for this process only
    for k in llm.USAGE:
        llm.USAGE[k] = 0
    results = evaluate_all(repeats, algorithm if progress else None)
    m = metrics(results)
    m["usage"] = dict(llm.USAGE)
    price = _price_table()
    m["cost_usd"] = sum(llm.USAGE[k] * price[k] for k in price) / 1_000_000
    return results, m


def render_compare(label: str, a: tuple[list[dict], dict], b: tuple[list[dict], dict]) -> str:
    (ra, ma), (rb, mb) = a, b

    def pct(x: float) -> str:
        return f"{x * 100:.1f}%"

    rows = [("Overall accuracy", "accuracy"), ("Red recall", "red_recall"), ("Miss rate (privileged → Green)", "miss_rate"),
            ("False-flag rate (clean → Yellow/Red)", "false_flag"), ("False-Red rate", "false_red")]
    ok = mb["miss_rate"] <= ma["miss_rate"]
    lines = [f"# v1 vs v2 — {date.today().isoformat()} ({label})", "",
             f"{ma['n']} scenarios. Gate: the miss rate must not rise. **{'Passed' if ok else 'FAILED'}** "
             f"({pct(ma['miss_rate'])} → {pct(mb['miss_rate'])}).", "",
             "| Metric | v1 | v2 |", "|---|---|---|"]
    lines += [f"| {name} | {pct(ma[k])} | {pct(mb[k])} |" for name, k in rows]
    lines += [f"| Bounded downgrades | — | {mb['downgrades']} |", f"| Split readings | — | {mb['split_readings']} |",
              f"| Detector errors | {ma['detector_errors']} | {mb['detector_errors']} |",
              f"| Claude calls | {ma['usage']['calls']} | {mb['usage']['calls']} |",
              f"| Tokens in / out | {ma['usage']['input']:,} / {ma['usage']['output']:,} | {mb['usage']['input']:,} / {mb['usage']['output']:,} |",
              f"| Cost (list price) | ${ma['cost_usd']:.2f} | ${mb['cost_usd']:.2f} |", "",
              "## Scenarios whose light changed", "", "| ID | Title | Expected | v1 | v2 |", "|---|---|---|---|---|"]
    changed = [(x, y) for x, y in zip(ra, rb) if x["got"] != y["got"]]
    lines += [f"| {x['id']} | {x['title']} | {x['expected']} | {x['got']} | {y['got']}{' (downgraded)' if y.get('downgraded') else ''} |"
              for x, y in changed] or ["| — | No scenario changed | | | |"]
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rules-only", action="store_true", help="deterministic baseline, no model calls")
    parser.add_argument("--classifier", help="e.g. ollama:llama3.2:latest or anthropic (default: from .env)")
    parser.add_argument("--algorithm", choices=["v1", "v2"], help="override detector.algorithm in policy.yaml")
    parser.add_argument("--compare", action="store_true", help="run v1 and v2 and write a side-by-side report")
    parser.add_argument("--repeats", type=int, default=None, help="runs per scenario (full mode default from policy.yaml)")
    parser.add_argument("--timeout-s", type=float, help="classifier timeout for this run (slow local models); a timeout is a detector error")
    parser.add_argument("--progress", action="store_true", help="print each scenario ID to stderr as it runs")
    parser.add_argument("--model", help="Claude model for the check in this run, e.g. claude-haiku-5-5 (sets CLASSIFIER_MODEL_FULL/FAST)")
    args = parser.parse_args(argv)
    if args.model:
        os.environ["CLASSIFIER_MODEL_FULL"] = args.model
        os.environ["CLASSIFIER_MODEL_FAST"] = args.model

    label = configure(args.rules_only, args.classifier)
    # Imported after the environment is set, because settings are cached on first use.
    from app.config import get_policy, get_settings

    full = get_settings().llm_enabled
    if not full:
        label = "rules only"
    repeats = args.repeats or (get_policy()["evals"]["full_mode_repeats"] if full else 1)
    if args.timeout_s:
        get_policy()["detector"]["live_timeout_ms"] = get_policy()["detector"]["send_timeout_ms"] = int(args.timeout_s * 1000)
    if full and get_settings().classifier_provider == "anthropic":
        label = get_settings().classifier_model_full
    slug = label.replace(" ", "-").replace(":", "-").replace("/", "-")
    REPORT_DIR.mkdir(exist_ok=True)

    if args.compare:
        a, b = run("v1", repeats, args.progress), run("v2", repeats, args.progress)
        out = REPORT_DIR / f"{date.today().isoformat()}-compare-{slug}.md"
        out.write_text(render_compare(label, a, b))
        # Per-scenario results, so a report can say exactly which cases each version gets wrong.
        import json
        detail = {name: {"metrics": {k: v for k, v in m.items()}, "failures": [
            {"id": r["id"], "title": r["title"], "expected": r["expected"], "got": r["got"], "agreement": r.get("agreement")}
            for r in res if not r["pass"]]} for name, (res, m) in (("v1", a), ("v2", b))}
        (REPORT_DIR / f"{date.today().isoformat()}-compare-{slug}.json").write_text(json.dumps(detail, indent=2, default=str))
        for name, (_, m) in (("v1", a), ("v2", b)):
            print(f"{name}: accuracy {m['accuracy']:.1%}, miss {m['miss_rate']:.1%}, false-flag {m['false_flag']:.1%}, "
                  f"downgrades {m['downgrades']}, errors {m['detector_errors']}, calls {m['usage']['calls']}, cost ${m['cost_usd']:.2f}")
        print(f"Report: {out.relative_to(EVALS_DIR.parent)}")
        return 0 if b[1]["miss_rate"] <= a[1]["miss_rate"] else 1

    algorithm = args.algorithm or get_policy()["detector"].get("algorithm", "v1")
    results, m = run(algorithm, repeats, args.progress)
    report = render_report(results, m, f"{label}, {algorithm}" if full else label, repeats)
    suffix = "-rules-only" if not full else f"-{slug}-{algorithm}"
    out = REPORT_DIR / f"{date.today().isoformat()}{suffix}.md"
    out.write_text(report)

    print(f"{label}: accuracy {m['accuracy']:.1%}, red recall {m['red_recall']:.1%}, "
          f"miss {m['miss_rate']:.1%}, false-flag {m['false_flag']:.1%}, false-red {m['false_red']:.1%}")
    for r in results:
        if not r["pass"]:
            extra = f" (redaction {r['redaction']})" if r["redaction"] and not r["redaction"]["ok"] else ""
            print(f"  FAIL {r['id']}: expected {r['expected']}, got {r['got']}{extra}")
    print(f"Report: {out.relative_to(EVALS_DIR.parent)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
