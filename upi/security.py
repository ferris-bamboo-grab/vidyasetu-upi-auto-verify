"""Security helpers: Fernet encryption, CSRF, rate limiting, sender whitelist, auth decorators."""

from __future__ import annotations

import base64
import hashlib
import os
import secrets
import time
from collections import defaultdict, deque
from functools import wraps
from threading import Lock
from typing import Callable, Optional
from cryptography.fernet import Fernet, InvalidToken
from flask import abort, request, session

ALLOWED_SENDER_DOMAINS: frozenset[str] = frozenset(
    {
        "hdfcbank.net",
        "hdfcbank.com",
        "icicibank.com",
        "sbi.co.in",
        "alerts.sbi.co.in",
        "onlinesbi.com",
        "axisbank.com",
        "kotak.com",
        "kotakbank.com",
        "fampay.in",
        "famapp.in",
        "yesbank.in",
        "pnb.co.in",
        "bankofbaroda.co.in",
        "canarabank.com",
        "indusind.com",
        "idfcfirstbank.com",
        "federalbank.co.in",
        "paytm.com",
        "phonepe.com",
    }
)


def _get_fernet() -> Fernet:
    raw = os.environ.get("UPI_ENCRYPTION_KEY", "").strip()
    if not raw:
        raise RuntimeError("UPI_ENCRYPTION_KEY environment variable is required.")
    try:
        return Fernet(raw.encode("utf-8"))
    except (ValueError, TypeError):
        derived = base64.urlsafe_b64encode(hashlib.sha256(raw.encode("utf-8")).digest())
        return Fernet(derived)


def encrypt_secret(plaintext: str) -> str:
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8") if plaintext else ""


def decrypt_secret(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise RuntimeError("Failed to decrypt Gmail App Password. Verify UPI_ENCRYPTION_KEY.") from exc


def is_allowed_sender_domain(domain: str) -> bool:
    clean = (domain or "").strip().lower().lstrip("@").rstrip(".")
    if not clean:
        return False
    return any(clean == d or clean.endswith("." + d) for d in ALLOWED_SENDER_DOMAINS)


def get_csrf_token() -> str:
    tok = session.get("_upi_csrf_token")
    if not tok:
        tok = secrets.token_urlsafe(32)
        session["_upi_csrf_token"] = tok
    return tok


def verify_csrf_token() -> None:
    expected = session.get("_upi_csrf_token", "")
    supplied = (
        request.form.get("csrf_token")
        or request.headers.get("X-CSRFToken")
        or request.headers.get("X-CSRF-Token")
        or ""
    )
    if not expected or not supplied or not secrets.compare_digest(expected, supplied):
        abort(403, description="Invalid or missing CSRF token.")


def csrf_protected(view_fn: Callable) -> Callable:
    @wraps(view_fn)
    def wrapper(*args, **kwargs):
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            verify_csrf_token()
        return view_fn(*args, **kwargs)

    return wrapper


class _SlidingWindowLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def allow(self, key: str, max_requests: int, window_seconds: int) -> bool:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            dq = self._hits[key]
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= max_requests:
                return False
            dq.append(now)
            return True


_limiter = _SlidingWindowLimiter()


def rate_limit(max_requests: int, window_seconds: int, scope: str = "upi") -> Callable:
    def decorator(view_fn: Callable) -> Callable:
        @wraps(view_fn)
        def wrapper(*args, **kwargs):
            ip = request.headers.get("X-Forwarded-For", request.remote_addr or "unknown").split(",")[0].strip()
            if not _limiter.allow(f"{scope}:{view_fn.__name__}:{ip}", max_requests, window_seconds):
                abort(429, description="Too many requests. Please wait a moment.")
            return view_fn(*args, **kwargs)

        return wrapper

    return decorator


def require_login(role: Optional[str] = None) -> Callable:
    from upi.hooks import get_hooks

    def decorator(view_fn: Callable) -> Callable:
        @wraps(view_fn)
        def wrapper(*args, **kwargs):
            user = get_hooks().get_current_user()
            if not user:
                abort(401, description="Authentication required.")
            if role and str(user.get("role", "")).lower() != role.lower():
                abort(403, description="Admin access required.")
            return view_fn(*args, **kwargs)

        return wrapper

    return decorator
