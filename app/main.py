"""FastAPI app: the gate's API plus the chat test bench (web/)."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from app import audit, gate, taint
from app.config import ROOT, get_legal_team, get_settings
from app.destinations import all_destinations, get_destination, tier_for
from app.models import (
    OVERRIDE_REASONS,
    ContextRequest,
    RULE_DESCRIPTIONS,
    ChatRequest,
    ChatResponse,
    EvaluateRequest,
    ExportRequest,
    Level,
    Light,
    ReleaseRequest,
    Session,
    Verdict,
)
from app.providers import model_label
from app.providers import reply as provider_reply

app = FastAPI(title="Privileged")
WEB_DIR = ROOT / "web"


@app.middleware("http")
async def revalidate_static(request, call_next):
    """Browsers revalidate the test bench files on each load, so UI updates show up without a hard refresh."""
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


def _session_or_404(session_id: str) -> Session:
    try:
        return taint.get_session(session_id)
    except KeyError:
        raise HTTPException(404, "Unknown session")


def _check_destination(destination_id: str) -> None:
    try:
        get_destination(destination_id)
    except KeyError:
        raise HTTPException(404, "Unknown destination")


def _attorneys() -> list[str]:
    """Attorneys who can attest today: current attorney role only (not legal staff, not former)."""
    from app.detector.people import load_roster

    return [p.name for p in load_roster().people if (r := p.role_at(None)) and r.role == "attorney"]


def _matters() -> list[str]:
    return [m["id"] for m in get_legal_team().get("matters", [])]


def _validate_attestation(attorney: str, matter_id: str) -> str | None:
    """KV-01: only roster attorneys and known matters (rulebook TODO(legal) #5 default)."""
    if attorney.strip().lower() not in {n.lower() for n in _attorneys()}:
        return f"\"{attorney}\" is not on the counsel roster. Only a listed attorney can attest."
    if matter_id.strip().upper() not in {m.upper() for m in _matters()}:
        return f"Matter \"{matter_id}\" was not found."
    return None


def _evaluate_in_session(session: Session, destination_id: str, text: str, mode: str) -> Verdict:
    return gate.evaluate(
        text=text,
        destination_id=destination_id,
        session_taint=session.taint,
        counsel_direction=session.counsel_direction,
        history_user_turns=taint.recent_user_turns(session, 10),
        mode=mode,
    )


# ---- API ----

@app.get("/api/config")
def config() -> dict:
    settings = get_settings()
    return {
        "gate_mode": "full" if settings.llm_enabled else "rules_only",
        "chat_live": bool(settings.anthropic_api_key),
        "attorneys": _attorneys(),
        "matters": get_legal_team().get("matters", []),
        "rules": RULE_DESCRIPTIONS,
        "override_reasons": OVERRIDE_REASONS,
        "company": get_legal_team()["company"],
    }


@app.get("/api/destinations")
def destinations() -> list[dict]:
    """Configured profiles plus local Ollama models detected on this machine."""
    return [{**d.model_dump(), "tier": tier_for(d).value, "model_label": model_label(d)} for d in all_destinations().values()]


@app.post("/api/sessions")
def create_session() -> Session:
    return taint.create_session()


@app.get("/api/sessions")
def list_sessions() -> list[Session]:
    return taint.list_sessions()


@app.get("/api/sessions/{session_id}")
def get_session(session_id: str) -> Session:
    return _session_or_404(session_id)


@app.delete("/api/sessions/{session_id}")
def delete_session(session_id: str) -> dict:
    """Delete a chat. Its privilege-log entries stay: the log is the record, and holds no text."""
    session = _session_or_404(session_id)
    audit.log(session_id=session.id, destination_id="-", verdict=None, action_taken="chat_deleted",
              text=f"deleted:{session.id}", light=session.taint.value)
    taint.delete_session(session.id)
    return {"deleted": session.id}


@app.post("/api/evaluate")
def evaluate(req: EvaluateRequest) -> Verdict:
    session = _session_or_404(req.session_id)
    _check_destination(req.destination_id)
    return _evaluate_in_session(session, req.destination_id, req.text, req.mode)


@app.post("/api/compare")
def compare(req: EvaluateRequest) -> list[dict]:
    """How this message would fare at every destination (for teaching; one assessment, no extra model calls)."""
    session = _session_or_404(req.session_id)
    verdicts = gate.compare(
        text=req.text,
        session_taint=session.taint,
        counsel_direction=session.counsel_direction,
        history_user_turns=taint.recent_user_turns(session, 10),
    )
    labels = {d.id: d.label for d in all_destinations().values()}
    return [{"destination_id": v.destination_id, "label": labels[v.destination_id], "tier": v.destination_tier.value,
             "light": v.light.value, "level": v.privilege_level.value} for v in verdicts]


@app.post("/api/chat")
def chat(req: ChatRequest) -> ChatResponse:
    session = _session_or_404(req.session_id)
    _check_destination(req.destination_id)
    attestation_error = None

    if req.cancel:
        verdict = _evaluate_in_session(session, req.destination_id, req.text, "send")
        audit.log(session_id=session.id, destination_id=req.destination_id, verdict=verdict,
                  action_taken="cancelled", text=req.text)
        return ChatResponse(verdict=verdict, sent=False, action_taken="cancelled")

    if req.attestation:
        attestation_error = _validate_attestation(req.attestation.attorney, req.attestation.matter_id)
        if attestation_error is None:
            taint.set_counsel_direction(session.id, req.attestation.attorney.strip(), req.attestation.matter_id.strip().upper())
            session = taint.get_session(session.id)

    verdict = _evaluate_in_session(session, req.destination_id, req.text, "send")

    # Yellow can proceed after a redaction or an explicit, logged override; Red never can.
    yellow_cleared = verdict.light == Light.yellow and (req.redaction_applied or req.override_reason)
    if verdict.light == Light.green or yellow_cleared:
        action = "sent"
        if req.attestation and attestation_error is None:
            action = "attested_sent"
        elif req.redaction_applied:
            action = "redacted_sent"
        elif req.override_reason and verdict.light == Light.yellow:
            action = "override_sent"
    elif verdict.light == Light.yellow:
        action = "held"
    else:
        action = "blocked"

    audit.log(
        session_id=session.id,
        destination_id=req.destination_id,
        verdict=verdict,
        action_taken=action,
        text=req.text,
        attesting_attorney=session.attesting_attorney,
        matter_id=session.matter_id,
        redaction_applied=req.redaction_applied,
        override_reason=req.override_reason if action == "override_sent" else None,
    )

    if not action.endswith("sent"):
        return ChatResponse(verdict=verdict, sent=False, action_taken=action, attestation_error=attestation_error)

    dest = get_destination(req.destination_id)
    answer = provider_reply(session.messages, req.text, dest, session.context)
    taint.add_message(session.id, "user", req.text, req.destination_id, verdict.privilege_level)
    taint.add_message(session.id, "assistant", answer, req.destination_id, Level.none)
    verdict.session_taint = taint.get_session(session.id).taint
    return ChatResponse(verdict=verdict, sent=True, reply=answer, action_taken=action, attestation_error=attestation_error)


@app.post("/api/sessions/{session_id}/context")
def add_context(session_id: str, req: ContextRequest) -> dict:
    """Instructions or a context document, gated like a message: it will reach the model with every turn."""
    session = _session_or_404(session_id)
    _check_destination(req.destination_id)
    attestation_error = None
    if req.attestation:
        attestation_error = _validate_attestation(req.attestation.attorney, req.attestation.matter_id)
        if attestation_error is None:
            taint.set_counsel_direction(session.id, req.attestation.attorney.strip(), req.attestation.matter_id.strip().upper())
            session = taint.get_session(session.id)
    verdict = _evaluate_in_session(session, req.destination_id, req.text, "send")
    cleared = verdict.light == Light.green or (verdict.light == Light.yellow and (req.redaction_applied or req.override_reason))
    action = ("context_added" if cleared else "context_held" if verdict.light == Light.yellow else "context_blocked")
    if cleared and req.override_reason and verdict.light == Light.yellow:
        action = "context_override_added"
    audit.log(session_id=session.id, destination_id=req.destination_id, verdict=verdict, action_taken=action,
              text=req.text, attesting_attorney=session.attesting_attorney, matter_id=session.matter_id,
              redaction_applied=req.redaction_applied,
              override_reason=req.override_reason if action == "context_override_added" else None)
    if cleared:
        title = req.title.strip() or ("Instructions" if req.kind == "instructions" else "Untitled")
        taint.add_context(session.id, req.kind, title, req.text, gate.turn_level(req.text, []), verdict.privilege_level)
    return {"verdict": verdict, "added": cleared, "action_taken": action, "attestation_error": attestation_error,
            "session": taint.get_session(session.id)}


@app.delete("/api/sessions/{session_id}/context/{item_id}")
def remove_context(session_id: str, item_id: int) -> Session:
    session = _session_or_404(session_id)
    if not taint.remove_context(session.id, item_id):
        raise HTTPException(404, "Unknown context item")
    audit.log(session_id=session.id, destination_id="-", verdict=None, action_taken="context_removed",
              text=f"context:{item_id}", light=session.taint.value)
    return taint.get_session(session.id)


@app.post("/api/sessions/{session_id}/export")
def export(session_id: str, req: ExportRequest) -> dict:
    session = _session_or_404(session_id)
    _check_destination(req.target_destination_id)
    text = req.text
    if text is None:
        assistant = [m.text for m in session.messages if m.role == "assistant"]
        if not assistant:
            raise HTTPException(400, "Nothing to export yet")
        text = assistant[-1]
    # Counsel direction belongs to this session's destination, not to the export target.
    verdict = gate.evaluate(
        text=text,
        destination_id=req.target_destination_id,
        session_taint=session.taint,
        counsel_direction=False,
        history_user_turns=[],
        mode="export",
    )
    allowed = verdict.light == Light.green
    action = "export_allowed" if allowed else ("export_held" if verdict.light == Light.yellow else "export_blocked")
    audit.log(session_id=session.id, destination_id=req.target_destination_id, verdict=verdict,
              action_taken=action, text=text)
    return {"verdict": verdict, "allowed": allowed, "action_taken": action}


@app.post("/api/sessions/{session_id}/release")
def release(session_id: str, req: ReleaseRequest) -> Session:
    session = _session_or_404(session_id)
    error = _validate_attestation(req.attorney, req.matter_id)
    if error:
        raise HTTPException(400, error)
    taint.release_taint(session.id)
    audit.log(session_id=session.id, destination_id="-", verdict=None, action_taken="counsel_release",
              text=f"release:{session.id}", attesting_attorney=req.attorney, matter_id=req.matter_id,
              light=session.taint.value)
    return taint.get_session(session.id)


@app.get("/api/scenarios")
def scenarios() -> list[dict]:
    """The eval scenarios, so the test bench can replay any of them in one click."""
    from evals.run_evals import CATEGORY_NAMES, load_scenarios

    return [
        {
            "id": s["id"],
            "title": s["title"],
            "category": s.get("category"),
            "category_name": CATEGORY_NAMES.get(s.get("category"), ""),
            "destination": s["destination"],
            "expected_light": s["expected_light"],
            "expected_light_after": s.get("expected_light_after"),
            "expected_rules": s.get("expected_rules") or [],
            "action": s.get("action", "send"),
            "export_target": s.get("export_target"),
            "history_turns": len(s.get("session_history") or []),
            "notes": s.get("notes", ""),
            "input": s["input"],
        }
        for s in load_scenarios()
    ]


@app.post("/api/scenarios/{scenario_id}/load")
def load_scenario(scenario_id: str) -> dict:
    """Create a fresh session seeded with the scenario's prior turns; the client then runs the input."""
    from evals.run_evals import load_scenarios

    match = [s for s in load_scenarios() if s["id"] == scenario_id]
    if not match:
        raise HTTPException(404, "Unknown scenario")
    s = match[0]
    session = taint.create_session(title=f"{s['id']}: {s['title']}"[:60])
    prior: list[str] = []
    for turn in s.get("session_history") or []:
        level = gate.turn_level(turn["text"], prior) if turn["role"] == "user" else Level.none
        taint.add_message(session.id, turn["role"], turn["text"], turn["destination"], level)
        if turn["role"] == "user":
            prior.append(turn["text"])
    return {
        "session": taint.get_session(session.id),
        "input": s["input"],
        "destination": s["destination"],
        "action": s.get("action", "send"),
        "export_target": s.get("export_target"),
        "attestation": s.get("attestation"),
        "expected_light": s["expected_light"],
        "expected_light_after": s.get("expected_light_after"),
        "notes": s.get("notes", ""),
    }


@app.get("/api/audit")
def audit_rows() -> list[dict]:
    return audit.rows()


@app.get("/api/audit.csv", response_class=PlainTextResponse)
def audit_csv() -> PlainTextResponse:
    return PlainTextResponse(
        audit.to_csv(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=privilege_log.csv"},
    )


# ---- Test bench ----

app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")
