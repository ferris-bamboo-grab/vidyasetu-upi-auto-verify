from datetime import datetime, timedelta, timezone
from decimal import Decimal

from upi.db import get_session
from upi.models import UpiPaymentOrder
from upi.services.matcher import process_detected_credit_email
from upi.services.orders import create_payment_order
from upi.services.settlement import admin_approve_late_order


def test_expired_order_payment_goes_to_admin_review_and_approve(upi_env):
    now = datetime(2026, 12, 29, 7, 0, tzinfo=timezone.utc)
    with get_session() as s:
        order = create_payment_order(s, invoice_id="INV-101", student_id="stu-1", student_name="Aarav", base_amount=Decimal("500.00"), now=now)
        res = process_detected_credit_email(
            s,
            message_uid="3001",
            mailbox="[Gmail]/Spam",
            sender_email="alerts@sbi.co.in",
            sender_domain="sbi.co.in",
            subject="INR 500.00 credited",
            amount=order.unique_amount,
            utr="998877665544",
            now=now + timedelta(minutes=20),
        )
        assert res["status"] == "late_paid"
        assert s.get(UpiPaymentOrder, order.id).status == "LATE_PAID"
        assert "INV-101" not in upi_env["paid_invoices"]

        approved = admin_approve_late_order(s, order_id=order.id, admin_id="admin-1", now=now + timedelta(minutes=25))
        assert approved.status == "PAID"
        assert approved.reviewed_by == "admin-1"
    assert "INV-101" in upi_env["paid_invoices"]
