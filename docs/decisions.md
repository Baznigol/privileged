# Decision log

Each entry: date, decision, reason, and what would change it. Any change to the light logic also needs a rulebook update, scenario updates and an eval re-run (CLAUDE.md, "four-part change").

## D-001 — 2026-10-21 — Initial thresholds and matrix

Thresholds in `config/policy.yaml` v1 and the decision matrix in CLAUDE.md §3 are starting points, not tuned values. They will be tuned against the rules-only baseline (M1) and the full pipeline (M2).

## D-002 — 2026-10-21 — Destination profile fields from *Heppner*

Added `provider_may_disclose` and `trains_on_inputs` to destination profiles. *Heppner*'s confidentiality holding relied on the consumer provider's privacy policy reserving a right to disclose user data to third parties, including regulators. So `provider_may_disclose: true` makes a destination exposed. `trains_on_inputs` is shown but does not change the tier (TODO(legal)).

Source used for the summary: secondary coverage (Cleary Gottlieb, Orrick, Proskauer, ISBA). Richard must confirm against the opinion itself (TODO(verify)).

## D-003 — Classifier provider terms (OPEN)

The classifier call sends user text to the classifier provider, so that provider must qualify as a protected destination. TODO(verify): Richard records here the specific clauses of Anthropic's current Commercial Terms and data-retention policy relied on (confidentiality, no training on API inputs, retention period, any zero-data-retention arrangement), with the date read. Until then, demo with synthetic data only, or run `GATE_MODE=rules_only`.

## D-004 — 2026-10-21 — Team shared space tier

Added a fourth destination, `team_shared_space` (shared_workspace, broad_internal), as the export target for the taint demo. Default tier: exposed (WV-02). TODO(legal): broad internal dissemination may be better modeled as partial.

## D-005 — 2026-10-21 — Rolling-window assessment for split messages

Session taint is a max over levels, so advice split into several "possible" messages never reaches "likely". The detector therefore also assesses the current message together with the last N user turns (`session.context_window_turns`, default 5). Scenario S-014 covers this.

## D-006 — 2026-10-21 — Eval repeats

Current Sonnet and Haiku models reject non-default sampling parameters, so classifier output can vary between runs. Full-mode evals run each scenario `evals.full_mode_repeats` times and score the majority light; agreement rate is reported.

## D-007 — 2026-10-21 — SDK pin

`anthropic>=1.17,<2`. 2.0.0 was published in October 2026; adopt it only after reviewing its changelog.
