"""Authentication service: bootstrap default admin and verify credentials."""

from __future__ import annotations

from typing import Optional
from sqlalchemy import select
from sqlalchemy.orm import Session
from werkzeug.security import check_password_hash, generate_password_hash

from features.auth.models import AdminUser
from shared.audit import log_audit


def ensure_default_admin(session: Session, username: str, password: str) -> AdminUser:
    existing = session.execute(
        select(AdminUser).where(AdminUser.username == username)
    ).scalar_one_or_none()
    if existing:
        return existing
    user = AdminUser(
        username=username.strip(),
        password_hash=generate_password_hash(password),
    )
    session.add(user)
    session.flush()
    return user


def authenticate_admin(session: Session, username: str, password: str) -> Optional[AdminUser]:
    clean_user = (username or "").strip()
    user = session.execute(
        select(AdminUser).where(AdminUser.username == clean_user)
    ).scalar_one_or_none()
    if user and check_password_hash(user.password_hash, password or ""):
        log_audit(session, "ADMIN_LOGIN_SUCCESS", actor_type="ADMIN", actor_id=user.username)
        return user
    log_audit(
        session,
        "ADMIN_LOGIN_FAILED",
        actor_type="ADMIN",
        actor_id=clean_user or "unknown",
    )
    return None
