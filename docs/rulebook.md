# Privileged Rulebook — v1 (draft)

**Status:** Draft for Richard's review, 2026-10-21. Nothing here is a legal determination. The tool triages risk; counsel decides.

**How to read this:** each rule has a doctrinal basis, the signals the detector looks for, how the rule moves the light, and the scenarios that test it. `TODO(verify)` means a citation or characterization must be checked against the source. `TODO(legal)` means an open doctrinal question Richard must answer before the rule is treated as settled.

---

## 1. Scope and sources

- **Governing law:** federal common law of privilege, as applied by federal courts under Fed. R. Evid. 501. State law (NY, NC) notes come in a later version.
- **Circuit variation:** purpose tests and waiver standards differ by circuit. The rulebook never hard-codes one circuit's test as "the" rule; where circuits differ, the tool takes the more conservative reading and says so in a `TODO(legal)`.
- **Authorities:** only those listed in §9. Adding any other authority requires a `TODO(verify)` flag and Richard's confirmation.

## 2. What the tool is protecting

Two protections, which work differently:

| | Attorney-client privilege | Work product |
|---|---|---|
| Protects | Confidential communications between client and counsel for legal advice | Materials prepared in anticipation of litigation by or for a party or its representative |
| Basis | Federal common law (*Upjohn*) | *Hickman v. Taylor*; Fed. R. Civ. P. 26(b)(3) |
| Typical waiver trigger | Voluntary disclosure outside the privileged circle | Disclosure to an adversary, or in a way likely to reach one (see *Warner*, `TODO(verify)`) |
| Tool consequence | Disclosure to an exposed AI destination is high risk (WV-01) | Lower waiver risk from AI disclosure alone; see WP-01 `TODO(legal)` |

---

## 3. Content rules (scored 0–1 by the detector)

The detector scores four elements: AC-01, AC-02, AC-03 and WP-01. MK-01 and DP-01 are flags that adjust the level. Thresholds are in `config/policy.yaml`.

### AC-01 — Communication involves counsel

**Doctrine.** The privilege covers communications between a client and its lawyer. For a corporation, it covers employees communicating with counsel (in-house or outside) so counsel can advise the company, not only top management (*Upjohn*). It can extend to a non-lawyer agent whose help counsel needs to give legal advice (*Kovel*).

**Signals.**
- Deterministic: a name, email or domain from `config/legal_team.yaml` (in-house counsel, legal staff, outside counsel at `pellquarry.example`) in a From/To/CC line or signature; titles such as "General Counsel", "Counsel", "Esq."; "Legal" as a sender or team.
- Relayed counsel: phrases like "Legal says…", "per counsel", "Dana advised…", "outside counsel's view is…". Relayed advice still involves counsel; score AC-01 high when the source of the advice is a lawyer.
- Model: whether a lawyer is a party, or whether the content reports what a lawyer said.

**Scoring guide.** 0.9+: counsel is sender or recipient. 0.7–0.9: counsel's advice is clearly relayed. 0.4–0.7: legal team mentioned without clear advice. Below 0.4: no lawyer involvement.

**Limits.** Copying a lawyer does not make a business communication privileged. AC-01 alone never makes content *likely*; it needs AC-03 and AC-02 as well.

**Who counts as counsel, and when (D-016).** `config/legal_team.yaml` gives each person a role (`attorney`, `legal_staff`, `business`) with start and end dates. AC-01 uses the role held *on the message's date* (from a `Date:`/`Sent:` header; undated text uses current roles):
- An informal or legal-sounding title ("Deal Counsel") does not make a non-lawyer counsel.
- A lawyer's messages from before they took the counsel role are business communications.
- Legal staff (paralegals) act for counsel and count (*Upjohn*; *Kovel*).
- A person who has left the company is outside it after their end date (lowers AC-02).
Patterns from Harvey LAB's privilege-review rubrics (see `docs/research-benchmarks.md`). `TODO(legal)`: whether an in-house lawyer's mixed business/legal role needs a finer test than the dated title.

**Scenarios:** S-001–S-003, S-008, S-010.

`TODO(legal)`: When an employee paraphrases counsel's advice to another employee who needs it, does privilege extend to the paraphrase? Draft assumes yes if the recipient is within need-to-know.

### AC-02 — Confidentiality intended and maintained

**Doctrine.** Privilege attaches only to communications intended to be confidential, and it can be lost if confidentiality is not kept. *Heppner* found no reasonable expectation of confidentiality where the AI provider's privacy policy reserved a right to disclose user data to third parties, including regulators.

**Signals.**
- Raises the score: limited recipient list, internal-only domains, confidentiality language, privilege markings (see MK-01).
- Lowers the score: third-party domains in To/CC (anything outside `bramblewood.example` and counsel domains), broad distribution lists ("all-staff@", "sales-all@"), forwarding chains to outsiders, public posting.

**Scoring guide.** 0.8+: counsel and a small internal group only. 0.5–0.8: internal, some breadth. Below 0.5: a third party is already on the communication, or distribution is broad.

**Note.** AC-02 assesses the *content's* history. Where the content is about to go (the destination) is assessed separately in §4. A low AC-02 means privilege may already be lost; the tool still flags Yellow (S-012) because counsel should decide whether anything is left to protect.

**Forwarding (D-017).** Each message in a forwarded chain is parsed separately. If a message that forwards counsel's email is sent to someone outside the company, the content is flagged as possibly waived (AC-02 low, WV-02 cited), and the trace says who received it. An internal forward does not lower confidentiality.

**Scenarios:** S-001, S-012, S-044, S-046, S-047, S-049.

### AC-03 — Purpose is obtaining or giving legal advice

**Doctrine.** The communication must be for legal advice, not business advice. For dual-purpose communications, the D.C. Circuit asks whether obtaining or giving legal advice was "one of the significant purposes" (*Kellogg Brown & Root*). Other circuits use stricter "primary purpose" formulations. Facts are not privileged just because they were told to a lawyer (*Upjohn*).

**Signals.**
- Legal-advice language: "legal risk", "liability", "exposure", "comply with", "our advice", "we recommend you not…", "under the contract", "indemnity", "regulatory", "GDPR", "export control", requests like "can we legally…".
- Business-only language without a legal question: pricing, scheduling, sales figures, product roadmap.

**Scoring guide.** 0.8+: content is advice or a request for advice on legal rights or obligations. 0.5–0.8: legal analysis mixed with business. Below 0.4: business or factual only.

**Scenarios:** S-001, S-006, S-008, S-011, S-040.

**No counsel, no privilege (D-013).** AC-03 measures legal *purpose*, but without a lawyer (AC-01) or litigation context (WP-01) there is no privileged communication to waive; *Heppner* held the AI itself is not a lawyer. So a legal question asked directly of an AI is Green, with a note suggesting counsel. `TODO(legal)`: confirm; the risk such a question creates is discoverability, which is outside this tool's scope.

`TODO(legal)`: The demo company's circuit is not chosen. Which purpose test should the explanation text describe: *Kellogg*'s "significant purpose" or a stricter primary-purpose test? Draft: describe both, apply the more protective (lower) bar for flagging, since a false Yellow is cheaper than a missed Red.

### WP-01 — Prepared in anticipation of litigation

**Doctrine.** Documents and tangible things prepared in anticipation of litigation or for trial, by or for a party or its representative, are protected work product (*Hickman v. Taylor*; Fed. R. Civ. P. 26(b)(3)). Ordinary work product can be obtained on a showing of substantial need; counsel's mental impressions and legal theories get stronger protection. *Heppner* denied work-product protection because the defendant used the AI on his own volition, not at counsel's direction.

**Signals.** "litigation hold", "preserve documents", "in anticipation of litigation", "prepared at the direction of counsel", "attorney work product", case captions, "complaint", "demand letter", "subpoena", "settlement", "deposition", references to a matter ID (`BW-LIT-…`).

**Scoring guide.** 0.8+: memo or analysis prepared for an identified dispute, by or for counsel. 0.5–0.8: dispute is threatened or likely. Below 0.4: no dispute in view.

**Scenarios:** S-009.

`TODO(legal)`: *Warner v. Gilbarco* (`TODO(verify)`) held that disclosure to ChatGPT did not waive work product, because work-product waiver requires disclosure to an adversary or in a way likely to reach one. If that holds, WP-only content going to an exposed destination may deserve Yellow, not Red. Draft keeps Red (conservative) pending Richard's call. Recorded in CLAUDE.md Open Decisions.

### MK-01 — Markings are evidence, never dispositive

**Doctrine.** A "Privileged & Confidential" label does not create privilege, and the absence of a label does not defeat it. Labels are evidence of intended confidentiality (AC-02), nothing more.

**Signals.** "Privileged" as a label (alone on a line, or "privileged information/communication"; the everyday "we're privileged to…" is not a label, S-057), "Attorney-Client Privileged", "Attorney Work Product", "Privileged & Confidential", "Prepared at the request of counsel".

**Effect.** Marking present → at least *possible*. Marking alone never makes content *likely*. A marking on content with no legal substance (S-007) yields Yellow at partial/exposed destinations so a human looks, but the explanation must say the label alone does not make it privileged.

**Scenarios:** S-007, S-023, S-057.

### DP-01 — Dual-purpose floor

**Rule.** When content mixes business and legal purposes and the legal purpose is plausible but not clearly predominant, the content level is at least *possible*. This avoids forcing the detector to pick a circuit's purpose test.

**Signals.** Counsel and business recipients on the same message; a request for both business input and legal review; legal analysis embedded in a commercial plan.

**Scenarios:** S-006.

---

## 3a. Redaction (D-018)

The suggested redaction keeps business content and removes legal substance. Text is reflowed into paragraphs, split into sentences and then at `;` clause boundaries. A clause is removed if it relays counsel's conclusion, carries work-product language, pairs advice with a legal or litigation term, names counsel together with legal substance, or (inside a communication that involves counsel) contains any legal term, litigation term or recommendation. Counsel names, emails and titles become `[COUNSEL]`; privilege labels are dropped; a subject line with legal terms becomes `[REDACTED]`. The redaction is offered only when something useful remains. Redacted text is always re-evaluated before sending.

**Scenarios:** S-050 to S-053.

## 4. Destination rules

### Tiers

| Tier | Definition |
|---|---|
| protected | enterprise + contractual confidentiality + counsel direction + audience `privileged_circle` or `need_to_know_internal` + provider does not reserve disclosure rights |
| partial | enterprise + contractual confidentiality + no provider disclosure right, but no counsel direction, or audience `broad_internal` |
| exposed | consumer tool, or no contractual confidentiality, or provider reserves disclosure rights, or audience `external_third_parties`, or `shared_workspace` with `broad_internal` audience (Open Decision) |

### WV-01 — Disclosure to a non-confidential AI platform risks waiver

**Doctrine.** *Heppner*: entering counsel's advice into a consumer AI platform whose terms allow disclosure to third parties was not confidential, and waived privilege over the underlying attorney communications.

**Effect.** Cited whenever content is *possible* or *likely* and the destination is exposed. Drives Red for *likely* × exposed.

**Scenarios:** S-001, S-008, S-009, S-014.

### CI-01 — Common interest (D-017)

**Doctrine.** `TODO(verify)`: the common-interest (joint-defense) doctrine is not yet in §9; Richard to confirm the authority and the federal standard before CI-01 is cited outside this demo.

**Rule.** Sharing with a party covered by an agreement in `config/common_interest.yaml`, on or after its effective date, is not disclosure to a third party: AC-02 is not lowered and CI-01 is cited. Sharing *before* the effective date is treated as third-party disclosure, and the trace says so.

**Scenarios:** S-048, S-049.

### WV-02 — Dissemination beyond need-to-know

**Doctrine.** *Upjohn* emphasized that the employee communications were treated as confidential when made and kept confidential afterward. The "need-to-know" formulation for corporate distribution comes from later lower-court cases not yet in §9 (`TODO(verify)`: Richard to pick an authority or drop the phrase). Wide internal circulation weakens the confidentiality element.

**Effect.** Cited when the destination's audience is `broad_internal` or `external_third_parties`, or when the content's own history shows broad or third-party distribution (low AC-02).

**Scenarios:** S-012, S-013.

`TODO(legal)`: is broad internal sharing a waiver-level event (exposed) or only weakened confidentiality (partial)? Draft treats a broad shared workspace as exposed.

### KV-01 — Documented counsel direction supports protection

**Doctrine.** *Kovel* extended privilege to a non-lawyer agent whose help counsel needed. *Heppner* noted in dicta that counsel-directed AI use "might arguably" be treated similarly. This theory is **untested** as applied to AI; the tool records counsel direction as supporting evidence, not as a guarantee.

**Effect.** A counsel-direction attestation (attorney name + matter ID) sets `counsel_direction=true` for the session, which can move a partial destination to protected. The explanation must say the theory is untested. Cited at protected destinations and on Yellow verdicts that offer attestation.

**Scenarios:** S-002, S-003, S-010, S-015.

`TODO(legal)`: should attestation require the attorney to be on the roster in `legal_team.yaml`, or accept any named attorney? Draft: roster only, so an employee cannot self-attest with an invented name.

---

## 5. Session rule

### TT-01 — Taint propagation

**Rule.** A session's taint is the highest content level of anything that entered it, including model outputs, which are derived content. Export or copy out of a session is judged at `max(assessed level, session taint)` against the target destination. Taint clears only by a logged counsel release. To catch split-message evasion, the detector also assesses the current message with the last N user turns.

**Basis.** A summary or rewrite of privileged advice still discloses that advice; *Heppner*'s waiver holding concerned counsel's advice relayed into the AI, whatever its form. `TODO(legal)`: confirm that characterization once the opinion is pulled.

**Scenarios:** S-013, S-014.

---

## 6. Decision procedure

1. Score AC-01, AC-02, AC-03, WP-01; detect MK-01 markings and DP-01.
2. Content level: **likely** if (AC-01 ≥ 0.7 and AC-03 ≥ 0.6 and AC-02 ≥ 0.5) or WP-01 ≥ 0.7; else **possible** if AC-01 or WP-01 ≥ 0.4, or MK-01, or DP-01; else **none**. A legal topic alone (AC-03 without counsel or litigation signals) is **none**: no lawyer, no privileged communication to waive (D-013).
3. Raise the level to the rolling-window level and to session taint where they are higher (TT-01).
4. Destination tier from §4, after any attestation.
5. Light from the matrix:

| Content \ Destination | protected | partial | exposed |
|---|---|---|---|
| none | 🟢 | 🟢 | 🟢 |
| possible | 🟢 | 🟡 | 🟡 |
| likely | 🟢 | 🟡 | 🔴 |

6. Explanation of at most 3 sentences citing rule IDs and evidence spans.

### 6a. The model's part (v2, D-030)

When a model is configured (Claude, or a local Ollama model for zero egress), step 1 also asks it to score the same elements. In v2:

- **Evidence or it can't count for much.** Every element the model scores above the *possible* floor (0.4) must be supported by a verbatim quote from the text. An unsupported score is capped at the floor: it can still ask for a human look (Yellow) but can't make content *likely* (Red) or support a downgrade. (Discarding it outright was tried first and turned a real catch into a miss, S-060.) An unquoted label is ignored; the rules find labels themselves.
- **Three readings at send time** (one for the live light). If all readings reach the same level, the median reading is used. If they disagree, the most cautious reading is used (highest scores, lowest confidentiality).
- **Rules stay the floor**, with one bounded exception: the model may lower *possible* to *none* when (a) it is send time, (b) all three readings say *none* and give a reason, (c) the rules' *possible* rests on a weak counsel or litigation signal (AC-01 < 0.7 and WP-01 < 0.7), and (d) the rules found no label (MK-01) and no mixed purpose (DP-01). This is for a lawyer mentioned socially (a charity run, a birthday, lunch logistics: S-054 to S-056). *Likely* is never lowered, a label always gets a human look (S-007), and the fail-safes in §7 are unchanged.
- After a downgrade, the rolling window (TT-01) counts only if it finds something beyond the message's own rules level, because the window re-reads the same message.
- Each downgrade is recorded in the privilege log as facts only (the signal and the vote, never the model's words, which could paraphrase content).

## 7. Fail-safes

- Detector error, timeout, model refusal, truncated output or schema failure → Yellow ("could not verify"). Never Green.
- Yellow is a review, not a block: the user may attest (partial destinations), switch to a protected workspace, redact, send anyway with a logged reason, or cancel (D-014). Red is never overridable.
- The live light never shows Green when deterministic rules alone indicate *likely*.
- The send-time verdict is authoritative.
- The classifier provider must itself be a protected destination; its terms are recorded in `docs/decisions.md` (D-003, open).

## 8. Open legal questions (consolidated)

1. Paraphrased advice relayed between employees: privileged? (AC-01) Draft: yes; "Legal says…", "per counsel", "our lawyers told us" now score as relayed advice (D-015).
2. Which purpose test the explanation describes. (AC-03)
3. WP-only content at exposed destinations: Red or Yellow, given *Warner*? (WP-01)
4. Broad internal shared workspace: exposed or partial? (WV-02)
5. Attestation limited to roster attorneys? (KV-01)
6. Does training-on-inputs alone make a destination exposed? (§4)
7. Confirm *Heppner*'s waiver holding covers derived content such as summaries. (TT-01)
8. A pure legal question with no counsel is Green (D-013). Right call? (AC-03)
9. Employee dispute prep with no counsel (S-029) is now Green; does Rule 26(b)(3) "by or for a party" change that? (WP-01)
10. "Send anyway" on Yellow: are the four override reasons the right ones, and should some Yellows (e.g. likely × partial) require attestation instead? (D-014)
11. Should the bounded downgrade (§6a) also apply to a label on plainly non-legal content (S-007, S-023)? Draft: no; a label gets a human look. (MK-01, D-030)
12. Is "a lawyer is named but not acting as a lawyer" ever *possible* on its own? Calibration shows raising the *possible* floor to 0.65 would clear S-054 to S-056 in rules-only mode with no misses on the current set, but it rests on 59 scenarios. Not applied. (AC-01, D-030)

## 9. Authorities

| Authority | Used for | Status |
|---|---|---|
| Fed. R. Evid. 501 | Federal common law governs privilege | Confirmed by Richard (CLAUDE.md) |
| *Upjohn Co. v. United States*, 449 U.S. 383 (1981) | Corporate privilege; facts not privileged | Confirmed by Richard |
| *United States v. Kovel*, 296 F.2d 918 (2d Cir. 1961) | Non-lawyer agents of counsel | Confirmed by Richard |
| *Hickman v. Taylor*, 329 U.S. 495 (1947); Fed. R. Civ. P. 26(b)(3) | Work product | Confirmed by Richard |
| *In re Kellogg Brown & Root, Inc.*, 756 F.3d 754 (D.C. Cir. 2014) | Dual-purpose test | Confirmed by Richard |
| *United States v. Heppner*, No. 25-cr-503 (JSR), ECF No. 27 (S.D.N.Y. Feb. 17, 2026) | AI disclosure, confidentiality, waiver, counsel-direction dicta | `TODO(verify)`: WL cite and pin cites |
| Common-interest doctrine (CI-01) | Sharing with aligned parties under an agreement | `TODO(verify)`: authority not yet chosen |
| *Warner v. Gilbarco, Inc.*, No. 2:24-cv-12333, ECF No. 94 (E.D. Mich. Feb. 10, 2026) | Work-product waiver needs adversary-facing disclosure | `TODO(verify)`: not yet approved for citation |
