"""FastAPI app: the gate's API plus the chat test bench (web/)."""

from __future__ import annotations

from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from app import ai_settings, audit, demo, roster_admin, gate, reviews, taint
from app.config import ROOT, get_legal_team, get_settings
from app.destinations import all_destinations, get_destination, tier_for
from app.models import (
    OVERRIDE_REASONS,
    Attestation,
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
from app.users import SESSION_COOKIE, current_user, require_attorney, sign_in, sign_out, users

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


def _require_self_attestation(user: dict, attorney: str, action: str) -> None:
    """Only an attorney may confirm or release, and only in their own name."""
    require_attorney(user, action)
    if attorney.strip().lower() != user["name"].lower():
        raise HTTPException(403, "Attorneys confirm in their own name.")


class ReviewCreate(BaseModel):
    kind: Literal["message", "release"]
    session_id: str
    destination_id: str | None = None
    text: str = Field(default="", max_length=50_000)
    note: str | None = Field(default=None, max_length=1000)
    assigned_to: str | None = None


class KeyRequest(BaseModel):
    provider: Literal["anthropic", "openai"]
    key: str = Field(min_length=1, max_length=400)
    model: str | None = Field(default=None, max_length=100)


class ChatProviderRequest(BaseModel):
    provider: Literal["anthropic", "openai", "simulated"]


class ChatModelRequest(BaseModel):
    provider: Literal["anthropic", "openai"]
    model: str = Field(min_length=1, max_length=120)


class OllamaRequest(BaseModel):
    url: str = Field(min_length=1, max_length=200)


class LoginRequest(BaseModel):
    login: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=1, max_length=200)


class PersonCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=120)
    kind: Literal["attorney", "outside_counsel", "legal_staff", "business"]
    email: str | None = Field(default=None, max_length=200)
    firm: str | None = Field(default=None, max_length=120)
    start: str | None = None


class PersonLeave(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    end: str | None = None


class ReviewDecision(BaseModel):
    decision: Literal["approve", "decline", "reviewed"]
    matter_id: str | None = None
    note: str | None = Field(default=None, max_length=1000)


# ---- API ----

@app.get("/api/config")
def config() -> dict:
    settings = get_settings()
    return {
        "gate_mode": "full" if settings.llm_enabled else "rules_only",
        "chat_live": ai_settings.effective_chat_provider() != "simulated",
        "attorneys": _attorneys(),
        "matters": get_legal_team().get("matters", []),
        "rules": RULE_DESCRIPTIONS,
        "override_reasons": OVERRIDE_REASONS,
        "company": get_legal_team()["company"],
        "users": users(),
        "ai": ai_settings.status(),
        "demo_mode": settings.demo_mode,
    }


@app.post("/api/demo/reset")
def demo_reset() -> dict:
    """Wipe the recording instance back to a fresh start. Refused outside demo mode."""
    if not get_settings().demo_mode:
        raise HTTPException(404, "Not found")
    demo.reset()
    return {"ok": True}


def _ai_change(request: Request, fn, *args, **kwargs) -> dict:
    """Every AI-settings change: attorneys only, and a clear message when a value is refused."""
    require_attorney(current_user(request), "change the AI model settings")
    try:
        return fn(*args, **kwargs)
    except ai_settings.SettingsError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/settings/ai")
def get_ai_settings() -> dict:
    return ai_settings.status()


@app.put("/api/settings/ai/key")
def set_ai_key(req: KeyRequest, request: Request) -> dict:
    return _ai_change(request, ai_settings.save_key, req.provider, req.key, model=req.model)


@app.delete("/api/settings/ai/key/{provider}")
def remove_ai_key(provider: str, request: Request) -> dict:
    return _ai_change(request, ai_settings.remove_key, provider)


@app.put("/api/settings/ai/chat-provider")
def set_chat_provider(req: ChatProviderRequest, request: Request) -> dict:
    return _ai_change(request, ai_settings.set_chat_provider, req.provider)


@app.get("/api/settings/ai/models")
def list_ai_models(refresh: bool = False) -> dict:
    """The models each saved key can use. Lists only; never returns a key."""
    return ai_settings.models_by_provider(refresh=refresh)


@app.put("/api/settings/ai/chat-model")
def set_chat_model(req: ChatModelRequest, request: Request) -> dict:
    return _ai_change(request, ai_settings.set_chat_model, req.provider, req.model)


@app.put("/api/settings/ai/ollama")
def set_ollama(req: OllamaRequest, request: Request) -> dict:
    return _ai_change(request, ai_settings.set_ollama_url, req.url)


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
    reviews.delete_for_session(session.id)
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


def _check_model_choice(req: ChatRequest) -> None:
    """A model picked in the composer must be one the saved key can use."""
    if req.model is None:
        return
    try:
        ids = {m["id"] for m in ai_settings.available_models(req.model.provider)}
    except ai_settings.SettingsError as exc:
        raise HTTPException(400, str(exc))
    if req.model.id not in ids:
        raise HTTPException(400, f"{req.model.id} isn't available with the saved key.")


def _process_chat(req: ChatRequest, user: dict) -> ChatResponse:
    """One send through the gate. Used by the chat endpoint and by approved review requests."""
    _check_model_choice(req)
    session = _session_or_404(req.session_id)
    _check_destination(req.destination_id)
    attestation_error = None

    if req.cancel:
        verdict = _evaluate_in_session(session, req.destination_id, req.text, "send")
        audit.log(session_id=session.id, destination_id=req.destination_id, verdict=verdict,
                  action_taken="cancelled", text=req.text)
        return ChatResponse(verdict=verdict, sent=False, action_taken="cancelled")

    if req.attestation:
        _require_self_attestation(user, req.attestation.attorney, "confirm counsel direction")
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

    # An employee's "send anyway" goes to counsel for review after the fact.
    if action == "override_sent" and user["role"] != "attorney":
        reviews.create(kind="override", session_id=session.id, requester=user["name"], destination_id=req.destination_id,
                       light=verdict.light.value, text=req.text, reason=OVERRIDE_REASONS.get(req.override_reason, req.override_reason))

    dest = get_destination(req.destination_id)
    answer = provider_reply(session.messages, req.text, dest, session.context, model=req.model, effort=req.effort)
    taint.add_message(session.id, "user", req.text, req.destination_id, verdict.privilege_level)
    taint.add_message(session.id, "assistant", answer, req.destination_id, Level.none)
    verdict.session_taint = taint.get_session(session.id).taint
    return ChatResponse(verdict=verdict, sent=True, reply=answer, action_taken=action, attestation_error=attestation_error)


@app.post("/api/chat")
def chat(req: ChatRequest, request: Request) -> ChatResponse:
    return _process_chat(req, current_user(request))


@app.get("/api/me")
def me(request: Request) -> dict:
    return current_user(request)


@app.post("/api/login")
def login(req: LoginRequest, response: Response) -> dict:
    user, token = sign_in(req.login, req.password)
    # HttpOnly: page scripts can't read it. SameSite=Lax: other sites can't send it with their requests.
    response.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax", max_age=12 * 3600, path="/")
    return user


@app.post("/api/logout")
def logout(request: Request, response: Response) -> dict:
    sign_out(request.cookies.get(SESSION_COOKIE))
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@app.get("/api/people")
def list_people() -> list[dict]:
    return roster_admin.list_people()


@app.post("/api/people")
def add_person(req: PersonCreate, request: Request) -> dict:
    require_attorney(current_user(request), "add people to the roster")
    try:
        return roster_admin.add_person(**req.model_dump())
    except (roster_admin.RosterError, ValueError) as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/people/leave")
def person_left(req: PersonLeave, request: Request) -> dict:
    user = current_user(request)
    require_attorney(user, "change the roster")
    try:
        return roster_admin.mark_left(req.name, end=req.end, by=user["name"])
    except (roster_admin.RosterError, ValueError) as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/reviews")
def create_review(req: ReviewCreate, request: Request) -> dict:
    """An employee asks a lawyer to review a held message, or to release a chat."""
    user = current_user(request)
    session = _session_or_404(req.session_id)
    light = None
    if req.kind == "message":
        if not req.destination_id or not req.text.strip():
            raise HTTPException(400, "A message review needs the message and its destination.")
        _check_destination(req.destination_id)
        light = _evaluate_in_session(session, req.destination_id, req.text, "send").light.value
    if req.assigned_to and req.assigned_to.lower() not in {n.lower() for n in _attorneys()}:
        raise HTTPException(400, f"{req.assigned_to} is not an attorney.")
    item = reviews.create(kind=req.kind, session_id=session.id, requester=user["name"], assigned_to=req.assigned_to,
                          destination_id=req.destination_id, light=light, text=req.text, reason=req.note)
    audit.log(session_id=session.id, destination_id=req.destination_id or "-", verdict=None, action_taken=f"review_requested_{req.kind}",
              text=req.text or f"release:{session.id}", light=light or session.taint.value)
    return item


@app.get("/api/reviews")
def list_reviews(request: Request) -> list[dict]:
    return reviews.list_for(current_user(request))


@app.post("/api/reviews/{review_id}/decide")
def decide_review(review_id: int, req: ReviewDecision, request: Request) -> dict:
    user = current_user(request)
    require_attorney(user, "decide reviews")
    try:
        item = reviews.get(review_id)
    except KeyError:
        raise HTTPException(404, "Unknown review")
    if item["status"] != "pending":
        raise HTTPException(409, "Already decided")
    result = None
    if req.decision == "approve" and item["kind"] in ("message", "release"):
        if not req.matter_id or (err := _validate_attestation(user["name"], req.matter_id)):
            raise HTTPException(400, "Choose the matter you're approving this under.")
    if req.decision == "approve" and item["kind"] == "message":
        # Approving confirms counsel direction for the chat, then sends the message through the same gate.
        result = _process_chat(ChatRequest(session_id=item["session_id"], destination_id=item["destination_id"], text=item["text"],
                                           attestation=Attestation(attorney=user["name"], matter_id=req.matter_id)), user)
        note = req.note or ("Approved and sent." if result.sent else f"Approved, but it was not sent: {result.verdict.explanation}")
        item = reviews.decide(review_id, status="approved", reviewer=user["name"], matter_id=req.matter_id, note=note)
    elif req.decision == "approve" and item["kind"] == "release":
        session = _session_or_404(item["session_id"])
        taint.release_taint(session.id)
        audit.log(session_id=session.id, destination_id="-", verdict=None, action_taken="counsel_release",
                  text=f"release:{session.id}", attesting_attorney=user["name"], matter_id=req.matter_id, light=session.taint.value)
        item = reviews.decide(review_id, status="approved", reviewer=user["name"], matter_id=req.matter_id, note=req.note or "Released.")
    elif req.decision == "reviewed" and item["kind"] == "override":
        item = reviews.decide(review_id, status="reviewed", reviewer=user["name"], matter_id=None, note=req.note)
    elif req.decision == "decline":
        item = reviews.decide(review_id, status="declined", reviewer=user["name"], matter_id=None, note=req.note)
    else:
        raise HTTPException(400, f"Can't {req.decision} a {item['kind']} review.")
    audit.log(session_id=item["session_id"], destination_id=item["destination_id"] or "-", verdict=None,
              action_taken=f"review_{item['status']}", text=item["text"] or f"review:{review_id}",
              attesting_attorney=user["name"], matter_id=item["matter_id"], light=item["light"] or "n/a")
    return {"review": item, "sent": bool(result and result.sent)}


@app.post("/api/sessions/{session_id}/context")
def add_context(session_id: str, req: ContextRequest, request: Request) -> dict:
    """Instructions or a context document, gated like a message: it will reach the model with every turn."""
    session = _session_or_404(session_id)
    _check_destination(req.destination_id)
    attestation_error = None
    if req.attestation:
        _require_self_attestation(current_user(request), req.attestation.attorney, "confirm counsel direction")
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
def release(session_id: str, req: ReleaseRequest, request: Request) -> Session:
    session = _session_or_404(session_id)
    _require_self_attestation(current_user(request), req.attorney, "release a chat")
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
