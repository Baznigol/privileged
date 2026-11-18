"""Real accounts for the online version (D-056).

Online (HOSTED=true), only people whose email Richard has added can get in. Each account
has the role Richard gives it (attorney or employee) and its own team: the owner can add
attorneys and employees and switch between them (app/team.py, D-057).

How someone joins:
  1. Richard adds their email:            python -m app.accounts add pat@example.com "Pat Lee" employee
     That prints a one-time sign-up link (valid 7 days). Richard sends it to them himself,
     which is what proves the email is theirs: no email service is involved.
  2. They open the link, see their email, and choose a password on the sign-up page. Or,
     simpler (D-058): they choose Create account on the sign-in page, type their email and a
     password twice. Only an email on the list can do that, and only once.
  3. From then on they sign in with email and password on /signin.
A forgotten password works the same way: `link <email>` makes a new sign-up link; using it
sets a new password and signs out every browser that person was signed in on.

What is stored: passwords as scrypt hashes (Python's hashlib, salted, deliberately slow);
sign-up links and sign-in cookies as SHA-256 fingerprints. Never a password, link or cookie
itself, so a copy of the database can't be used to get in.

What is logged (account_events): account added, sign-up link made, sign-up completed,
signed in, failed sign-in, signed out, role changed, access removed or restored. Each entry
has the time, the account and the client address. Never a password or message text.

Command line (on the server: fly ssh console -C "python -m app.accounts list"):
    python -m app.accounts add <email> "<Name>" attorney|employee
    python -m app.accounts link <email>            a new sign-up link (also: password reset)
    python -m app.accounts list                    who has an account, and when each was last seen
    python -m app.accounts role <email> attorney|employee
    python -m app.accounts disable <email>         locks them out at once, on every browser
    python -m app.accounts enable <email>
    python -m app.accounts log [<email>]           the latest account events
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import sys
import uuid
from datetime import datetime, timedelta, timezone

from app.config import get_settings
from app.db import connect

ROLES = ("attorney", "employee")
SESSION_DAYS = 14
LINK_DAYS = 7
CODE_MINUTES = 10  # browser-extension connect codes (D-062)
MIN_PASSWORD = 12
APP_USER = "privileged"  # the unprivileged user the server image runs as (Dockerfile)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# scrypt cost: 2^15 rounds, 8 blocks, 1 thread: about 30 MB and ~50 ms per check.
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 15, 8, 1


class AccountError(ValueError):
    """A request that can't be done, with a message fit to show the person."""


def _db():
    return connect(get_settings().db_path)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def normalize_email(email: str) -> str:
    return email.strip().lower()


def log_event(event: str, *, account_id: str | None = None, email: str | None = None, ip: str | None = None) -> None:
    _db().execute("INSERT INTO account_events (at, account_id, email, event, ip) VALUES (?, ?, ?, ?, ?)",
                  (_iso(_now()), account_id, email, event, ip))


# ---- passwords ----

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P,
                            maxmem=64 * 1024 * 1024)
    b64 = lambda b: base64.b64encode(b).decode("ascii")  # noqa: E731
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${b64(salt)}${b64(digest)}"


def check_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        _, n, r, p, salt, digest = stored.split("$")
        expected = base64.b64decode(digest)
        got = hashlib.scrypt(password.encode("utf-8"), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                             maxmem=64 * 1024 * 1024)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, expected)


# Checked when nobody matches, so a wrong email takes as long as a wrong password.
_DUMMY_HASH = None


def _dummy_hash() -> str:
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password(secrets.token_urlsafe(16))
    return _DUMMY_HASH


def password_problem(password: str, email: str = "") -> str | None:
    if len(password) < MIN_PASSWORD:
        return f"Use at least {MIN_PASSWORD} characters."
    if len(password) > 200:
        return "Use at most 200 characters."
    if email and password.strip().lower() == normalize_email(email):
        return "Don't use your email as your password."
    return None


# ---- accounts (managed by Richard) ----

# What people say about themselves on the welcome screen (D-061): the label, and the role it gives.
# Only an attorney's answer gives the attorney role; everything else is the least-privileged one.
PROFILE_KINDS = {
    "in_house_attorney": ("In-house attorney", "attorney"),
    "outside_counsel": ("Outside counsel", "attorney"),
    "legal_staff": ("Legal staff", "employee"),
    "business_employee": ("Employee", "employee"),
    "independent": ("Individual", "employee"),
}


def _public(row) -> dict:
    """An account as the app uses it: name, role, email and profile. Never the hashes."""
    kind = row["profile_kind"]
    title = PROFILE_KINDS[kind][0] if kind in PROFILE_KINDS else ("Attorney" if row["role"] == "attorney" else "Employee")
    return {"id": row["id"], "name": row["name"], "email": row["email"], "role": row["role"], "title": title,
            "onboarded": kind is not None, "kind": kind, "organization": row["organization"]}


def get_by_email(email: str):
    return _db().execute("SELECT * FROM accounts WHERE email = ?", (normalize_email(email),)).fetchone()


def add(email: str, name: str, role: str = "employee") -> tuple[dict, str]:
    """Allow an email in. Returns (account, sign-up link token).

    The role here is only a placeholder: the person's own answer on the welcome screen sets it (D-061)."""
    email = normalize_email(email)
    if not EMAIL_RE.match(email):
        raise AccountError(f"\"{email}\" doesn't look like an email address.")
    if role not in ROLES:
        raise AccountError(f"Role must be one of: {', '.join(ROLES)}.")
    if not name.strip():
        raise AccountError("A name is required.")
    if get_by_email(email):
        raise AccountError(f"{email} already has an account. Use `link` for a new sign-up link.")
    account_id = uuid.uuid4().hex[:12]
    _db().execute("INSERT INTO accounts (id, email, name, role, status, created_at) VALUES (?, ?, ?, ?, 'invited', ?)",
                  (account_id, email, name.strip(), role, _iso(_now())))
    log_event("account_added", account_id=account_id, email=email)
    return _public(get_by_email(email)), new_link(email)


def new_link(email: str) -> str:
    """A fresh one-time sign-up link token for this email (replaces any earlier link)."""
    row = get_by_email(email)
    if row is None:
        raise AccountError(f"No account for {normalize_email(email)}. Add it first.")
    token = secrets.token_urlsafe(32)
    _db().execute("UPDATE accounts SET setup_sha256 = ?, setup_expires = ? WHERE id = ?",
                  (_sha256(token), _iso(_now() + timedelta(days=LINK_DAYS)), row["id"]))
    log_event("link_created", account_id=row["id"], email=row["email"])
    return token


def list_all() -> list[dict]:
    rows = _db().execute("SELECT id, email, name, role, profile_kind, organization, status, created_at, activated_at, last_seen FROM accounts "
                         "ORDER BY created_at").fetchall()
    return [dict(r) for r in rows]


def set_role(email: str, role: str) -> None:
    if role not in ROLES:
        raise AccountError(f"Role must be one of: {', '.join(ROLES)}.")
    row = get_by_email(email)
    if row is None:
        raise AccountError(f"No account for {normalize_email(email)}.")
    _db().execute("UPDATE accounts SET role = ? WHERE id = ?", (role, row["id"]))
    log_event(f"role_set_{role}", account_id=row["id"], email=row["email"])


def set_profile(account_id: str, kind: str, organization: str = "", name: str = "") -> dict:
    """The welcome-screen answer: who the person is. Once only; after that Richard changes it (D-061)."""
    row = _db().execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
    if row is None:
        raise AccountError("No such account.")
    if row["profile_kind"] is not None:
        raise AccountError("Your profile is already set. Ask the person who invited you to change it.")
    if kind not in PROFILE_KINDS:
        raise AccountError("Choose what describes you.")
    organization = " ".join(organization.split())[:120] if kind != "independent" else ""
    name = " ".join(name.split()) or row["name"]
    if len(name) > 80:
        raise AccountError("That name is too long.")
    _db().execute("UPDATE accounts SET profile_kind = ?, organization = ?, name = ?, role = ? WHERE id = ?",
                  (kind, organization or None, name, PROFILE_KINDS[kind][1], account_id))
    log_event(f"profile_set_{kind}", account_id=account_id, email=row["email"])
    return _public(_db().execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone())


def reset_profile(email: str) -> None:
    """Let the person answer the welcome screen again."""
    row = get_by_email(email)
    if row is None:
        raise AccountError(f"No account for {normalize_email(email)}.")
    _db().execute("UPDATE accounts SET profile_kind = NULL, organization = NULL WHERE id = ?", (row["id"],))
    log_event("profile_reset", account_id=row["id"], email=row["email"])


def disable(email: str) -> None:
    """Lock the person out: every sign-in cookie and any open sign-up link stop working."""
    row = get_by_email(email)
    if row is None:
        raise AccountError(f"No account for {normalize_email(email)}.")
    _db().execute("UPDATE accounts SET status = 'disabled', setup_sha256 = NULL WHERE id = ?", (row["id"],))
    _db().execute("DELETE FROM account_sessions WHERE account_id = ?", (row["id"],))
    log_event("disabled", account_id=row["id"], email=row["email"])


def enable(email: str) -> None:
    row = get_by_email(email)
    if row is None:
        raise AccountError(f"No account for {normalize_email(email)}.")
    status = "active" if row["password_hash"] else "invited"
    _db().execute("UPDATE accounts SET status = ? WHERE id = ?", (status, row["id"]))
    log_event("enabled", account_id=row["id"], email=row["email"])


def events(email: str | None = None, limit: int = 50) -> list[dict]:
    if email:
        rows = _db().execute("SELECT * FROM account_events WHERE email = ? ORDER BY id DESC LIMIT ?",
                             (normalize_email(email), limit)).fetchall()
    else:
        rows = _db().execute("SELECT * FROM account_events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


# ---- sign-up, sign-in, sign-out (the person themselves) ----

def _row_for_link(token: str):
    row = _db().execute("SELECT * FROM accounts WHERE setup_sha256 = ?", (_sha256(token),)).fetchone()
    if row is None or row["status"] == "disabled":
        return None
    if datetime.fromisoformat(row["setup_expires"]) < _now():
        return None
    return row


def link_info(token: str) -> dict | None:
    """What the sign-up page shows for a link: the email and name, or None if the link is no good."""
    row = _row_for_link(token)
    return None if row is None else {"email": row["email"], "name": row["name"], "reset": bool(row["password_hash"])}


def complete_signup(token: str, password: str, ip: str | None = None) -> tuple[dict, str]:
    """Set the password from a sign-up link. Returns (account, session token). The link is used up."""
    row = _row_for_link(token)
    if row is None:
        raise AccountError("This sign-up link has expired or was already used. Ask for a new one.")
    if problem := password_problem(password, row["email"]):
        raise AccountError(problem)
    reset = bool(row["password_hash"])
    _db().execute("UPDATE accounts SET password_hash = ?, status = 'active', setup_sha256 = NULL, setup_expires = NULL, "
                  "activated_at = COALESCE(activated_at, ?) WHERE id = ?",
                  (hash_password(password), _iso(_now()), row["id"]))
    # A new password signs out every browser that had the old one.
    _db().execute("DELETE FROM account_sessions WHERE account_id = ?", (row["id"],))
    log_event("password_reset" if reset else "signed_up", account_id=row["id"], email=row["email"], ip=ip)
    return _public(get_by_email(row["email"])), _new_session(row["id"])


def register(email: str, password: str, ip: str | None = None) -> tuple[dict, str]:
    """Create your account from the sign-in page: an email on the list chooses its own password.

    Richard asked for a regular sign-up page (D-058), so no link is needed. The trade-off: the
    list is what keeps strangers out, and whoever uses a listed email first sets its password.
    Once a password is set, this refuses; a reset still takes a link from Richard."""
    row = get_by_email(email)
    if row is None or row["status"] == "disabled":
        log_event("register_refused", account_id=row["id"] if row else None, email=normalize_email(email)[:200], ip=ip)
        raise AccountError("This email isn't on the invite list. Ask the person who invited you to add it.")
    if row["password_hash"] or row["status"] == "active":  # active: already in, by password, Google or Apple
        raise AccountError("This email already has an account. Sign in instead.")
    if problem := password_problem(password, row["email"]):
        raise AccountError(problem)
    _db().execute("UPDATE accounts SET password_hash = ?, status = 'active', setup_sha256 = NULL, setup_expires = NULL, "
                  "activated_at = ? WHERE id = ? AND password_hash IS NULL",
                  (hash_password(password), _iso(_now()), row["id"]))
    log_event("signed_up", account_id=row["id"], email=row["email"], ip=ip)
    return _public(get_by_email(row["email"])), _new_session(row["id"])


def sign_in_with(provider: str, email: str, ip: str | None = None) -> tuple[dict, str]:
    """Google or Apple has verified this email (app/social.py, D-059). The invite list still decides."""
    row = get_by_email(email)
    if row is None or row["status"] == "disabled":
        log_event(f"{provider}_refused", account_id=row["id"] if row else None, email=normalize_email(email)[:200], ip=ip)
        raise AccountError("This email isn't on the invite list. Ask the person who invited you to add it.")
    if row["status"] == "invited":  # first visit: signing in with Google or Apple creates the account
        _db().execute("UPDATE accounts SET status = 'active', setup_sha256 = NULL, setup_expires = NULL, "
                      "activated_at = COALESCE(activated_at, ?) WHERE id = ?", (_iso(_now()), row["id"]))
    log_event(f"signed_in_{provider}", account_id=row["id"], email=row["email"], ip=ip)
    return _public(get_by_email(row["email"])), _new_session(row["id"])


def sign_in(email: str, password: str, ip: str | None = None) -> tuple[dict, str]:
    """Email and password → (account, session token). Same answer for a wrong email or a wrong password."""
    row = get_by_email(email)
    ok = check_password(password, row["password_hash"] if row else _dummy_hash())
    if row is not None and row["status"] == "invited":
        log_event("sign_in_failed", account_id=row["id"], email=row["email"], ip=ip)
        raise AccountError("You haven't created a password yet. Choose Create account.")
    if row is None or not ok or row["status"] != "active":
        log_event("sign_in_failed", account_id=row["id"] if row else None, email=normalize_email(email)[:200], ip=ip)
        raise AccountError("That email or password isn't right.")
    log_event("signed_in", account_id=row["id"], email=row["email"], ip=ip)
    return _public(row), _new_session(row["id"])


def _new_session(account_id: str) -> str:
    token = secrets.token_urlsafe(32)
    _db().execute("INSERT INTO account_sessions (token_sha256, account_id, created_at) VALUES (?, ?, ?)",
                  (_sha256(token), account_id, _iso(_now())))
    return token


def new_code(account_id: str) -> str:
    """A one-time code that connects the browser extension to this account (D-062). 10 minutes."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I
    raw = "".join(secrets.choice(alphabet) for _ in range(8))
    _db().execute("DELETE FROM extension_codes WHERE account_id = ?", (account_id,))
    _db().execute("INSERT INTO extension_codes (code_sha256, account_id, expires_at) VALUES (?, ?, ?)",
                  (_sha256(raw), account_id, _iso(_now() + timedelta(minutes=CODE_MINUTES))))
    row = _db().execute("SELECT email FROM accounts WHERE id = ?", (account_id,)).fetchone()
    log_event("extension_code_created", account_id=account_id, email=row["email"] if row else None)
    return f"{raw[:4]}-{raw[4:]}"


def redeem_code(code: str, ip: str | None = None) -> tuple[dict, str]:
    """Trade a connect code for a sign-in token the extension keeps. Works once."""
    raw = "".join(ch for ch in code.upper() if ch.isalnum())
    row = _db().execute(
        """SELECT c.account_id, c.expires_at FROM extension_codes c JOIN accounts a ON a.id = c.account_id
           WHERE c.code_sha256 = ? AND a.status = 'active'""", (_sha256(raw),)).fetchone()
    if row is None or datetime.fromisoformat(row["expires_at"]) <= _now():
        raise AccountError("That code didn't work. Make a new one in Privileged and try again.")
    _db().execute("DELETE FROM extension_codes WHERE code_sha256 = ?", (_sha256(raw),))
    token = _new_session(row["account_id"])
    account = _public(_db().execute("SELECT * FROM accounts WHERE id = ?", (row["account_id"],)).fetchone())
    log_event("extension_connected", account_id=account["id"], email=account["email"], ip=ip)
    return account, token


def sign_out(token: str | None, ip: str | None = None) -> None:
    if not token:
        return
    row = _db().execute("SELECT s.account_id, a.email FROM account_sessions s JOIN accounts a ON a.id = s.account_id "
                        "WHERE s.token_sha256 = ?", (_sha256(token),)).fetchone()
    _db().execute("DELETE FROM account_sessions WHERE token_sha256 = ?", (_sha256(token),))
    if row:
        log_event("signed_out", account_id=row["account_id"], email=row["email"], ip=ip)


def account_for_session(token: str | None) -> dict | None:
    """The account behind a sign-in cookie, if the cookie is current and the account is active."""
    if not token:
        return None
    row = _db().execute(
        """SELECT a.*, s.created_at AS session_created FROM account_sessions s JOIN accounts a ON a.id = s.account_id
           WHERE s.token_sha256 = ? AND a.status = 'active'""", (_sha256(token),)).fetchone()
    if row is None:
        return None
    if _now() - datetime.fromisoformat(row["session_created"]) >= timedelta(days=SESSION_DAYS):
        return None
    return _public(row)


def touch(account_id: str) -> None:
    _db().execute("UPDATE accounts SET last_seen = ? WHERE id = ?", (_iso(_now()), account_id))


# ---- command line ----

def _drop_root() -> None:
    """`fly ssh console` runs as root. Run as the app's own user, or the database files this
    command creates would be root-owned and the app couldn't write to them."""
    if os.geteuid() != 0:
        return
    import pwd
    try:
        pw = pwd.getpwnam(APP_USER)
    except KeyError:
        return  # not the server image
    os.setgid(pw.pw_gid)
    os.setuid(pw.pw_uid)


def _link_url(token: str) -> str:
    base = os.environ.get("PUBLIC_URL", "https://<your-app>.fly.dev").rstrip("/")
    return f"{base}/signup#{token}"


def _main(argv: list[str]) -> int:
    _drop_root()
    usage = ('usage: python -m app.accounts add <email> "<Name>" | link <email> | list | '
             'role <email> attorney|employee | profile-reset <email> | disable <email> | enable <email> | log [<email>]')
    if not argv:
        print(usage)
        return 2
    cmd, args = argv[0], argv[1:]
    try:
        if cmd == "add" and len(args) in (2, 3):
            account, token = add(*args)
            print(f"Added {account['name']} <{account['email']}>. They choose what they are on their first sign-in.")
            print(f"Sign-up link (valid {LINK_DAYS} days, works once):\n  {_link_url(token)}")
            print("It is shown only this once. Send it to them yourself, privately.")
        elif cmd == "link" and len(args) == 1:
            token = new_link(args[0])
            print(f"New sign-up link for {normalize_email(args[0])} (valid {LINK_DAYS} days; any earlier link stops working):")
            print(f"  {_link_url(token)}")
        elif cmd == "list" and not args:
            for r in list_all():
                seen = r["last_seen"] or "never"
                kind = r["profile_kind"] or "(not answered)"
                print(f"{r['email']:<34} {r['name']:<24} {r['role']:<9} {kind:<18} {r['status']:<9} last seen {seen}")
        elif cmd == "role" and len(args) == 2:
            set_role(args[0], args[1])
            print(f"{normalize_email(args[0])} is now {args[1]}.")
        elif cmd == "profile-reset" and len(args) == 1:
            reset_profile(args[0])
            print(f"{normalize_email(args[0])} will see the welcome screen again at their next visit.")
        elif cmd == "disable" and len(args) == 1:
            disable(args[0])
            print(f"{normalize_email(args[0])} can no longer sign in.")
        elif cmd == "enable" and len(args) == 1:
            enable(args[0])
            print(f"{normalize_email(args[0])} is enabled again.")
        elif cmd == "log" and len(args) <= 1:
            for e in reversed(events(args[0] if args else None)):
                print(f"{e['at']}  {e['event']:<16} {e['email'] or '-':<34} {e['ip'] or ''}")
        else:
            print(usage)
            return 2
    except AccountError as exc:
        print(exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
