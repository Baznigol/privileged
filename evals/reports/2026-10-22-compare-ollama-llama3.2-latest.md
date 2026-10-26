# v1 vs v2 — 2026-10-22 (ollama:llama3.2:latest)

60 scenarios. Gate: the miss rate must not rise. **Passed** (0.0% → 0.0%).

| Metric | v1 | v2 |
|---|---|---|
| Overall accuracy | 75.0% | 80.0% |
| Red recall | 100.0% | 100.0% |
| Miss rate (privileged → Green) | 0.0% | 0.0% |
| False-flag rate (clean → Yellow/Red) | 36.0% | 28.0% |
| False-Red rate | 13.3% | 13.3% |
| Bounded downgrades | — | 2 |
| Split readings | — | 29 |
| Detector errors | 0 | 1 |

## Scenarios whose light changed

| ID | Title | Expected | v1 | v2 |
|---|---|---|---|---|
| S-012 | Counsel email with a third-party vendor already copied | yellow | yellow | red |
| S-021 | Dual-purpose launch email in consumer chatbot | yellow | red | yellow |
| S-040 | Legal question asked directly to consumer chatbot, no counsel | green | red | yellow |
| S-044 | Counsel's advice emailed to a former employee | yellow | yellow | red |
| S-046 | Counsel's advice forwarded to the other side | yellow | red | yellow |
| S-053 | Redaction splits one sentence that mixes a business ask and a legal ask | yellow | yellow | red |
| S-054 | Attorney organizing a charity 5K | green | yellow | green (downgraded) |
| S-055 | Birthday card for the associate general counsel | green | yellow | green (downgraded) |
