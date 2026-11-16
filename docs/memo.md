# Privileged: a privilege gate for AI tools

*One-page memo. Draft, 2026-10-28. Richard Basile, UNC School of Law. Items marked `TODO(verify)` wait on citation checks.*

## The problem

Lawyers and the business people they advise now paste work into AI tools every day. In *United States v. Heppner* (S.D.N.Y. Feb. 2026) (Rakoff, J.) `TODO(verify)` cite, the court held that a defendant's exchanges with a consumer AI chatbot were neither privileged nor work product: the platform's privacy policy let the provider disclose user data to third parties, and feeding counsel's advice into it could waive privilege over the advice itself. A single paste can waive protection the company spent years building. Training and policies help, but the mistake happens in the moment, inside the tool.

## What Privileged does

Privileged sits in front of any AI tool and shows a light before anything is sent: **Clear**, **Review needed**, or **Blocked**, with a plain-English reason that quotes the words that triggered it. It asks the questions counsel would ask:

1. **Is it privileged?** Is a lawyer involved, is it legal advice, was it kept confidential, was it prepared for litigation? A "Privileged & Confidential" label counts as evidence, never as proof.
2. **Is the destination safe?** Each AI tool is profiled by its terms: confidentiality, whether the provider may disclose, training on inputs, audience, and whether counsel directed its use.
3. **What has this chat already seen?** Once privileged material enters a chat, everything derived from it (summaries, drafts, exports) carries the same protection until a lawyer releases it.

When something is blocked, it offers the safe alternative: a legal matter workspace where counsel directs the use, a model running on the user's own computer, or the message with the privileged parts removed. Only an attorney can confirm counsel direction or release a chat; employees send a request to a lawyer instead. Every decision goes into a privilege log that stores a fingerprint, never the text.

## How well it works

Tested against 60 written scenarios, from counsel's advice pasted into a consumer chatbot to look-alikes such as a lawyer mentioned at a charity run.

| | Rules only | Rules + Claude Sonnet 5.5 |
|---|---|---|
| Every expected Block caught | 100% | 100% |
| Overall accuracy | 93.3% | 91.7% |
| Privileged content shown Clear | 2.9% (one documented gap) | 0.0% |
| Clean content flagged | 12.0% | 8.0% |

With Claude, every miss was a cautious extra warning, never privileged content let through; the full 60-scenario run costs about $2. The deterministic rules are a floor: the model can raise a warning but cannot clear something the rules flag as likely privileged, and any error fails to Review needed, never to Clear.

## Design choices worth discussing

- **Triage, not determination.** It never says something *is* privileged; counsel decides.
- **Fail safe.** Uncertain or failed checks hold the message for review.
- **The classifier is itself a disclosure.** It can run on rules alone, or on a local model with nothing leaving the machine.
- **Open legal questions are flagged, not guessed.** For example: does work product need adversary-facing disclosure to be waived (*Warner v. Gilbarco* (E.D. Mich. 2026) `TODO(verify)`), and should a provider training on inputs make a tool unsafe by itself?

## Where it goes next

Privilege is the first of a larger idea: legal and contractual obligations enforced as runtime guardrails on AI agents, so that confidentiality terms, data-processing limits and export controls are checked at the moment of use rather than audited afterwards.

*Synthetic data only: Bramblewood Networks and everyone in it are fictional.*
