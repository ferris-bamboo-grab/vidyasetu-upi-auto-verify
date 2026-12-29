"""Shared pytest fixture for UPI Auto-Verify feature tests."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from flask import Flask

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from upi.hooks import InvoiceDTO, UpiHooks, register_upi_feature
from upi.db import get_session, init_db
from upi.models import Base
from upi.services.settlement import update_settings


@pytest.fixture()
def upi_env(monkeypatch, tmp_path):
    key = Fernet.generate_key().decode("utf-8")
    monkeypatch.setenv("UPI_ENCRYPTION_KEY", key)
    db_url = f"sqlite:///{tmp_path / 'upi_test.db'}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    engine = init_db(db_url)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)

    paid_invoices: dict[str, dict] = {}
    notifications: list[dict] = []
    current_user = {"id": "stu-1", "role": "student"}
    invoices = {
        "INV-101": InvoiceDTO("INV-101", "stu-1", "Aarav Sharma", Decimal("500.00")),
        "INV-102": InvoiceDTO("INV-102", "stu-2", "Diya Patil", Decimal("500.00")),
    }

    def mark_invoice_paid(invoice_id, order_id, utr, amount):
        paid_invoices[invoice_id] = {"order_id": order_id, "utr": utr, "amount": amount}
        invoices[invoice_id].is_paid = True
        return f"RCPT-{invoice_id}"

    def notify_student(student_id, title, msg):
        notifications.append({"student_id": student_id, "title": title, "msg": msg})

    app = Flask(
        __name__,
        template_folder=str(ROOT / "templates"),
        static_folder=str(ROOT / "static"),
    )
    app.secret_key = "test-secret"
    register_upi_feature(
        app,
        hooks=UpiHooks(
            get_current_user=lambda: current_user,
            get_invoice=lambda iid: invoices.get(iid),
            mark_invoice_paid=mark_invoice_paid,
            notify_student=notify_student,
        ),
    )

    with get_session() as s:
        update_settings(
            s,
            upi_id="vidyasetu@okaxis",
            payee_name="VidyaSetu School",
            imap_email="alerts@gmail.com",
            imap_app_password_plain="abcd efgh ijkl mnop",
            is_enabled=True,
            admin_id="admin-1",
        )

    return {
        "app": app,
        "paid_invoices": paid_invoices,
        "notifications": notifications,
        "current_user": current_user,
    }
