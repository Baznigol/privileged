"""Sign in with Google or Apple, online only (D-059).

The invite list still decides who gets in: Google or Apple only proves which email someone
owns. If that email is on Richard's list (app/accounts.py), they're signed in to that
account; otherwise they're turned away with the same message as everywhere else.

The flow is OpenID Connect's authorization code flow, done on the server:
  1. /auth/<provider> sends the browser to Google or Apple with a random `state` and `nonce`,
     both also kept in a short-lived HttpOnly cookie.
  2. The provider sends the browser back to /auth/<provider>/callback with a one-time code.
     Google uses a normal redirect; Apple POSTs a form (it does that whenever email is asked for).
  3. The server checks `state` against the cookie (so another site can't start a sign-in for
     you), trades the code for an ID token over HTTPS, and checks the token: signed by the
     provider's published keys, issued for this app, not expired, carrying our `nonce`, and
     with a verified email.

Nothing from the provider is stored except the sign-in event. Credentials are Fly secrets:
  GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET
  APPLE_CLIENT_ID (the Services ID), APPLE_TEAM_ID, APPLE_KEY_ID, APPLE_PRIVATE_KEY (the .p8 text)
A provider whose secrets aren't set has no button and its routes answer 404.
"""

from __future__ import annotations

import os
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx
import jwt

STATE_COOKIE = "pp_oauth"
STATE_MINUTES = 10
TIMEOUT = 10.0


class SocialError(Exception):
    """A sign-in that didn't work, with a message fit to show the person."""


@dataclass(frozen=True)
class Provider:
    name: str           # "google" | "apple"
    label: str
    authorize_url: str
    token_url: str
    jwks_url: str
    issuers: tuple[str, ...]
    scope: str
    form_post: bool     # Apple returns by POSTing a form


GOOGLE = Provider("google", "Google", "https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token",
                  "https://www.googleapis.com/oauth2/v3/certs", ("https://accounts.google.com", "accounts.google.com"),
                  "openid email", form_post=False)
APPLE = Provider("apple", "Apple", "https://appleid.apple.com/auth/authorize", "https://appleid.apple.com/auth/token",
                 "https://appleid.apple.com/auth/keys", ("https://appleid.apple.com",), "email", form_post=True)
PROVIDERS = {p.name: p for p in (GOOGLE, APPLE)}


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def client_id(provider: Provider) -> str:
    return _env("GOOGLE_CLIENT_ID") if provider is GOOGLE else _env("APPLE_CLIENT_ID")


def configured(provider: Provider) -> bool:
    if provider is GOOGLE:
        return bool(_env("GOOGLE_CLIENT_ID") and _env("GOOGLE_CLIENT_SECRET"))
    return all(_env(k) for k in ("APPLE_CLIENT_ID", "APPLE_TEAM_ID", "APPLE_KEY_ID", "APPLE_PRIVATE_KEY"))


def available() -> dict[str, bool]:
    return {name: configured(p) for name, p in PROVIDERS.items()}


def redirect_uri(provider: Provider) -> str:
    base = _env("PUBLIC_URL").rstrip("/") or "http://localhost:8000"
    return f"{base}/auth/{provider.name}/callback"


def start(provider: Provider) -> tuple[str, str]:
    """The provider URL to send the browser to, and the state cookie value that must come back."""
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    params = {"client_id": client_id(provider), "redirect_uri": redirect_uri(provider), "response_type": "code",
              "scope": provider.scope, "state": state, "nonce": nonce}
    if provider.form_post:
        params["response_mode"] = "form_post"
    else:
        params["prompt"] = "select_account"
    return f"{provider.authorize_url}?{urlencode(params)}", f"{state}.{nonce}"


def _client_secret(provider: Provider) -> str:
    if provider is GOOGLE:
        return _env("GOOGLE_CLIENT_SECRET")
    # Apple's "client secret" is a short-lived token we sign with the key from the Apple Developer site.
    now = int(time.time())
    key = _env("APPLE_PRIVATE_KEY").replace("\\n", "\n")
    return jwt.encode({"iss": _env("APPLE_TEAM_ID"), "iat": now, "exp": now + 300, "aud": "https://appleid.apple.com",
                       "sub": _env("APPLE_CLIENT_ID")}, key, algorithm="ES256", headers={"kid": _env("APPLE_KEY_ID")})


def _signing_key(provider: Provider, token: str):
    return jwt.PyJWKClient(provider.jwks_url, timeout=int(TIMEOUT)).get_signing_key_from_jwt(token).key


def finish(provider: Provider, *, code: str | None, state: str | None, cookie: str | None) -> str:
    """Check the callback and return the verified email. Raises SocialError otherwise."""
    if not code or not state or not cookie or "." not in cookie:
        raise SocialError("That sign-in didn't complete. Try again.")
    expected_state, nonce = cookie.split(".", 1)
    if not secrets.compare_digest(state, expected_state):
        raise SocialError("That sign-in didn't complete. Try again.")
    try:
        r = httpx.post(provider.token_url, timeout=TIMEOUT, data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri(provider),
            "client_id": client_id(provider), "client_secret": _client_secret(provider)})
        r.raise_for_status()
        id_token = r.json()["id_token"]
        claims = jwt.decode(id_token, _signing_key(provider, id_token), algorithms=["RS256"],
                            audience=client_id(provider), issuer=list(provider.issuers),
                            options={"require": ["exp", "iat", "iss", "aud", "sub"]})
    except (httpx.HTTPError, KeyError, ValueError, jwt.PyJWTError) as exc:
        raise SocialError(f"{provider.label} sign-in didn't work. Try again, or use your email and password.") from exc
    if claims.get("nonce") != nonce:
        raise SocialError("That sign-in didn't complete. Try again.")
    email = (claims.get("email") or "").strip().lower()
    verified = claims.get("email_verified") in (True, "true")
    if not email or not verified:
        raise SocialError(f"{provider.label} didn't share a verified email address.")
    return email
