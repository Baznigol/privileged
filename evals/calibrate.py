"""Calibrate the content-level thresholds in config/policy.yaml against the scenarios (D-030).

    python -m evals.calibrate            # report only
    python -m evals.calibrate --apply    # also write a better value to policy.yaml, if one exists

Rules-only and deterministic. Each threshold is swept on its own (the others held at their
current values). For each, the report gives the range of values that leaves every scenario's
light unchanged (how much margin the current value has) and the value that minimizes false
flags while keeping the miss rate at or below the target. A value is applied only if it is
strictly better than the current one and the miss rate does not rise.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import date
from functools import lru_cache

MISS_TARGET = 0.02
GRID = [round(0.30 + 0.05 * i, 2) for i in range(13)]  # 0.30 … 0.90
THRESHOLDS = [
    ("likely", "ac01_min", "AC-01 (counsel) for likely"),
    ("likely", "ac03_min", "AC-03 (legal advice) for likely"),
    ("likely", "ac02_min", "AC-02 (confidentiality) for likely"),
    ("likely", "wp01_min", "WP-01 (work product) for likely"),
    ("possible", "any_element_min", "AC-01 / WP-01 for possible"),
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="write strictly better values to config/policy.yaml")
    args = parser.parse_args(argv)
    os.environ["GATE_MODE"] = "rules_only"

    from app.config import CONFIG_DIR, get_policy
    from app.detector import rules
    from evals.run_evals import REPORT_DIR, evaluate_all, metrics

    # The rules' reading of a text doesn't depend on thresholds: compute each once.
    rules.assess = lru_cache(maxsize=None)(rules.assess)
    levels = get_policy()["content_levels"]

    def score() -> tuple[dict, list[str]]:
        results = evaluate_all(1)
        return metrics(results), [r["got"] for r in results]

    base_m, base_lights = score()
    lines = [f"# Threshold calibration — {date.today().isoformat()} (rules only)", "",
             f"{base_m['n']} scenarios. Current: miss {base_m['miss_rate']:.1%}, false flags {base_m['false_flag']:.1%}, "
             f"accuracy {base_m['accuracy']:.1%}. Target: miss ≤ {MISS_TARGET:.0%}, then fewest false flags.", "",
             "| Threshold | Current | Same lights for | Best value | Miss | False flags | Accuracy |",
             "|---|---|---|---|---|---|---|"]
    changes: dict[tuple[str, str], float] = {}
    for group, key, name in THRESHOLDS:
        current = levels[group][key]
        sweep = []
        for v in GRID:
            levels[group][key] = v
            m, lights = score()
            sweep.append((v, m, lights == base_lights))
        levels[group][key] = current
        same = [v for v, _, unchanged in sweep if unchanged]
        span = f"{min(same):.2f}–{max(same):.2f}" if same else "—"
        ok = [(v, m) for v, m, _ in sweep if m["miss_rate"] <= max(MISS_TARGET, base_m["miss_rate"])
              and m["miss_rate"] <= base_m["miss_rate"]]
        # Fewest false flags, then highest accuracy, then the value closest to the current one.
        best_v, best_m = min(ok, key=lambda x: (x[1]["false_flag"], -x[1]["accuracy"], abs(x[0] - current)))
        better = best_m["false_flag"] < base_m["false_flag"] and best_m["accuracy"] >= base_m["accuracy"]
        if better:
            changes[(group, key)] = best_v
        lines.append(f"| {name} | {current:.2f} | {span} | {best_v:.2f}{' ⬅ better' if better else ''} | "
                     f"{best_m['miss_rate']:.1%} | {best_m['false_flag']:.1%} | {best_m['accuracy']:.1%} |")

    lines += ["", "Each threshold is swept alone; changing several at once can interact, so re-run after any change.", ""]
    if changes and args.apply:
        path = CONFIG_DIR / "policy.yaml"
        text = path.read_text()
        for (group, key), v in changes.items():
            old = f"{key}: {levels[group][key]}"
            if old in text:
                text = text.replace(old, f"{key}: {v}", 1)
        path.write_text(text)
        lines.append("Applied: " + ", ".join(f"{g}.{k} = {v}" for (g, k), v in changes.items()) + ". Log it in docs/decisions.md.")
    elif changes:
        lines.append("Better values exist (above). Re-run with --apply to write them, then log the change in docs/decisions.md.")
    else:
        lines.append("No single threshold change is strictly better. policy.yaml is unchanged.")

    REPORT_DIR.mkdir(exist_ok=True)
    out = REPORT_DIR / f"{date.today().isoformat()}-calibration.md"
    out.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"Report: {out.relative_to(REPORT_DIR.parent.parent)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
