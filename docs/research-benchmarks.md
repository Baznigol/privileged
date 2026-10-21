# Legal AI benchmarks → features for Privileged

Research notes, 2026-10-21. Purpose: find what current legal AI benchmarks test, and use that to choose the next features. Sources are listed at the end. Vendor-published numbers are marked as such.

> These are **evaluation** benchmarks (used to test and compare models), not training sets. Vendors train on proprietary data and generally keep benchmarks out of training to avoid contamination.

## 1. The landscape

| Benchmark | Who | What it tests | Relevance here |
|---|---|---|---|
| **LegalBench** | Stanford-led, 160+ tasks; maintained leaderboard at Vals AI | Issue-spotting, rule recall, rule application, rule conclusion, interpretation, rhetorical analysis. Top models now cluster in the high 80s (%). | General legal reasoning. **No privilege tasks.** |
| **BigLaw Bench** (incl. Global, Feb 2026) | Harvey | Core law-firm tasks; frontier models ~90% (Harvey-reported). Performance drops on jurisdiction-specific work. | Jurisdiction sensitivity → keep federal-first, add NY/NC as separate profiles. |
| **Harvey LAB** (Legal Agent Benchmark, May 2026; open, MIT, `harveyai/harvey-labs`) | Harvey | 1,200+ agent tasks, 24 practice areas, graded by atomic, binary, expert-written rubric criteria; a task passes only if every criterion passes. | **Contains privilege-review tasks** (§2). Best source of what experts grade. |
| **Vals Legal AI Report (VLAIR)** | Vals AI | Platform-level tasks (Feb 2025) and legal research vs a lawyer baseline (Oct 2025). | Shows the market evaluates products, not just models. |
| **Stanford "Hallucination-Free?"** | Stanford RegLab/HAI | 200+ pre-registered queries; commercial legal RAG tools hallucinated roughly 17–33% of the time. | Explanations must not invent law (already a hard constraint). |
| **Rubric benchmarks** (PLawBench, LexRubric, 2026) | Academic | Open-ended legal practice graded by rubrics. | Same direction as LAB: rubric-graded, not single-label. |
| **ConfAIde, PrivacyLens (+Live), AgentDAM, PiSAs** | Academic | Contextual integrity: do models/agents leak private information where they shouldn't? Leakage persists even with privacy prompts, and is worse in multi-step, multi-agent and **multi-user shared agent** settings (PiSAs, 2026). | The closest match to *this* tool's problem. PrivacyLens includes legal scenarios. |

**Finding: there is no public benchmark for "is this safe to send to an AI?"** Privilege appears in Harvey LAB only as document review after the fact (privilege logs, clawbacks), and confidentiality-leak benchmarks are not privilege-aware. Privileged's scenario set sits in that gap.

## 2. What experts grade in Harvey LAB's privilege tasks

Three LAB tasks are privilege review: *extract privileged communications from a production set* (66 criteria), *categorize a production set by relevance and privilege* (67), and *review a privilege log for clawback* (82). Their graded issue types:

| Issue pattern graded in LAB | Covered today? | Gap |
|---|---|---|
| Facially privileged attorney-client email | ✅ AC-01/02/03 | — |
| Communications with **no lawyer** logged as privileged | ✅ (D-013: no counsel → no privilege) | — |
| Person **misidentified as an attorney** (informal title) | ⚠️ roster is name-based, any listed person counts | Roles need to be explicit: lawyer vs. legal staff vs. business |
| Counsel's communications **before they held the role** (pre-GC) / **after an employee left** | ❌ | Roster needs effective dates |
| **Waiver by forwarding** to a third party | ⚠️ CC/To only | Detect forward chains ("Fwd:", "-----Original Message-----", quoted headers) |
| **Common interest / joint defense** sharing (and sharing *before* the agreement) | ❌ | A third party under a common-interest agreement shouldn't drop AC-02 |
| **Disclosure to a regulator** | ⚠️ implicitly "exposed" | Explicit regulator/government destination type (mirrors the *Heppner* terms fact) |
| **Dual-purpose**, business-dominant, and **partially privileged** documents; redaction that **separates business from legal content** | ⚠️ DP-01 flags; redaction is sentence-level and often removes everything | Redaction that keeps the business part |
| **Ordinary-course business docs / press releases** wrongly claimed as work product | ⚠️ | WP-01 false-positive guard |
| **Crime-fraud** exception risk | ❌ | Flag only, never decide |
| Privilege-log quality: date, author, recipients, privilege type, **topic-specific description** that doesn't reveal the advice | ⚠️ hash + rule IDs only | Counsel-ready log entries |
| Clawback timeliness / reasonable steps after inadvertent disclosure | ❌ | Incident record from the audit log |
| **Metadata** issues (comments, tracked changes) | ❌ | Scan attached .docx metadata |
| **Distractors**: graded on *not* flagging non-privileged look-alikes | ⚠️ some Green scenarios | Explicit distractor scenarios and a false-flag metric |

## 3. Recommended features, in priority order

Doctrines not yet in the rulebook's authority list (common interest, crime-fraud, FRE 502(b), FRCP 26(b)(5)) are `TODO(verify)`: Richard confirms the authority before any rule cites it.

1. **Role- and date-aware counsel roster.** Each person gets a role (attorney / legal staff / business), start and end dates, and an optional "acting as counsel" flag. Fixes three LAB patterns at once (misidentified attorney, pre-role, former employee). Cheap, deterministic, high precision.
2. **Forward-chain and third-party detection, plus a common-interest list.** Parse forwarded and quoted headers for outside domains, and add `config/common_interest.yaml` (party, matter, agreement date) so a covered third party doesn't count as a waiver. New rule `CI-01` (`TODO(verify)`).
3. **Business-preserving redaction.** Split dual-purpose text into legal and business parts; redact only the legal part. Directly matches a LAB criterion and fixes the weakest UI flow found in QA (redaction often leaves nothing).
4. **Counsel-ready privilege log.** Add privilege basis (AC/WP), author/recipient roles, and a *non-revealing* topic description ("Email from in-house counsel re: reseller contract terms") to each logged decision, alongside the hash. Pitch: the log documents the steps taken to prevent disclosure (FRE 502(b) framing, `TODO(verify)`).
5. **Regulator destination profile, and a WP-01 guard** for press releases and ordinary-course documents.
6. **LAB-style evals.** Convert scenarios to atomic binary criteria (light; required rules; must NOT cite X; explanation mentions Y), add distractors, keep a held-out split, and report a false-flag rate next to Red recall.
7. **Publish the scenario set as a small open benchmark** ("Privileged Bench"): pre-send, destination-aware privilege triage, which no public benchmark covers. A strong portfolio and interview point.
8. **Agent and shared-space leakage scenarios** modeled on PrivacyLens/PiSAs: multi-user shared AI context (the Webex case) and agent tool calls. This is the bridge to the larger project (contract obligations as runtime guardrails).

Lower priority: crime-fraud flagging (counsel-only, high stakes for false positives), .docx metadata scanning (needs file parsing beyond plain text), state profiles (NY/NC, per BigLaw Bench Global's jurisdiction findings).

## Sources

- Vals AI benchmarks and LegalBench leaderboard: https://www.vals.ai/benchmarks
- LegalBench paper (NeurIPS 2023): https://proceedings.neurips.cc/paper_files/paper/2023/file/89e44582fd28ddfea1ea4dcb0ebbf4b0-Paper-Datasets_and_Benchmarks.pdf
- Harvey, Introducing BigLaw Bench: https://www.harvey.ai/blog/introducing-biglaw-bench
- BigLaw Bench Global coverage: https://blockchain.news/news/harvey-ai-biglaw-bench-global-uk-australia-spain
- Harvey, Introducing the Legal Agent Benchmark: https://www.harvey.ai/en-US/blog/introducing-harveys-legal-agent-benchmark
- Harvey LAB repository (task files read directly): https://github.com/harveyai/harvey-labs
- LawNext on LAB: https://lawnext.com/some-thoughts-on-harveys-launch-of-lab/
- Vals Legal AI Report, legal research (Oct 2025): https://vals.ai/industry-reports/vlair-10-14-25
- Stanford HAI on legal RAG hallucinations: https://hai.stanford.edu/news/ai-trial-legal-models-hallucinate-1-out-6-queries
- PLawBench: https://arxiv.org/pdf/2601.16669 · LexRubric: https://arxiv.org/pdf/2606.09389
- ConfAIde: https://arxiv.org/abs/2310.17884v2 · PrivacyLens-Live / PrivacyChecker: https://arxiv.org/html/2509.17488v1 · PiSAs: https://www.alphaxiv.org/abs/2607.05318.md
- Artificial Lawyer, what legal AI benchmarks reveal: https://www.artificiallawyer.com/2026/06/22/what-legal-ai-benchmarks-reveal-that-model-names-dont/
