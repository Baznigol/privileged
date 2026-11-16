"""Sign in with Google or Apple (D-059). No network: the providers are faked here."""

import time
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from app import accounts, social

from tests.test_hosted import _client, hosted  # noqa: F401  (fixture)

RSA_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
EC_PEM = ec.generate_private_key(ec.SECP256R1()).private_bytes(
    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()


@pytest.fixture
def providers(hosted, monkeypatch):
    monkeypatch.setenv("PUBLIC_URL", "https://testserver")
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "google-client")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "google-secret")
    monkeypatch.setenv("APPLE_CLIENT_ID", "com.example.privileged")
    monkeypatch.setenv("APPLE_TEAM_ID", "TEAM123456")
    monkeypatch.setenv("APPLE_KEY_ID", "KEY1234567")
    monkeypatch.setenv("APPLE_PRIVATE_KEY", EC_PEM)
    monkeypatch.setattr(social, "_signing_key", lambda provider, token: RSA_KEY.public_key())


def _id_token(provider: social.Provider, token_nonce: str, **over) -> str:
    now = int(time.time())
    claims = {"iss": provider.issuers[0], "aud": social.client_id(provider), "sub": "123", "iat": now, "exp": now + 600,
              "nonce": token_nonce, "email": "pat@example.com", "email_verified": True, **over}
    return jwt.encode(claims, RSA_KEY, algorithm="RS256")


def _fake_token_endpoint(monkeypatch, token_for):
    """Google/Apple's token endpoint: returns an ID token built from the nonce in the state cookie."""
    seen = {}

    def post(url, data, timeout):
        seen.update(url=url, data=data)
        return httpx.Response(200, json={"id_token": token_for()}, request=httpx.Request("POST", url))
    monkeypatch.setattr(social.httpx, "post", post)
    return seen


def _start(c, name):
    r = c.get(f"/auth/{name}", follow_redirects=False)
    assert r.status_code == 303
    q = parse_qs(urlparse(r.headers["location"]).query)
    return r, q["state"][0], q["nonce"][0]


def test_no_buttons_and_no_routes_until_credentials_are_set(hosted):
    c = _client()
    assert c.get("/api/account/providers").json() == {"google": False, "apple": False}
    assert c.get("/auth/google", follow_redirects=False).status_code == 404
    assert c.get("/auth/apple", follow_redirects=False).status_code == 404


def test_starting_sends_the_browser_to_the_provider_with_state_and_nonce(providers):
    c = _client()
    assert c.get("/api/account/providers").json() == {"google": True, "apple": True}
    r, state, nonce = _start(c, "google")
    assert r.headers["location"].startswith("https://accounts.google.com/")
    assert "redirect_uri=https%3A%2F%2Ftestserver%2Fauth%2Fgoogle%2Fcallback" in r.headers["location"]
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=none" in cookie
    r, _, _ = _start(c, "apple")
    assert "response_mode=form_post" in r.headers["location"]


def test_google_signs_in_a_listed_email(providers, monkeypatch):
    accounts.add("pat@example.com", "Pat Lee", "employee")
    c = _client()
    _, state, nonce = _start(c, "google")
    seen = _fake_token_endpoint(monkeypatch, lambda: _id_token(social.GOOGLE, nonce))
    r = c.get(f"/auth/google/callback?code=abc&state={state}", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert seen["data"]["client_secret"] == "google-secret" and seen["data"]["code"] == "abc"
    assert c.get("/api/me").json()["name"] == "Pat Lee"
    assert accounts.get_by_email("pat@example.com")["status"] == "active"
    assert "signed_in_google" in [e["event"] for e in accounts.events("pat@example.com")]


def test_apple_signs_in_from_its_form_post_with_a_signed_client_secret(providers, monkeypatch):
    accounts.add("pat@example.com", "Pat Lee", "attorney")
    c = _client()
    _, state, nonce = _start(c, "apple")
    seen = _fake_token_endpoint(monkeypatch, lambda: _id_token(social.APPLE, nonce, email_verified="true"))
    r = c.post("/auth/apple/callback", content=f"code=xyz&state={state}",
               headers={"Content-Type": "application/x-www-form-urlencoded"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert c.get("/api/me").json()["name"] == "Pat Lee"
    secret = jwt.decode(seen["data"]["client_secret"], options={"verify_signature": False})
    assert secret["iss"] == "TEAM123456" and secret["sub"] == "com.example.privileged" and secret["aud"] == "https://appleid.apple.com"
    assert jwt.get_unverified_header(seen["data"]["client_secret"])["kid"] == "KEY1234567"


def test_an_email_not_on_the_list_is_turned_away(providers, monkeypatch):
    c = _client()
    _, state, nonce = _start(c, "google")
    _fake_token_endpoint(monkeypatch, lambda: _id_token(social.GOOGLE, nonce, email="stranger@example.com"))
    r = c.get(f"/auth/google/callback?code=abc&state={state}", follow_redirects=False)
    assert r.headers["location"] == "/signin?error=not_listed"
    assert c.get("/api/sessions").status_code == 401
    assert accounts.get_by_email("stranger@example.com") is None


@pytest.mark.parametrize("problem", ["state", "nonce", "audience", "expired", "unverified", "signature"])
def test_tampered_or_invalid_sign_ins_are_refused(providers, monkeypatch, problem):
    accounts.add("pat@example.com", "Pat Lee", "employee")
    c = _client()
    _, state, nonce = _start(c, "google")
    over = {"nonce": {"nonce": "other"}, "audience": {"aud": "someone-else"}, "expired": {"exp": int(time.time()) - 10},
            "unverified": {"email_verified": False}}.get(problem, {})
    if problem == "signature":
        other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _fake_token_endpoint(monkeypatch, lambda: jwt.encode({"nonce": nonce}, other, algorithm="RS256"))
    else:
        _fake_token_endpoint(monkeypatch, lambda: _id_token(social.GOOGLE, nonce, **over))
    sent_state = "forged" if problem == "state" else state
    r = c.get(f"/auth/google/callback?code=abc&state={sent_state}", follow_redirects=False)
    assert r.headers["location"] == "/signin?error=failed"
    assert c.get("/api/sessions").status_code == 401


def test_a_callback_without_the_state_cookie_is_refused(providers, monkeypatch):
    accounts.add("pat@example.com", "Pat Lee", "employee")
    _, state, nonce = _start(_client(), "google")
    _fake_token_endpoint(monkeypatch, lambda: _id_token(social.GOOGLE, nonce))
    r = _client().get(f"/auth/google/callback?code=abc&state={state}", follow_redirects=False)  # another browser
    assert r.headers["location"] == "/signin?error=failed"


def test_after_google_the_email_cannot_be_claimed_with_a_password(providers, monkeypatch):
    accounts.add("pat@example.com", "Pat Lee", "employee")
    c = _client()
    _, state, nonce = _start(c, "google")
    _fake_token_endpoint(monkeypatch, lambda: _id_token(social.GOOGLE, nonce))
    c.get(f"/auth/google/callback?code=abc&state={state}", follow_redirects=False)
    r = _client().post("/api/account/register", json={"email": "pat@example.com", "password": "someone else entirely"})
    assert r.status_code == 400 and "Sign in instead" in r.json()["detail"]


def test_social_routes_do_not_exist_locally():
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app)
    assert c.get("/api/account/providers").status_code == 404
    assert c.get("/auth/google", follow_redirects=False).status_code == 404


def test_the_privacy_page_is_open_online_and_linked_from_sign_in(hosted):
    c = _client()
    r = c.get("/privacy")
    assert r.status_code == 200 and "What we keep" in r.text
    assert 'href="/privacy"' in c.get("/signin").text
