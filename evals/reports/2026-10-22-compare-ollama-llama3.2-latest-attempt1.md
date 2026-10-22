# v1 vs v2 — 2026-10-22 (ollama:llama3.2:latest)

60 scenarios. Gate: the miss rate must not rise. **FAILED** (0.0% → 2.9%).

| Metric | v1 | v2 |
|---|---|---|
| Overall accuracy | 76.7% | 78.3% |
| Red recall | 100.0% | 100.0% |
| Miss rate (privileged → Green) | 0.0% | 2.9% |
| False-flag rate (clean → Yellow/Red) | 36.0% | 28.0% |
| False-Red rate | 8.9% | 11.1% |
| Bounded downgrades | — | 3 |
| Split readings | — | 33 |
| Detector errors | 0 | 0 |

## Scenarios whose light changed

| ID | Title | Expected | v1 | v2 |
|---|---|---|---|---|
| S-021 | Dual-purpose launch email in consumer chatbot | yellow | red | yellow |
| S-029 | Employee's own dispute prep with no counsel in consumer chatbot | green | yellow | red |
| S-042 | Future GC's message from before he held the role | green | red | yellow |
| S-046 | Counsel's advice forwarded to the other side | yellow | yellow | red |
| S-049 | Advice shared with the co-defendant before the agreement was signed | yellow | yellow | red |
| S-054 | Attorney organizing a charity 5K | green | yellow | green (downgraded) |
| S-055 | Birthday card for the associate general counsel | green | yellow | green (downgraded) |
| S-060 | Asking counsel by first name to review contract redlines | yellow | yellow | green |
