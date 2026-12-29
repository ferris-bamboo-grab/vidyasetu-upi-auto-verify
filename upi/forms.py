"""Lightweight form validation helpers (no mandatory WTForms dependency)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

UTR_PATTERN = re.compile(r"^[A-Za-z0-9]{10,22}$")
UPI_ID_PATTERN = re.compile(r"^[a-zA-Z0-9._\-]{2,256}@[a-zA-Z]{2,64}$")


@dataclass
class SettingsFormData:
    upi_id: str
    payee_name: str
    imap_email: str
    imap_app_password: Optional[str]
    is_enabled: bool


def parse_and_validate_settings_form(form: dict) -> tuple[Optional[SettingsFormData], Optional[str]]:
    upi_id = (form.get("upi_id") or "").strip()
    payee_name = (form.get("payee_name") or "").strip()
    imap_email = (form.get("imap_email") or "").strip()
    imap_app_password = (form.get("imap_app_password") or "").strip() or None
    is_enabled = form.get("is_enabled") == "on"

    if is_enabled:
        if not UPI_ID_PATTERN.match(upi_id):
            return None, "Enter a valid UPI ID (e.g. schoolfees@okaxis) before enabling."
        if not payee_name:
            return None, "Payee name is required before enabling."
    elif upi_id and not UPI_ID_PATTERN.match(upi_id):
        return None, "UPI ID format looks invalid."

    return (
        SettingsFormData(
            upi_id=upi_id,
            payee_name=payee_name,
            imap_email=imap_email,
            imap_app_password=imap_app_password,
            is_enabled=is_enabled,
        ),
        None,
    )


def validate_utr_input(raw_utr: str) -> tuple[Optional[str], Optional[str]]:
    clean = (raw_utr or "").strip().upper()
    if not UTR_PATTERN.match(clean):
        return None, "Please enter a valid 10–22 character alphanumeric UTR / reference number."
    return clean, None
