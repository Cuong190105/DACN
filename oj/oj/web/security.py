"""Sessions, login throttling and HTTP security headers for the web app."""
from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections import defaultdict, deque

from ..store.db import Store

SESSION_TTL_S = 12 * 3600            # longer than any contest day
COOKIE = "oj_session"

SECURITY_HEADERS = {
    # no inline script or style: only files from this origin (XSS through a display name has nowhere to run)
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; "
                               "frame-ancestors 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "X-Frame-Options": "DENY",
}


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(store: Store, user_id: int, now: float | None = None) -> str:
    t = time.time() if now is None else now
    token = secrets.token_urlsafe(32)
    with store.db:
        store.db.execute("DELETE FROM sessions WHERE expires_at < ?", (t,))
        store.db.execute("INSERT INTO sessions VALUES (?,?,?,?)", (_h(token), user_id, t, t + SESSION_TTL_S))
    return token


def session_user(store: Store, token: str | None, now: float | None = None) -> dict | None:
    if not token or len(token) > 128:
        return None
    t = time.time() if now is None else now
    r = store.db.execute("SELECT u.id, u.username, u.display_name, u.role FROM sessions s JOIN users u ON u.id = s.user_id "
                         "WHERE s.token_hash=? AND s.expires_at > ? AND u.disabled = 0", (_h(token), t)).fetchone()
    return dict(r) if r else None


def delete_session(store: Store, token: str | None) -> None:
    if token:
        with store.db:
            store.db.execute("DELETE FROM sessions WHERE token_hash=?", (_h(token),))


class LoginThrottle:
    """At most `limit` failed logins per (username) and per (client IP) in `window_s`.
    In-process memory: one web process. Several processes behind a load balancer need a shared store."""

    def __init__(self, limit: int = 5, window_s: float = 300):
        self.limit, self.window = limit, window_s
        self.fails: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def _trim(self, q: deque, t: float):
        while q and q[0] < t - self.window:
            q.popleft()

    def retry_after(self, keys: list[str], now: float | None = None) -> float:
        t = time.time() if now is None else now
        with self.lock:
            wait = 0.0
            for k in keys:
                q = self.fails[k]
                self._trim(q, t)
                if len(q) >= self.limit:
                    wait = max(wait, q[0] + self.window - t)
            return wait

    def failed(self, keys: list[str], now: float | None = None):
        t = time.time() if now is None else now
        with self.lock:
            for k in keys:
                self.fails[k].append(t)

    def succeeded(self, username_key: str):
        with self.lock:
            self.fails.pop(username_key, None)


def same_origin(origin: str | None, referer: str | None, host: str | None) -> bool:
    """CSRF check for cookie-authenticated unsafe requests: Origin (or Referer) must name this host.
    (SameSite=Lax already keeps the cookie off cross-site POSTs; this is the second layer.)"""
    src = origin or referer
    if not src or not host:
        return False
    rest = src.split("://", 1)[-1]
    return rest.split("/", 1)[0] == host
