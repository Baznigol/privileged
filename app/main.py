"""FastAPI app: the gate's API plus the chat test bench (web/)."""

from __future__ import annotations

import io
import json
import secrets
import zipfile
from functools import lru_cache
import time
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field
from fastapi.responses import FileResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app import access, accounts, ai_settings, audit, demo, roster_admin, gate, reviews, social, taint, team, workspace
from app.config import ROOT, get_legal_team, get_settings, hosted_problems
from app.destinations import LOCAL_PREFIX, all_destinations, get_destination, tier_for
from app.models import (
    OVERRIDE_REASONS,
    Attestation,
    ContextRequest,
    RULE_DESCRIPTIONS,
    ChatRequest,
    BrowserReply,
    ChatResponse,
    LocalRequest,
    EvaluateRequest,
    ExportRequest,
    Level,
    Light,
    ReleaseRequest,
    Session,
    Verdict,
)
from app.providers import model_label, system_prompt
from app.providers.ollama_provider import chat_messages
from app.providers import reply as provider_reply
from app.users import SESSION_COOKIE, current_user, require_attorney, sign_in, sign_out, users

# Online (D-052), refuse to start with a setting that would be unsafe there.
if _problems := hosted_problems(get_settings()):
    raise RuntimeError("Not safe to run online:\n- " + "\n- ".join(_problems))

app = FastAPI(title="Privileged")
WEB_DIR = ROOT / "web"


@app.middleware("http")
async def revalidate_static(request, call_next):
    """Browsers revalidate the test bench files on each load, so UI updates show up without a hard refresh."""
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


# Added last, so it runs first: online, nothing else is reached without signing in.
app.middleware("http")(access.gate)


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
    """Attorneys who can attest today: current attorney role only (not legal staff, not former).

    Online (D-057), that's the attorneys on the signed-in account's own team, never the
    fictional roster. The roster still drives the detector."""
    from app.detector.people import load_roster

    if get_settings().hosted:
        account = workspace.current_account()
        return [p["name"] for p in team.members(account) if p["role"] == "attorney"] if account else []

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
    kind: Literal["message", "release", "external"]  # external: a message for another AI site (D-062)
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

def _visible_users(request: Request) -> list[dict]:
    """Who you can switch to. Locally: the demo roster. Online: your account's own team (D-057)."""
    if not get_settings().hosted:
        return users()
    return [{k: p[k] for k in ("name", "title", "role")} for p in team.members(request.state.account)]


@app.get("/api/config")
def config(request: Request) -> dict:
    settings = get_settings()
    return {
        "gate_mode": "full" if settings.llm_enabled else "rules_only",
        "chat_live": ai_settings.effective_chat_provider() != "simulated",
        "attorneys": _attorneys(),
        "matters": get_legal_team().get("matters", []),
        "rules": RULE_DESCRIPTIONS,
        "override_reasons": OVERRIDE_REASONS,
        "company": get_legal_team()["company"],
        "users": _visible_users(request),
        "hosted": settings.hosted,
        "ai": ai_settings.status(),
        "demo_mode": settings.demo_mode,
        # Online, models on the visitor's computer are reached by their browser (D-054).
        "local_models": "browser" if settings.hosted else "server",
    }


@app.post("/api/demo/reset")
def demo_reset() -> dict:
    """Wipe the recording instance back to a fresh start. Refused outside demo mode."""
    if not get_settings().demo_mode:
        raise HTTPException(404, "Not found")
    demo.reset()
    return {"ok": True}


def _refuse_online(what: str) -> None:
    """Online (D-052), keys, models and the roster are managed on the server, not from the browser."""
    if get_settings().hosted:
        raise HTTPException(403, f"In the online version, {what} are managed on the server.")


def _ai_change(request: Request, fn, *args, **kwargs) -> dict:
    """Every AI-settings change, by anyone signed in (D-063), with a clear message when a value is refused."""
    _refuse_online("AI keys and models")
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
    if dest.type == "local" and get_settings().hosted:
        # Online (D-054): the visitor's own model answers, in their browser. The server has made
        # the decision; it hands back the prompt and records the reply when the browser posts it.
        local = LocalRequest(model=dest.model, messages=chat_messages(session.messages, req.text, system_prompt(session.context)))
        taint.add_message(session.id, "user", req.text, req.destination_id, verdict.privilege_level)
        verdict.session_taint = taint.get_session(session.id).taint
        return ChatResponse(verdict=verdict, sent=True, action_taken=action, attestation_error=attestation_error,
                            reply_mode="browser", local_request=local)
    answer = provider_reply(session.messages, req.text, dest, session.context, model=req.model, effort=req.effort)
    taint.add_message(session.id, "user", req.text, req.destination_id, verdict.privilege_level)
    taint.add_message(session.id, "assistant", answer, req.destination_id, Level.none)
    verdict.session_taint = taint.get_session(session.id).taint
    return ChatResponse(verdict=verdict, sent=True, reply=answer, action_taken=action, attestation_error=attestation_error)


@app.post("/api/chat")
def chat(req: ChatRequest, request: Request) -> ChatResponse:
    return _process_chat(req, current_user(request))


@app.post("/api/sessions/{session_id}/reply")
def browser_reply(session_id: str, req: BrowserReply) -> Session:
    """Online (D-054): record the answer the visitor's own model gave. Accepted only for a local
    model, and only to close the turn the gate just allowed: one reply per user message. It is
    stored like any reply, so it inherits the chat's taint (TT-01). Scores never come from here."""
    if not get_settings().hosted:
        raise HTTPException(404, "Not found")
    session = _session_or_404(session_id)
    if not req.destination_id.startswith(LOCAL_PREFIX):
        raise HTTPException(409, "Only a model on your computer replies from the browser.")
    _check_destination(req.destination_id)
    last = session.messages[-1] if session.messages else None
    if last is None or last.role != "user" or last.destination_id != req.destination_id:
        raise HTTPException(409, "There's no message waiting for this model's reply.")
    taint.add_message(session.id, "assistant", req.text, req.destination_id, Level.none)
    return taint.get_session(session.id)


class SignInRequest(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=1, max_length=200)


class SignUpRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=1, max_length=200)


class LinkRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)


def _online_only() -> None:
    if not get_settings().hosted:
        raise HTTPException(404, "Not found")


def _set_account_cookie(response: Response, token: str) -> None:
    # HttpOnly: page scripts can't read it. Secure: HTTPS only. SameSite=Lax: other sites can't send it.
    response.set_cookie(access.ACCOUNT_COOKIE, token, httponly=True, secure=True, samesite="lax",
                        max_age=accounts.SESSION_DAYS * 24 * 3600, path="/")


@app.get("/signin")
def signin_page() -> FileResponse:
    _online_only()
    return FileResponse(WEB_DIR / "signin.html")


@app.get("/signup")
def signup_page() -> FileResponse:
    _online_only()
    return FileResponse(WEB_DIR / "signup.html")


@app.get("/privacy")
def privacy_page() -> FileResponse:
    """What the online version keeps (needed for Google sign-in's consent screen, D-060)."""
    _online_only()
    return FileResponse(WEB_DIR / "privacy.html")


@app.get("/welcome", response_model=None)
def welcome_page(request: Request) -> FileResponse | RedirectResponse:
    """The first screen after signing up: who you are (D-061). Shown once."""
    _online_only()
    if request.state.account["onboarded"]:
        return RedirectResponse("/", status_code=303)
    return FileResponse(WEB_DIR / "welcome.html")


class ProfileRequest(BaseModel):
    kind: str = Field(max_length=40)
    organization: str = Field(default="", max_length=200)
    name: str = Field(default="", max_length=200)


@app.post("/api/account/profile")
def account_profile(req: ProfileRequest, request: Request) -> dict:
    _online_only()
    try:
        account = accounts.set_profile(request.state.account["id"], req.kind, req.organization, req.name)
    except accounts.AccountError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"name": account["name"], "role": account["role"], "title": account["title"]}


@app.post("/api/account/signin")
def account_signin(req: SignInRequest, request: Request, response: Response) -> dict:
    """Online only (D-056): email and password → a 14-day sign-in cookie."""
    _online_only()
    access.check_attempts(request, req.email)
    try:
        account, token = accounts.sign_in(req.email, req.password, ip=access.client_ip(request))
    except accounts.AccountError as exc:
        access.record_failure(request, req.email)
        raise HTTPException(401, str(exc))
    _set_account_cookie(response, token)
    return account


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=1, max_length=200)


@app.post("/api/account/register")
def account_register(req: RegisterRequest, request: Request, response: Response) -> dict:
    """Online only (D-058): an email on the invite list creates its account with its own password."""
    _online_only()
    access.check_attempts(request, req.email)
    try:
        account, token = accounts.register(req.email, req.password, ip=access.client_ip(request))
    except accounts.AccountError as exc:
        access.record_failure(request, req.email)
        raise HTTPException(400, str(exc))
    _set_account_cookie(response, token)
    return account


@app.post("/api/account/link")
def account_link(req: LinkRequest, request: Request) -> dict:
    """Online only: what the sign-up page shows for a link (the email it's for)."""
    _online_only()
    access.check_attempts(request)
    info = accounts.link_info(req.token)
    if info is None:
        access.record_failure(request)
        raise HTTPException(404, "This sign-up link has expired or was already used. Ask for a new one.")
    return info


@app.post("/api/account/signup")
def account_signup(req: SignUpRequest, request: Request, response: Response) -> dict:
    """Online only: choose a password from a one-time sign-up link; signs you in."""
    _online_only()
    access.check_attempts(request)
    try:
        account, token = accounts.complete_signup(req.token, req.password, ip=access.client_ip(request))
    except accounts.AccountError as exc:
        access.record_failure(request)
        raise HTTPException(400, str(exc))
    _set_account_cookie(response, token)
    return account


class ActRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)


# ---- Sign in with Google or Apple (D-059) ----

@app.get("/api/account/providers")
def account_providers() -> dict:
    """Which sign-in buttons to show: only providers whose credentials are set."""
    _online_only()
    return social.available()


def _provider_or_404(name: str) -> social.Provider:
    provider = social.PROVIDERS.get(name)
    if provider is None or not social.configured(provider):
        raise HTTPException(404, "Not found")
    return provider


@app.get("/auth/{name}")
def social_start(name: str, request: Request) -> RedirectResponse:
    _online_only()
    access.check_attempts(request)
    provider = _provider_or_404(name)
    url, cookie = social.start(provider)
    response = RedirectResponse(url, status_code=303)
    # SameSite=None so the cookie comes back on Apple's cross-site form POST; HttpOnly and Secure as always.
    response.set_cookie(social.STATE_COOKIE, cookie, httponly=True, secure=True, samesite="none",
                        max_age=social.STATE_MINUTES * 60, path="/auth/")
    return response


async def _social_finish(provider: social.Provider, request: Request, code: str | None, state: str | None) -> RedirectResponse:
    from starlette.concurrency import run_in_threadpool

    ip = access.client_ip(request)
    try:
        # The code exchange and key fetch are network calls: keep them off the event loop.
        email = await run_in_threadpool(social.finish, provider, code=code, state=state,
                                        cookie=request.cookies.get(social.STATE_COOKIE))
        _, token = accounts.sign_in_with(provider.name, email, ip=ip)
    except social.SocialError:
        access.record_failure(request)
        accounts.log_event(f"{provider.name}_failed", ip=ip)
        response = RedirectResponse("/signin?error=failed", status_code=303)
    except accounts.AccountError:  # a verified email that isn't on the list (logged by sign_in_with)
        access.record_failure(request)
        response = RedirectResponse("/signin?error=not_listed", status_code=303)
    else:
        response = RedirectResponse("/", status_code=303)
        _set_account_cookie(response, token)
    response.delete_cookie(social.STATE_COOKIE, path="/auth/")
    return response


@app.get("/auth/google/callback")
async def google_callback(request: Request, code: str | None = None, state: str | None = None) -> RedirectResponse:
    _online_only()
    return await _social_finish(_provider_or_404("google"), request, code, state)


@app.post("/auth/apple/callback")
async def apple_callback(request: Request) -> RedirectResponse:
    """Apple POSTs the code as a form. Parsed by hand: no form-parsing package needed."""
    from urllib.parse import parse_qs

    _online_only()
    form = parse_qs((await request.body()).decode("utf-8", "replace")[:20_000])
    first = lambda k: (form.get(k) or [None])[0]  # noqa: E731
    return await _social_finish(_provider_or_404("apple"), request, first("code"), first("state"))


@app.post("/api/account/act")
def account_act(req: ActRequest, request: Request) -> dict:
    """Online only (D-057): switch to someone on your own team. No password: it's your account."""
    _online_only()
    try:
        team.act_as(request.state.account, access.session_token(request) or "", req.name)
    except team.TeamError as exc:
        raise HTTPException(400, str(exc))
    return current_user(request)


@app.post("/api/account/signout")
def account_signout(request: Request, response: Response) -> dict:
    _online_only()
    accounts.sign_out(access.session_token(request), ip=access.client_ip(request))
    response.delete_cookie(access.ACCOUNT_COOKIE, path="/")
    return {"ok": True}


@app.get("/api/me")
def me(request: Request) -> dict:
    return current_user(request)


@app.post("/api/login")
def login(req: LoginRequest, response: Response) -> dict:
    """Local demo only: switch to someone on the roster with the shared demo password."""
    if get_settings().hosted:
        raise HTTPException(404, "Not found")  # online, everyone is only themselves (D-056)
    user, token = sign_in(req.login, req.password)
    # HttpOnly: page scripts can't read it. SameSite=Lax: other sites can't send it with their requests.
    # Secure online: the cookie travels over HTTPS only.
    response.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax", max_age=12 * 3600, path="/",
                        secure=get_settings().hosted)
    return user


@app.post("/api/logout")
def logout(request: Request, response: Response) -> dict:
    if get_settings().hosted:
        raise HTTPException(404, "Not found")
    sign_out(request.cookies.get(SESSION_COOKIE))
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@app.get("/api/people")
def list_people(request: Request) -> list[dict]:
    """The roster. Online (D-057), your team first, then the fictional demo roster, marked as such."""
    if not get_settings().hosted:
        return roster_admin.list_people()
    mine = [{"name": p["name"], "email": None, "title": p["title"], "firm": None, "since": None, "left": None,
             "kind": "attorney" if p["role"] == "attorney" else "business", "current": True, "team": True,
             "owner": p["owner"]} for p in team.members(request.state.account)]
    return mine + [{**p, "demo": True} for p in roster_admin.list_people()]


@app.post("/api/people")
def add_person(req: PersonCreate, request: Request) -> dict:
    if get_settings().hosted:  # online: add to your own team, as attorney or employee (D-057)
        role = "attorney" if req.kind in ("attorney", "outside_counsel") else "employee"
        try:
            p = team.add(request.state.account, name=req.name, title=req.title, role=role)
        except team.TeamError as exc:
            raise HTTPException(400, str(exc))
        return {**p, "kind": "attorney" if role == "attorney" else "business", "team": True}
    require_attorney(current_user(request), "add people to the roster")
    try:
        return roster_admin.add_person(**req.model_dump())
    except (roster_admin.RosterError, ValueError) as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/people/leave")
def person_left(req: PersonLeave, request: Request) -> dict:
    if get_settings().hosted:  # online: remove someone from your own team (D-057)
        try:
            team.remove(request.state.account, req.name)
        except team.TeamError as exc:
            raise HTTPException(400, str(exc))
        return {"ok": True}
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
    if req.kind in ("message", "external"):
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
    if req.decision == "approve" and item["kind"] in ("message", "release", "external"):
        if not req.matter_id or (err := _validate_attestation(user["name"], req.matter_id)):
            raise HTTPException(400, "Choose the matter you're approving this under.")
    if req.decision == "approve" and item["kind"] == "message":
        # Approving confirms counsel direction for the chat, then sends the message through the same gate.
        result = _process_chat(ChatRequest(session_id=item["session_id"], destination_id=item["destination_id"], text=item["text"],
                                           attestation=Attestation(attorney=user["name"], matter_id=req.matter_id)), user)
        note = req.note or ("Approved and sent." if result.sent else f"Approved, but it was not sent: {result.verdict.explanation}")
        item = reviews.decide(review_id, status="approved", reviewer=user["name"], matter_id=req.matter_id, note=note)
    elif req.decision == "approve" and item["kind"] == "external":
        # The extension holds the message; approving lets that exact text go to that site once (D-062).
        item = reviews.decide(review_id, status="approved", reviewer=user["name"], matter_id=req.matter_id.strip().upper(),
                              note=req.note or "Approved. It can be sent from the browser now.")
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


@app.get("/api/reviews/{review_id}")
def get_review(review_id: int, request: Request) -> dict:
    """One review, for whoever asked for it or any attorney (the extension waits on this, D-062)."""
    user = current_user(request)
    try:
        item = reviews.get(review_id)
    except KeyError:
        raise HTTPException(404, "Unknown review")
    if user["role"] != "attorney" and item["requester"] != user["name"]:
        raise HTTPException(404, "Unknown review")
    return item


# ---- the browser extension (D-062) ----
# The extension puts the light on other AI sites. It signs in with a one-time code made here,
# then sends a bearer token. Every decision is made here, by the same gate, and logged.

EXTENSION_DIR = ROOT / "extension"


@app.get("/extension")
def extension_page() -> FileResponse:
    return FileResponse(WEB_DIR / "extension.html")


@lru_cache(maxsize=4)
def _extension_zip(version: str) -> bytes:
    """The extension folder as a zip, built once per version. Open to anyone: it holds no secrets."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(EXTENSION_DIR.rglob("*")):
            if f.is_file() and not f.name.startswith("."):
                z.write(f, f"privileged-extension/{f.relative_to(EXTENSION_DIR).as_posix()}")
    return buf.getvalue()


@app.get("/extension/privileged-extension.zip")
def extension_download() -> Response:
    version = json.loads((EXTENSION_DIR / "manifest.json").read_text())["version"]
    return Response(_extension_zip(version), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="privileged-extension-{version}.zip"'})


@app.post("/api/extension/code")
def extension_code(request: Request) -> dict:
    """A one-time code to type into the extension. Online only: locally it needs none."""
    _online_only()
    return {"code": accounts.new_code(request.state.account["id"]), "minutes": accounts.CODE_MINUTES}


class ExtensionConnect(BaseModel):
    code: str = Field(default="", max_length=20)


@app.post("/api/extension/connect")
def extension_connect(req: ExtensionConnect, request: Request) -> dict:
    """Trade a code for the token the extension keeps. Locally there are no accounts: nothing to trade."""
    if not get_settings().hosted:
        return {"token": None, "local": True}
    access.check_attempts(request)
    try:
        account, token = accounts.redeem_code(req.code, ip=access.client_ip(request))
    except accounts.AccountError as exc:
        access.record_failure(request)
        raise HTTPException(400, str(exc)) from exc
    return {"token": token, "local": False, "name": account["name"], "email": account["email"]}


class ExtensionSession(BaseModel):
    site: str = Field(min_length=3, max_length=100, pattern=r"^[a-z0-9.-]+$")


@app.post("/api/extension/session")
def extension_session(req: ExtensionSession) -> Session:
    """A chat that tracks one conversation on another AI site, so taint (TT-01) follows it."""
    return taint.create_session(title=f"On {req.site}")


class ExtensionHandoff(BaseModel):
    site: str = Field(min_length=3, max_length=100, pattern=r"^[a-z0-9.-]+$")
    text: str = Field(min_length=1, max_length=50_000)


# Messages on their way from another AI site to a new Privileged chat. Held in memory only, for a
# few minutes, and handed out once, so the text never goes in a link or a log.
HANDOFF_SECONDS = 300
_handoffs: dict[str, tuple[str, str, float]] = {}   # id → (session_id, text, expires)


@app.post("/api/extension/handoff")
def extension_handoff(req: ExtensionHandoff) -> dict:
    """"Open in Privileged": a new chat for a held message, to continue in the Legal matter workspace."""
    now = time.time()
    for key in [k for k, (_, _, exp) in _handoffs.items() if exp <= now]:
        _handoffs.pop(key, None)
    session = taint.create_session(title=f"From {req.site}")
    handoff_id = secrets.token_urlsafe(16)
    _handoffs[handoff_id] = (session.id, req.text, now + HANDOFF_SECONDS)
    return {"id": handoff_id, "session_id": session.id, "path": f"/?handoff={handoff_id}"}


@app.get("/api/extension/handoff/{handoff_id}")
def extension_handoff_take(handoff_id: str) -> dict:
    """The web app picks up the message, once. Only the person who sent it can (the chat is theirs)."""
    held = _handoffs.get(handoff_id)
    if held is None or held[2] <= time.time():
        _handoffs.pop(handoff_id, None)
        raise HTTPException(404, "That link has expired. Copy the message across instead.")
    session = _session_or_404(held[0])
    _handoffs.pop(handoff_id, None)
    return {"session_id": session.id, "text": held[1], "destination_id": "counsel_workspace"}


class ExtensionSend(BaseModel):
    session_id: str
    destination_id: str
    site: str = Field(min_length=3, max_length=100, pattern=r"^[a-z0-9.-]+$")
    text: str = Field(min_length=1, max_length=50_000)
    action: Literal["send", "cancel", "moved"] = "send"   # moved: taken to Privileged instead
    redaction_applied: bool = False
    override_reason: Literal["not_legal_advice", "facts_only", "already_shared", "counsel_approved"] | None = None
    matter_id: str | None = Field(default=None, max_length=60)   # an attorney overriding Red
    review_id: int | None = None                                   # a lawyer approved this exact message


@app.post("/api/extension/send")
def extension_send(req: ExtensionSend, request: Request) -> dict:
    """May this message go to that site? The send-time verdict decides, as in the app (D-062):
    Green goes. Yellow goes with a redaction or a stated reason (an employee's reason is queued for
    review). Red is blocked unless a lawyer overrides it: an attorney in their own name with a
    reason and a matter, or a lawyer's approval of this exact message. Nothing is sent from here;
    the answer tells the extension whether to let the site send it."""
    user = current_user(request)
    session = _session_or_404(req.session_id)
    _check_destination(req.destination_id)
    if req.destination_id.startswith(LOCAL_PREFIX):
        raise HTTPException(400, "Pick one of the AI tool profiles for this site.")
    verdict = _evaluate_in_session(session, req.destination_id, req.text, "send")
    log = dict(session_id=session.id, destination_id=req.destination_id, verdict=verdict, text=req.text)

    if req.action in ("cancel", "moved"):
        action = "extension_cancelled" if req.action == "cancel" else "extension_moved_to_privileged"
        audit.log(**log, action_taken=action)
        return {"allowed": False, "action": action, "verdict": verdict}

    attorney = matter = reason = None
    if verdict.light == Light.green:
        action = "extension_sent"
    elif verdict.light == Light.yellow and req.redaction_applied:
        action = "extension_redacted_sent"
    elif verdict.light == Light.yellow and req.override_reason:
        action, reason = "extension_override_sent", req.override_reason
    elif verdict.light == Light.red and req.review_id is not None:
        try:
            item = reviews.get(req.review_id)
        except KeyError:
            raise HTTPException(404, "Unknown review")
        if (item["kind"] != "external" or item["status"] != "approved" or item["session_id"] != session.id
                or item["destination_id"] != req.destination_id or item["text"] != req.text):
            raise HTTPException(409, "That approval doesn't cover this message. Ask a lawyer again.")
        reviews.decide(item["id"], status="sent", reviewer=item["reviewer"], matter_id=item["matter_id"], note=item["note"])
        action, attorney, matter = "extension_approved_sent", item["reviewer"], item["matter_id"]
    elif verdict.light == Light.red and (req.override_reason or req.matter_id):
        require_attorney(user, "override a block")
        if not req.override_reason or not req.matter_id:
            raise HTTPException(400, "An override needs a reason and the matter.")
        if err := _validate_attestation(user["name"], req.matter_id):
            raise HTTPException(400, err)
        action, attorney, matter, reason = "extension_attorney_override_sent", user["name"], req.matter_id.strip().upper(), req.override_reason
    else:
        action = "extension_held" if verdict.light == Light.yellow else "extension_blocked"

    audit.log(**log, action_taken=action, attesting_attorney=attorney, matter_id=matter,
              redaction_applied=req.redaction_applied, override_reason=reason)
    allowed = action.endswith("sent")
    if allowed:
        taint.add_message(session.id, "user", req.text, req.destination_id, verdict.privilege_level)
        verdict.session_taint = taint.get_session(session.id).taint
        if action == "extension_override_sent" and user["role"] != "attorney":
            reviews.create(kind="override", session_id=session.id, requester=user["name"], destination_id=req.destination_id,
                           light=verdict.light.value, text=req.text,
                           reason=f"{OVERRIDE_REASONS.get(reason, reason)} (on {req.site})")
    return {"allowed": allowed, "action": action, "verdict": verdict, "role": user["role"], "name": user["name"]}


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
