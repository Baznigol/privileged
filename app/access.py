"""The front door of the online version (D-052, D-056).

Online (HOSTED=true), nobody reaches the app without signing in to an account Richard has
allowed (app/accounts.py). This middleware checks the sign-in cookie on every request, sets
the person's private workspace (their chats, review requests and privilege-log rows,
app/workspace.py), limits how fast each person can send, hides the API docs, and adds
security headers. Locally it does nothing.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse

from app import accounts, workspace
from app.config import get_settings

ACCOUNT_COOKIE = "pp_account"

# Paths open without signing in: the sign-in and sign-up pages, and what they need to render.
OPEN_PATHS = {"/signin", "/signup", "/privacy", "/api/account/signin", "/api/account/signup", "/api/account/register", "/api/account/providers", "/api/account/link",
              "/api/extension/connect", "/extension", "/extension/privileged-extension.zip",
              "/static/styles.css", "/static/fonts/fonts.css", "/favicon.ico"}
OPEN_PREFIXES = ("/static/fonts/", "/auth/")  # /auth/: Google and Apple sign-in (D-059)
# Before answering the welcome screen (D-061), a signed-in person reaches only these (and /static/).
WELCOME_PATHS = {"/welcome", "/api/account/profile", "/api/me", "/api/account/signout"}
# FastAPI's automatic API docs: useful locally, not something to publish.
DOCS_PATHS = {"/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"}

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Strict-Transport-Security": "max-age=31536000",
}

# Requests per minute for each person, by route. In memory: the app runs as one process.
LIMITS = {
    "/api/evaluate": 60,
    "/api/compare": 60,
    "/api/chat": 20,
    "/api/reviews": 20,
    "/api/extension/send": 30,
    "/api/extension/code": 10,
}
LIMITED_SUFFIXES = {"/export": 20, "/context": 20, "/reply": 20}
FAILED_SIGNINS_PER_MINUTE = 10  # per client address, and per email


# ---- throttles ----

class _Window:
    """Counts events per key over the last minute."""

    def __init__(self) -> None:
        self._hits: dict[str, deque] = defaultdict(deque)

    def count(self, key: str) -> int:
        """Events for the key in the last minute."""
        now = time.monotonic()
        hits = self._hits[key]
        while hits and now - hits[0] > 60:
            hits.popleft()
        return len(hits)

    def hit(self, key: str, limit: int) -> bool:
        """Record one event; False if the key is already at its limit for this minute."""
        hits = self._hits[key]
        if self.count(key) >= limit:
            return False
        hits.append(time.monotonic())
        return True


_requests = _Window()
_failures = _Window()


def _limit_for(path: str) -> int | None:
    if path in LIMITS:
        return LIMITS[path]
    return next((n for suffix, n in LIMITED_SUFFIXES.items() if path.startswith("/api/sessions/") and path.endswith(suffix)), None)


def session_token(request: Request) -> str | None:
    """The sign-in token: the browser's cookie, or the browser extension's bearer token (D-062)."""
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer ") and len(auth) > 7:
        return auth[7:].strip()
    return request.cookies.get(ACCOUNT_COOKIE)


def client_ip(request: Request) -> str:
    """Fly's proxy names the real client in Fly-Client-IP; locally it's the socket address."""
    return request.headers.get("Fly-Client-IP") or (request.client.host if request.client else "unknown")


def check_attempts(request: Request, email: str = "") -> None:
    """Refuse further guesses from an address, or at an email, that has failed too often this minute."""
    keys = [client_ip(request)] + ([f"email:{email.strip().lower()}"] if email else [])
    if any(_failures.count(k) >= FAILED_SIGNINS_PER_MINUTE for k in keys):
        raise HTTPException(429, "Too many attempts. Wait a minute and try again.")


def record_failure(request: Request, email: str = "") -> None:
    _failures.hit(client_ip(request), FAILED_SIGNINS_PER_MINUTE + 1)
    if email:
        _failures.hit(f"email:{email.strip().lower()}", FAILED_SIGNINS_PER_MINUTE + 1)


def reset_throttles() -> None:
    """For tests."""
    _requests._hits.clear()
    _failures._hits.clear()


# ---- the gate (HTTP middleware) ----

async def gate(request: Request, call_next):
    """Online only: hide the docs, require a signed-in account, set the workspace, limit the rate."""
    if not get_settings().hosted:
        return await call_next(request)
    path = request.url.path
    if path in DOCS_PATHS:
        return _secure(JSONResponse({"detail": "Not Found"}, status_code=404))
    if path in OPEN_PATHS or path.startswith(OPEN_PREFIXES):
        return _secure(await call_next(request))

    account = accounts.account_for_session(session_token(request))
    if account is None:
        if path.startswith("/api/"):
            return _secure(JSONResponse({"detail": "Sign in first."}, status_code=401))
        return _secure(RedirectResponse("/signin", status_code=303))
    account_id = account["id"]
    request.state.account = account
    if not account["onboarded"] and path not in WELCOME_PATHS and not path.startswith("/static/"):
        if path.startswith("/api/"):
            return _secure(JSONResponse({"detail": "Tell us about yourself first."}, status_code=403))
        return _secure(RedirectResponse("/welcome", status_code=303))

    limit = _limit_for(path) if request.method != "GET" else None
    if limit and not _requests.hit(f"{account_id}:{path.split('/')[-1]}", limit):
        return _secure(JSONResponse({"detail": "That's a lot of requests in a minute. Wait a moment and try again."},
                                    status_code=429))
    accounts.touch(account_id)
    token = workspace.set_current(account_id)
    account_token = workspace.set_account(account)
    try:
        return _secure(await call_next(request))
    finally:
        workspace.reset_account(account_token)
        workspace.reset_current(token)


def _secure(response):
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    return response
