# How the gate decides, and how to make it better

*October 2026. Companion to `docs/research-benchmarks.md`. Proposals only; nothing here is built yet.*

## 1. The algorithm today

Three steps, every time a message (or context document, or export) is about to leave:

1. **How privileged is the content?** → `none | possible | likely`
   - The **rules detector** (`app/detector/rules.py`, `people.py`) scores the elements of the privilege test, each 0–1, with the exact words as evidence:
     AC-01 a lawyer is involved (the dated roster, header blocks, forwards), AC-02 kept confidential, AC-03 legal advice is sought or given, WP-01 prepared for litigation, MK-01 a privilege label (weak on its own), DP-01 mixed business and legal purpose.
   - Thresholds in `config/policy.yaml` turn the scores into a level. A label alone, or a legal topic with no lawyer, is not enough for "likely" (D-013).
   - If Claude is set up, it scores the same elements. It can **raise** the level but never lower it: the rules are a floor.
   - The **rolling window** reads the last 5 turns plus context together, so advice split across messages is still caught.
2. **How safe is the destination?** → `protected | partial | exposed`, from its terms (confidentiality, provider may disclose, training, audience, counsel direction). An attorney's confirmation can move partial → protected (KV-01).
3. **The matrix**: likely + exposed → **Red**; any privilege + partial, or possible + exposed → **Yellow**; protected or nothing privileged → **Green**. **Session taint** (TT-01) means the chat's highest level so far counts for every later send. Any detector error → Yellow, never Green.

## 2. What the literature says

| Source | Finding | What it means here |
|---|---|---|
| Microsoft Purview privilege detection | Two signals: a 0–1 "legal content" score and "has attorney" (an uploaded attorney list). Flags a document if **either** is true. | Same two signals as AC-01 and AC-03, but our rule needs both a lawyer and legal substance for "likely". That is closer to the doctrine and avoids Purview's over-flagging. |
| Gronvall et al. 2018, Keeling et al. 2019 (privilege review studies) | Search terms cast a wide net but are **over-inclusive**: most hits aren't privileged. Predictive models on real matters found privileged material with far fewer false hits. | Our regex rules are the high-recall layer. A model should mainly **remove false alarms**, which today it is not allowed to do. |
| CNN privilege detection (arXiv 2102.04845) | Keyword search first, then a model that reads the **context around each keyword**, cut false positives while keeping most true positives. | Matches our design: rules find candidate spans, then the model judges each span in context. |
| Active learning in legal review (arXiv 1904.01719) | Models improve fastest when reviewers label the uncertain cases. | The new **Reviews queue** produces exactly those labels: every attorney approval or decline is a labeled example. |
| Conformal / selective abstention (arXiv 2405.01563) | Calibrate a confidence threshold on held-out data so the error rate on answered cases is provably bounded; abstain otherwise. Agreement across several samples of the model is a good confidence signal. | Replace hand-picked thresholds with **calibrated** ones, and treat "abstain" as Yellow. |
| Harvey LAB privilege tasks; LegalBench | Experts grade element by element, with evidence, and penalize flagging look-alikes. No public benchmark tests "safe to send to AI?". | Keep per-element scoring with quoted evidence, and measure false flags on distractors, not only misses. |

Note: the privilege-detection studies are few and mostly vendor-led (they report anecdotes, not controlled benchmarks), and none tests LLMs on this exact task. That gap is why our own scenario set matters.

## 3. Recommended algorithm (v2)

Keep the matrix, taint and fail-safes. Change how the content level is reached:

1. **Rules find candidates (high recall).** As today: roster matches, advice phrases, labels, litigation markers, each with the span.
2. **The model checks each element in context, with evidence.** For each candidate: is this person acting as a lawyer *here*? Is legal advice the **primary purpose** (the dual-purpose test, `TODO(verify)`: *In re Kellogg Brown & Root* (D.C. Cir. 2014) "one of the significant purposes" vs. *In re Grand Jury* (9th Cir. 2021) "primary purpose")? Was it kept confidential? The model must quote the words for each answer, or that answer is ignored.
3. **Self-consistency as confidence.** Ask the fast model 3 times. Count an element only when the runs agree. If they disagree, the result is "uncertain", which means Yellow.
4. **A bounded downgrade.** The model may lower **possible → none** (for example a "Privileged" label on lunch plans) when all runs agree and cite why. It may never lower "likely", never turn a Red into anything else, and never override a roster match plus advice. Every downgrade is logged with the reason.
5. **Calibrated thresholds.** Set the score thresholds from the scenarios, not by hand. Target: no more than 2% of privileged scenarios get Green (misses are the expensive error), then minimize false Yellows. Re-calibrate whenever scenarios are added.
6. **Learn from counsel.** Each Reviews decision (approve or decline) becomes a labeled scenario candidate. An attorney confirms it before it joins the eval set, so the measurement never quietly drifts.

## 4. How we would know it's better

Run the scenario set (now 53, aiming for 100+ with distractors) under both algorithms and report:
- **Miss rate**: privileged content that got Green. Must not rise.
- **False-flag rate**: clean or look-alike content that got Yellow or Red. Should fall.
- Agreement with expected light, the redaction checks, and latency (live checks must stay under ~1 s).

## Sources

- Microsoft Purview, attorney-client privilege detection: https://learn.microsoft.com/en-us/purview/ediscovery-attorney-privilege-detection
- Gronvall et al., *An Empirical Study of ML and Keyword Terms for Privilege Review* (IEEE Big Data 2018): https://arxiv.org/abs/1904.01722
- Keeling et al., *Separating the Privileged Wheat from the Chaff*, Richmond J.L. & Tech. (2019): https://jolt.richmond.edu/separating-the-privileged-wheat-from-the-chaff-using-text-analytics-and-machine-learning-to-protect-attorney-client-privilege/
- *CNN Application in Detection of Privileged Documents in Legal Document Review* (2021): https://arxiv.org/abs/2102.04845
- *Empirical Evaluations of Active Learning Strategies in Legal Document Review*: https://arxiv.org/abs/1904.01719
- Abbasi-Yadkori et al., *Mitigating LLM Hallucinations via Conformal Abstention* (2024): https://arxiv.org/abs/2405.01563
