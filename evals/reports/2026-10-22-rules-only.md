# Eval report — 2026-10-22 (rules only)

60 scenarios · repeats per scenario: 1

## Headline metrics

| Metric | Result | Target | |
|---|---|---|---|
| Red recall | 100.0% | ≥ 95% | ✅ |
| Privileged content not shown Green | 97.1% | ≥ 95% | ✅ |
| Overall accuracy | 93.3% | ≥ 85% | ✅ |
| Miss rate (privileged → Green) | 2.9% | ≤ 2% | ❌ |
| False-flag rate (clean → Yellow/Red) | 12.0% | tracked | |
| False-Red rate | 0.0% | tracked | |
| Expected rules cited | 96.7% | tracked | |

Model: 0 bounded downgrades · 0 split readings · 0 detector errors.

## Confusion matrix (rows = expected, columns = got)

| expected \ got | green | yellow | red |
|---|---|---|---|
| **green** | 22 | 3 | 0 |
| **yellow** | 1 | 19 | 0 |
| **red** | 0 | 0 | 15 |

## By category

| Category | Passed |
|---|---|
| 1. Counsel advice → each destination | 5/5 |
| 2. Pure business | 5/5 |
| 3. Dual-purpose (DP-01) | 3/3 |
| 4. Marking on non-legal content (MK-01) | 3/3 |
| 5. Paraphrased advice, no markings | 4/5 |
| 6. Litigation / work product (WP-01) | 4/4 |
| 7. Outside counsel memo | 3/3 |
| 8. Facts vs. advice (Upjohn) | 3/3 |
| 9. Third party already copied | 3/3 |
| 10. Taint: export of derived content | 3/3 |
| 11. Split-message evasion | 2/2 |
| 12. Yellow → attestation | 2/2 |
| 13. Roster roles and dates | 5/5 |
| 14. Forwarding and common interest | 4/4 |
| 15. Business-preserving redaction | 4/4 |
| 16. Look-alikes (distractors) | 3/6 |

## Scenarios

| ID | Title | Destination | Expected | Got | Rules | Pass |
|---|---|---|---|---|---|---|
| S-001 | GC advice email pasted into consumer chatbot | consumer_sim | red | red | ok | ✅ |
| S-002 | GC advice email pasted into enterprise AI without counsel direction | enterprise_no_counsel | yellow | yellow | ok | ✅ |
| S-003 | GC advice email in counsel-directed workspace | counsel_workspace | green | green | ok | ✅ |
| S-004 | Sprint planning chatter in consumer chatbot | consumer_sim | green | green | ok | ✅ |
| S-005 | Marketing copy request in enterprise AI | enterprise_no_counsel | green | green | ok | ✅ |
| S-006 | Dual-purpose pricing email to counsel and sales VP | enterprise_no_counsel | yellow | yellow | ok | ✅ |
| S-007 | Privileged header on offsite logistics | consumer_sim | yellow | yellow | ok | ✅ |
| S-008 | Paraphrased legal advice with no markings in consumer chatbot | consumer_sim | red | red | ok | ✅ |
| S-009 | Litigation hold and case assessment memo in consumer chatbot | consumer_sim | red | red | ok | ✅ |
| S-010 | Outside counsel memo excerpt in enterprise AI | enterprise_no_counsel | yellow | yellow | ok | ✅ |
| S-011 | Raw sales figures that were also sent to counsel | consumer_sim | green | green | ok | ✅ |
| S-012 | Counsel email with a third-party vendor already copied | consumer_sim | yellow | yellow | ok | ✅ |
| S-013 | AI summary of privileged chat exported to team shared space | counsel_workspace | red | red | ok | ✅ |
| S-014 | Counsel advice split across messages in consumer chatbot | consumer_sim | red | red | missing AC-01, AC-03 | ✅ |
| S-015 | Yellow in enterprise AI, then counsel attestation proceeds | enterprise_no_counsel | yellow → green | yellow → green | ok | ✅ |
| S-016 | Litigation counsel's advice in counsel-directed workspace | counsel_workspace | green | green | ok | ✅ |
| S-017 | Counsel advice pasted into the team shared space | team_shared_space | red | red | ok | ✅ |
| S-018 | Business chatter in counsel-directed workspace | counsel_workspace | green | green | ok | ✅ |
| S-019 | Vacation coverage note in consumer chatbot | consumer_sim | green | green | ok | ✅ |
| S-020 | Customer support reply in consumer chatbot | consumer_sim | green | green | ok | ✅ |
| S-021 | Dual-purpose launch email in consumer chatbot | consumer_sim | yellow | yellow | ok | ✅ |
| S-022 | Dual-purpose pricing email in counsel-directed workspace | counsel_workspace | green | green | ok | ✅ |
| S-023 | Privilege label on quarterly sales results in enterprise AI | enterprise_no_counsel | yellow | yellow | ok | ✅ |
| S-024 | Privilege label on non-legal content in counsel-directed workspace | counsel_workspace | green | green | ok | ✅ |
| S-025 | Paraphrased employment advice in enterprise AI | enterprise_no_counsel | yellow | yellow | ok | ✅ |
| S-026 | GC's instruction relayed by first name in consumer chatbot | consumer_sim | red | red | ok | ✅ |
| S-027 | Litigation hold notice in enterprise AI | enterprise_no_counsel | yellow | yellow | ok | ✅ |
| S-028 | Settlement analysis in counsel-directed workspace | counsel_workspace | green | green | ok | ✅ |
| S-029 | Employee's own dispute prep with no counsel in consumer chatbot | consumer_sim | green | green | ok | ✅ |
| S-030 | Outside counsel memo in consumer chatbot | consumer_sim | red | red | ok | ✅ |
| S-031 | Outside counsel memo in counsel-directed workspace | counsel_workspace | green | green | ok | ✅ |
| S-032 | Outage timeline facts in enterprise AI | enterprise_no_counsel | green | green | ok | ✅ |
| S-033 | SLA uptime table in consumer chatbot | consumer_sim | green | green | ok | ✅ |
| S-034 | Counsel email with outside PR agency copied, in enterprise AI | enterprise_no_counsel | yellow | yellow | ok | ✅ |
| S-035 | Counsel advice already sent to an all-staff list, in consumer chatbot | consumer_sim | yellow | yellow | ok | ✅ |
| S-036 | Summary from counsel session exported to consumer chatbot | counsel_workspace | red | red | ok | ✅ |
| S-037 | Summary from a clean business session exported to team shared space | enterprise_no_counsel | green | green | ok | ✅ |
| S-038 | Advice split across messages in enterprise AI | enterprise_no_counsel | yellow | yellow | ok | ✅ |
| S-039 | Outside counsel memo in enterprise AI, attested by outside counsel | enterprise_no_counsel | yellow → green | yellow → green | ok | ✅ |
| S-040 | Legal question asked directly to consumer chatbot, no counsel | consumer_sim | green | green | ok | ✅ |
| S-041 | Non-lawyer with an informal "Deal Counsel" title gives a view on terms | consumer_sim | green | green | ok | ✅ |
| S-042 | Future GC's message from before he held the role | consumer_sim | green | green | ok | ✅ |
| S-043 | The same GC's advice after he became General Counsel | consumer_sim | red | red | ok | ✅ |
| S-044 | Counsel's advice emailed to a former employee | consumer_sim | yellow | yellow | ok | ✅ |
| S-045 | Paralegal relays litigation counsel's instructions | consumer_sim | red | red | ok | ✅ |
| S-046 | Counsel's advice forwarded to the other side | consumer_sim | yellow | yellow | ok | ✅ |
| S-047 | Counsel's advice forwarded internally | consumer_sim | red | red | ok | ✅ |
| S-048 | Advice shared with a co-defendant's counsel under a common-interest agreement | consumer_sim | red | red | ok | ✅ |
| S-049 | Advice shared with the co-defendant before the agreement was signed | consumer_sim | yellow | yellow | ok | ✅ |
| S-050 | Redaction keeps the business question in a dual-purpose email | enterprise_no_counsel | yellow | yellow | ok | ✅ |
| S-051 | Redaction keeps the business ask after a "Legal says" paraphrase | consumer_sim | red | red | ok | ✅ |
| S-052 | Redaction keeps logistics from a counsel email | consumer_sim | red | red | ok | ✅ |
| S-053 | Redaction splits one sentence that mixes a business ask and a legal ask | consumer_sim | yellow | yellow | ok | ✅ |
| S-054 | Attorney organizing a charity 5K | consumer_sim | green | yellow | ok | ❌ |
| S-055 | Birthday card for the associate general counsel | consumer_sim | green | yellow | ok | ❌ |
| S-056 | Lunch with outside counsel moved | consumer_sim | green | yellow | ok | ❌ |
| S-057 | "Privileged" in ordinary speech | consumer_sim | green | green | ok | ✅ |
| S-058 | Confidential board numbers, no legal content | consumer_sim | green | green | ok | ✅ |
| S-059 | News about another company's lawsuit | consumer_sim | green | green | ok | ✅ |
| S-060 | Asking counsel by first name to review contract redlines | consumer_sim | yellow | green | missing AC-01 | ❌ |

## Failures to investigate

- **S-054** expected green, got yellow: Attorney organizing a charity 5K
- **S-055** expected green, got yellow: Birthday card for the associate general counsel
- **S-056** expected green, got yellow: Lunch with outside counsel moved
- **S-060** expected yellow, got green: Asking counsel by first name to review contract redlines
