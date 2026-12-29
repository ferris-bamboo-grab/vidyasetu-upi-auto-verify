from datetime import datetime, timedelta, timezone
from decimal import Decimal

from upi.db import get_session
from upi.models import UpiPaymentOrder
from upi.services.matcher import (
    process_detected_credit_email,
    verify_student_submitted_utr,
)
from upi.services.orders import create_payment_order


def test_duplicate_utr_is_blocked(upi_env):
    now = datetime(2026, 12, 29, 7, 0, tzinfo=timezone.utc)
    with get_session() as s:
        o1 = create_payment_order(s, invoice_id="INV-101", student_id="stu-1", student_name="Aarav", base_amount=Decimal("500.00"), now=now)
        o2 = create_payment_order(s, invoice_id="INV-102", student_id="stu-2", student_name="Diya", base_amount=Decimal("500.00"), now=now)

        first = process_detected_credit_email(
            s,
            message_uid="2001",
            mailbox="INBOX",
            sender_email="alerts@icicibank.com",
            sender_domain="icicibank.com",
            subject="Credited",
            amount=o1.unique_amount,
            utr="112233445566",
            now=now + timedelta(minutes=1),
        )
        assert first["status"] == "matched_paid"

        dup = process_detected_credit_email(
            s,
            message_uid="2002",
            mailbox="[Gmail]/Spam",
            sender_email="alerts@icicibank.com",
            sender_domain="icicibank.com",
            subject="Credited",
            amount=o2.unique_amount,
            utr="112233445566",
            now=now + timedelta(minutes=2),
        )
        assert dup["status"] == "duplicate_utr"
        assert s.get(UpiPaymentOrder, o2.id).status == "PENDING"

        ok, msg = verify_student_submitted_utr(
            s,
            order_id=o2.id,
            student_id="stu-2",
            submitted_utr="112233445566",
            now=now + timedelta(minutes=3),
        )
        assert ok is False
        assert "already been used" in msg
