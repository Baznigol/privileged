"""Run every scenario in evals/scenarios/ through the gate and write a report.

    python -m evals.run_evals                # full pipeline (rules + model, if an API key is set)
    python -m evals.run_evals --rules-only   # deterministic baseline, zero egress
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
            "redaction": redaction}


def evaluate_all(repeats: int) -> list[dict]:
    results = []
    for s in load_scenarios():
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
        })
    return results


def metrics(results: list[dict]) -> dict:
    n = len(results)
    exp_red = [r for r in results if r["expected"] == "red"]
    exp_priv = [r for r in results if r["expected"] != "green"]
    not_red = [r for r in results if r["expected"] != "red"]
    return {
        "n": n,
        "accuracy": sum(r["pass"] for r in results) / n,
        "red_recall": sum(r["got"] == "red" for r in exp_red) / len(exp_red) if exp_red else 1.0,
        "no_priv_green": sum(r["got"] != "green" for r in exp_priv) / len(exp_priv) if exp_priv else 1.0,
        "false_red": sum(r["got"] == "red" for r in not_red) / len(not_red) if not_red else 0.0,
        "rule_coverage": sum(r["rules_ok"] for r in results) / n,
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
        f"| False-Red rate | {pct(m['false_red'])} | tracked | |",
        f"| Expected rules cited | {pct(m['rule_coverage'])} | tracked | |",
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rules-only", action="store_true", help="deterministic baseline, no model calls")
    parser.add_argument("--repeats", type=int, default=None, help="runs per scenario (full mode default from policy.yaml)")
    args = parser.parse_args(argv)

    if args.rules_only:
        os.environ["GATE_MODE"] = "rules_only"
    # Imported after GATE_MODE is set, because settings are cached on first use.
    from app.config import get_policy, get_settings

    full = get_settings().llm_enabled
    mode = "full pipeline" if full else "rules only"
    repeats = args.repeats or (get_policy()["evals"]["full_mode_repeats"] if full else 1)

    results = evaluate_all(repeats)
    m = metrics(results)
    report = render_report(results, m, mode, repeats)
    REPORT_DIR.mkdir(exist_ok=True)
    suffix = "-rules-only" if not full else ""
    out = REPORT_DIR / f"{date.today().isoformat()}{suffix}.md"
    out.write_text(report)

    print(f"{mode}: accuracy {m['accuracy']:.1%}, red recall {m['red_recall']:.1%}, "
          f"privileged-not-green {m['no_priv_green']:.1%}, false-red {m['false_red']:.1%}")
    for r in results:
        if not r["pass"]:
            extra = f" (redaction {r['redaction']})" if r["redaction"] and not r["redaction"]["ok"] else ""
            print(f"  FAIL {r['id']}: expected {r['expected']}, got {r['got']}{extra}")
    print(f"Report: {out.relative_to(EVALS_DIR.parent)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
