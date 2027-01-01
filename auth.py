"""Authentication helpers: login check, throttle, CSRF, security headers."""
from __future__ import annotations

import hmac
import secrets
import threading
import time
from functools import wraps

from flask import jsonify, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from store import Store

KNOWN_DEFAULTS = ("admin123", "hod123", "class123", "demo-pass")
NON_PAGE_PREFIXES = ("/api/", "/photos/", "/camera/", "/reports/files/")
CSP = "default-src 'self'; img-src 'self' data: blob:; style-src 'self'; script-src 'self'"
_DUMMY_HASH = generate_password_hash(secrets.token_hex(8))


class Throttle:
    """In-memory limiter: `limit` failures per `window` seconds per key."""

    def __init__(self, limit: int = 5, window: int = 300):
        self.limit, self.window = limit, window
        self._fails: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str) -> list[float]:
        cutoff = time.monotonic() - self.window
        fresh = [t for t in self._fails.get(key, []) if t > cutoff]
        if fresh:
            self._fails[key] = fresh
        else:
            self._fails.pop(key, None)
        return fresh

    def blocked(self, key: str) -> bool:
        with self._lock:
            return len(self._recent(key)) >= self.limit

    def fail(self, key: str) -> None:
        with self._lock:
            self._recent(key)
            self._fails.setdefault(key, []).append(time.monotonic())

    def reset(self, key: str) -> None:
        with self._lock:
            self._fails.pop(key, None)


def verify_login(store: Store, username: str, password: str) -> str | None:
    """Canonical username on success. Always hashes once, so timing does not reveal valid names."""
    admin = next((a for a in store.list_admins() if a["username"].casefold() == username.strip().casefold()), None)
    ok = check_password_hash(admin["password_hash"] if admin else _DUMMY_HASH, password)
    return admin["username"] if admin and ok else None


def default_password_users(store: Store) -> list[str]:
    return [a["username"] for a in store.list_admins()
            if any(check_password_hash(a["password_hash"], p) for p in KNOWN_DEFAULTS)]


def csrf_token() -> str:
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def csrf_ok() -> bool:
    sent = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token", "")
    return bool(sent) and hmac.compare_digest(sent, session.get("csrf", ""))


def safe_next(target: str | None) -> str:
    ok = target and target.startswith("/") and not target.startswith("//") and "\\" not in target
    return target if ok else url_for("dashboard")


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if "user" in session:
            return view(*args, **kwargs)
        if request.path.startswith(NON_PAGE_PREFIXES):
            return jsonify(ok=False, error="Login required"), 401
        return redirect(url_for("login", next=request.full_path.rstrip("?")))
    return wrapper


def add_security_headers(resp):
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    resp.headers.setdefault("Content-Security-Policy", CSP)
    if request.path.startswith("/api/"):
        resp.headers.setdefault("Cache-Control", "no-store")
    return resp
