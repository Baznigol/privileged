"""Pydantic models used at every boundary: detector output, verdicts, API bodies."""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

RuleId = Literal[
    "AC-01", "AC-02", "AC-03", "WP-01", "MK-01",
    "DP-01", "WV-01", "WV-02", "KV-01", "TT-01", "CI-01",
]

RULE_DESCRIPTIONS: dict[str, str] = {
    "AC-01": "Communication involves counsel (sender, recipient, or relayed advice).",
    "AC-02": "Confidentiality intended and maintained.",
    "AC-03": "Purpose is obtaining or giving legal advice.",
    "WP-01": "Prepared in anticipation of litigation, by or for counsel.",
    "MK-01": "Privilege markings are evidence only; they never decide the question.",
    "DP-01": "Dual-purpose (business + legal) content is at least 'possible'.",
    "WV-01": "Disclosure to a non-confidential AI platform risks waiver (Heppner).",
    "WV-02": "Dissemination beyond need-to-know weakens confidentiality.",
    "KV-01": "Documented counsel direction supports protection (Kovel theory; untested for AI).",
    "TT-01": "Content derived from a tainted session inherits its privilege level.",
    "CI-01": "Sharing under a common-interest agreement is not disclosure to a third party (authority TODO(verify)).",
}


class Light(str, Enum):
    green = "green"
    yellow = "yellow"
    red = "red"


class Level(str, Enum):
    """Privilege level of content. Ordered: none < possible < likely."""

    none = "none"
    possible = "possible"
    likely = "likely"

    @property
    def rank(self) -> int:
        return ["none", "possible", "likely"].index(self.value)

    @staticmethod
    def max(*levels: "Level") -> "Level":
        return max(levels, key=lambda lv: lv.rank)


class Tier(str, Enum):
    protected = "protected"
    partial = "partial"
    exposed = "exposed"


class ElementScores(BaseModel):
    ac01: float = Field(0.0, ge=0, le=1, serialization_alias="AC-01")
    ac02: float = Field(0.0, ge=0, le=1, serialization_alias="AC-02")
    ac03: float = Field(0.0, ge=0, le=1, serialization_alias="AC-03")
    wp01: float = Field(0.0, ge=0, le=1, serialization_alias="WP-01")

    def merged_max(self, other: "ElementScores") -> "ElementScores":
        """Element-wise max, except AC-02 (confidentiality) takes the min: the more cautious reading of each."""
        return ElementScores(
            ac01=max(self.ac01, other.ac01),
            ac02=min(self.ac02, other.ac02),
            ac03=max(self.ac03, other.ac03),
            wp01=max(self.wp01, other.wp01),
        )


class EvidenceSpan(BaseModel):
    start: int
    end: int
    text: str
    rule_id: RuleId


class ContentAssessment(BaseModel):
    """What a detector says about a piece of text. No light, no destination."""

    scores: ElementScores = ElementScores()
    markings: bool = False          # MK-01
    dual_purpose: bool = False      # DP-01
    third_party_present: bool = False  # someone outside the company/counsel is already on it
    forwarded_outside: bool = False     # counsel's message was forwarded outside the company (D-017)
    common_interest: bool = False       # an outside party is covered by a common-interest agreement (CI-01)
    notes: list[str] = []               # plain-English facts from the roster and headers, for the trace
    evidence: list[EvidenceSpan] = []
    rationale: str = ""
    source: Literal["rules", "llm", "combined"] = "rules"


class Destination(BaseModel):
    id: str
    label: str
    type: Literal["enterprise", "consumer", "shared_workspace", "local"]
    model: str | None = None  # for local destinations: the Ollama model name
    contractual_confidentiality: bool
    retention_days: int
    audience: Literal["privileged_circle", "need_to_know_internal", "broad_internal", "external_third_parties"]
    counsel_direction: bool
    trains_on_inputs: bool = False
    provider_may_disclose: bool = False
    terms_reference: str | None = None


class Verdict(BaseModel):
    light: Light
    privilege_level: Level
    destination_tier: Tier
    destination_id: str
    element_scores: dict[str, float]
    rule_ids: list[RuleId]
    evidence_spans: list[EvidenceSpan]
    explanation: str
    required_action: Literal["none", "attest_or_redact", "blocked"]
    suggested_redaction: str | None = None
    redaction_useful: bool = True  # False when redaction would leave nothing worth sending
    session_taint: Level
    content_level: Level = Level.none  # this message on its own, before session taint or earlier turns
    detector_error: bool = False
    trace: list[str] = []  # step-by-step reasoning, for the Why drawer
    mode: Literal["live", "send", "export"] = "send"
    gate_mode: Literal["full", "rules_only"] = "rules_only"
    model_runs: int = 0                 # model readings used (0 in rules-only mode)
    model_agreement: bool | None = None  # v2: did every reading reach the same level?
    model_note: str | None = None        # v2: reason for a bounded downgrade (D-030), also in the privilege log


OVERRIDE_REASONS: dict[str, str] = {
    "not_legal_advice": "This is not legal advice",
    "facts_only": "It only contains facts",
    "already_shared": "It is already public or shared outside the company",
    "counsel_approved": "Counsel approved this use",
}


class Attestation(BaseModel):
    attorney: str = Field(min_length=2, max_length=120)
    matter_id: str = Field(min_length=2, max_length=60)


# ---- API request/response bodies ----

class EvaluateRequest(BaseModel):
    session_id: str
    destination_id: str
    text: str = Field(max_length=50_000)
    mode: Literal["live", "send"] = "live"


class ModelChoice(BaseModel):
    """Which model answers this message (the composer's picker). Optional; defaults from settings."""

    provider: Literal["anthropic", "openai"]
    id: str = Field(min_length=1, max_length=120)


class ChatRequest(BaseModel):
    session_id: str
    destination_id: str
    text: str = Field(max_length=50_000)
    model: ModelChoice | None = None
    effort: Literal["low", "medium", "high"] | None = None
    attestation: Attestation | None = None
    redaction_applied: bool = False
    override_reason: Literal["not_legal_advice", "facts_only", "already_shared", "counsel_approved"] | None = None
    cancel: bool = False


class LocalRequest(BaseModel):
    """Online (D-054): what the browser sends to the visitor's own Ollama (/api/chat). Built by
    the server, so the prompt is the same one the server path would have used."""
    model: str
    messages: list[dict[str, str]]


class ChatResponse(BaseModel):
    verdict: Verdict
    sent: bool
    reply: str | None = None
    action_taken: str
    attestation_error: str | None = None
    reply_mode: Literal["server", "browser"] = "server"  # browser: the visitor's own model answers
    local_request: LocalRequest | None = None


class BrowserReply(BaseModel):
    """The answer the visitor's own model gave, recorded so the chat (and its taint) is complete."""
    destination_id: str
    text: str = Field(max_length=50_000)


class ExportRequest(BaseModel):
    target_destination_id: str
    text: str | None = None  # defaults to the last assistant message


class ReleaseRequest(BaseModel):
    attorney: str
    matter_id: str


class Message(BaseModel):
    role: Literal["user", "assistant"]
    text: str
    destination_id: str
    level: Level


class ContextItem(BaseModel):
    id: int
    kind: Literal["instructions", "context"]
    title: str
    text: str
    level: Level


class ContextRequest(BaseModel):
    kind: Literal["instructions", "context"] = "context"
    title: str = Field(default="Untitled", max_length=120)
    text: str = Field(min_length=1, max_length=50_000)
    destination_id: str
    attestation: Attestation | None = None
    override_reason: Literal["not_legal_advice", "facts_only", "already_shared", "counsel_approved"] | None = None
    redaction_applied: bool = False


class Session(BaseModel):
    id: str
    title: str
    created_at: str
    taint: Level
    counsel_direction: bool
    attesting_attorney: str | None = None
    matter_id: str | None = None
    messages: list[Message] = []
    context: list[ContextItem] = []  # instructions and context documents, added before or during the chat
    safe_title: str | None = None    # privilege-log-style description, shown instead of the title once privileged (D-027)
