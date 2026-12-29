"""Settings service: read/update encrypted settings, toggle status, and IMAP self-test."""

from __future__ import annotations

import imaplib
import re
from typing import Optional
from sqlalchemy.orm import Session

from extensions import get_session, utcnow
from features.settings.models import UpiSetting
from shared.audit import log_audit
from shared.security import decrypt_secret, encrypt_secret

UPI_ID_REGEX = re.compile(r"^[a-zA-Z0-9._\-]{2,256}@[a-zA-Z]{2,64}$")


def get_or_create_settings(session: Session) -> UpiSetting:
    setting = session.get(UpiSetting, 1)
    if setting is None:
        setting = UpiSetting(id=1, is_enabled=False)
        session.add(setting)
        session.flush()
    return setting


def is_payments_enabled() -> bool:
    try:
        with get_session() as db:
            st = db.get(UpiSetting, 1)
            return bool(st and st.is_enabled and st.upi_id)
    except Exception:
        return False


def update_settings(
    session: Session,
    *,
    upi_id: str,
    payee_name: str,
    imap_email: str,
    imap_app_password_plain: Optional[str],
    is_enabled: bool,
    admin_username: str,
) -> tuple[Optional[UpiSetting], Optional[str]]:
    clean_upi = (upi_id or "").strip()
    clean_payee = (payee_name or "").strip()
    clean_email = (imap_email or "").strip()

    if is_enabled:
        if not UPI_ID_REGEX.match(clean_upi):
            return None, "Enter a valid UPI ID (e.g. merchant@okaxis) before enabling."
        if not clean_payee:
            return None, "Payee name is required before enabling."
    elif clean_upi and not UPI_ID_REGEX.match(clean_upi):
        return None, "UPI ID format looks invalid."

    setting = get_or_create_settings(session)
    setting.upi_id = clean_upi
    setting.payee_name = clean_payee
    setting.imap_email = clean_email
    setting.is_enabled = bool(is_enabled)
    setting.updated_by = admin_username
    setting.updated_at = utcnow()
    if imap_app_password_plain and imap_app_password_plain.strip():
        setting.imap_app_password_enc = encrypt_secret(imap_app_password_plain.strip())

    log_audit(
        session,
        "SETTINGS_UPDATED",
        actor_type="ADMIN",
        actor_id=admin_username,
        metadata={
            "upi_id": setting.upi_id,
            "payee_name": setting.payee_name,
            "imap_email": setting.imap_email,
            "is_enabled": setting.is_enabled,
            "password_updated": bool(imap_app_password_plain and imap_app_password_plain.strip()),
        },
    )
    return setting, None


def check_imap_connection(session: Session, *, admin_username: str) -> tuple[bool, str]:
    setting = session.get(UpiSetting, 1)
    if not setting or not setting.imap_email or not setting.imap_app_password_enc:
        return False, "Save your Gmail IMAP email and App Password first."

    password = decrypt_secret(setting.imap_app_password_enc)
    conn: Optional[imaplib.IMAP4_SSL] = None
    try:
        conn = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=15)
        conn.login(setting.imap_email, password)
        readable = []
        for box in ("INBOX", "[Gmail]/Spam"):
            st, _ = conn.select(f'"{box}"', readonly=True)
            if st == "OK":
                readable.append(box)
        log_audit(
            session,
            "IMAP_TEST_OK",
            actor_type="ADMIN",
            actor_id=admin_username,
            metadata={"folders": readable},
        )
        return True, f"Connected to {setting.imap_email}. Readable: {', '.join(readable)}."
    except Exception as exc:
        log_audit(
            session,
            "IMAP_TEST_FAILED",
            actor_type="ADMIN",
            actor_id=admin_username,
            metadata={"error": str(exc)},
        )
        return False, f"IMAP login failed: {exc}"
    finally:
        if conn is not None:
            try:
                conn.logout()
            except Exception:
                pass
