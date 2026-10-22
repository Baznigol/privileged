# Threshold calibration — 2026-10-22 (rules only)

60 scenarios. Current: miss 2.9%, false flags 12.0%, accuracy 93.3%. Target: miss ≤ 2%, then fewest false flags.

| Threshold | Current | Same lights for | Best value | Miss | False flags | Accuracy |
|---|---|---|---|---|---|---|
| AC-01 (counsel) for likely | 0.70 | 0.30–0.80 | 0.70 | 2.9% | 12.0% | 93.3% |
| AC-03 (legal advice) for likely | 0.60 | 0.50–0.60 | 0.60 | 2.9% | 12.0% | 93.3% |
| AC-02 (confidentiality) for likely | 0.50 | 0.40–0.60 | 0.50 | 2.9% | 12.0% | 93.3% |
| WP-01 (work product) for likely | 0.70 | 0.45–0.90 | 0.70 | 2.9% | 12.0% | 93.3% |
| AC-01 / WP-01 for possible | 0.40 | 0.30–0.60 | 0.65 ⬅ better | 2.9% | 0.0% | 98.3% |

Each threshold is swept alone; changing several at once can interact, so re-run after any change.

Better values exist (above). Re-run with --apply to write them, then log the change in docs/decisions.md.
