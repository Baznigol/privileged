"""Whose chats a request may see (hosted mode, D-052).

Online, each account gets a private workspace: its chats, review requests and
privilege-log rows carry its account ID, and every read is filtered by it. Locally there
is no workspace (None) and nothing is filtered, exactly as before.

The ID is set once per request by the access gate (app/access.py) in a context variable,
so the storage modules can read it without every route passing it along.
"""

from __future__ import annotations

from contextvars import ContextVar

_current: ContextVar[str | None] = ContextVar("workspace", default=None)


def current() -> str | None:
    return _current.get()


def set_current(owner: str | None):
    """Returns a token for reset_current()."""
    return _current.set(owner)


def reset_current(token) -> None:
    _current.reset(token)


_account: ContextVar[dict | None] = ContextVar("account", default=None)


def current_account() -> dict | None:
    """The signed-in account (online only), for code that has no request at hand."""
    return _account.get()


def set_account(account: dict | None):
    return _account.set(account)


def reset_account(token) -> None:
    _account.reset(token)


def where(column: str = "owner") -> tuple[str, tuple]:
    """A SQL condition and its parameters that limit rows to the current workspace ("1=1" locally)."""
    owner = current()
    return ("1=1", ()) if owner is None else (f"{column} = ?", (owner,))
