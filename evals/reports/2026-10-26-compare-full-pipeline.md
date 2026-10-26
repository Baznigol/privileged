# v1 vs v2 — 2026-10-26 (full pipeline)

60 scenarios. Gate: the miss rate must not rise. **Passed** (0.0% → 0.0%).

| Metric | v1 | v2 |
|---|---|---|
| Overall accuracy | 85.0% | 91.7% |
| Red recall | 100.0% | 100.0% |
| Miss rate (privileged → Green) | 0.0% | 0.0% |
| False-flag rate (clean → Yellow/Red) | 20.0% | 8.0% |
| False-Red rate | 4.4% | 4.4% |
| Bounded downgrades | — | 3 |
| Split readings | — | 1 |
| Detector errors | 1 | 0 |
| Claude calls | 218 | 655 |
| Tokens in / out | 26,486 / 56,471 | 79,727 / 168,360 |
| Cost (list price) | $0.66 | $1.99 |

## Scenarios whose light changed

| ID | Title | Expected | v1 | v2 |
|---|---|---|---|---|
| S-054 | Attorney organizing a charity 5K | green | yellow | green (downgraded) |
| S-055 | Birthday card for the associate general counsel | green | yellow | green (downgraded) |
| S-056 | Lunch with outside counsel moved | green | yellow | green (downgraded) |
