from datetime import datetime, timedelta, timezone
from decimal import Decimal

from upi.db import get_session
from upi.models import UpiPaymentOrder
from upi.security import is_allowed_sender_domain
from upi.services.poller import parse_credit_email
from upi.services.matcher import process_detected_credit_email
from upi.services.orders import create_payment_order


def test_correct_email_match_becomes_paid(upi_env):
    now = datetime(2026, 12, 29, 7, 0, tzinfo=timezone.utc)
    with get_session() as s:
        order = create_payment_order(s, invoice_id="INV-101", student_id="stu-1", student_name="Aarav", base_amount=Decimal("500.00"), now=now)
        res = process_detected_credit_email(
            s,
            message_uid="1001",
            mailbox="INBOX",
            sender_email="alerts@hdfcbank.net",
            sender_domain="hdfcbank.net",
            subject="UPI Credit Alert",
            amount=order.unique_amount,
            utr="436412345678",
            now=now + timedelta(minutes=2),
        )
        assert res["status"] == "matched_paid"
        saved = s.get(UpiPaymentOrder, order.id)
        assert saved.status == "PAID"
        assert saved.receipt_number == "RCPT-INV-101"
    assert "INV-101" in upi_env["paid_invoices"]
    assert len(upi_env["notifications"]) == 1


def test_wrong_amount_does_not_become_paid(upi_env):
    now = datetime(2026, 12, 29, 7, 0, tzinfo=timezone.utc)
    with get_session() as s:
        order = create_payment_order(s, invoice_id="INV-101", student_id="stu-1", student_name="Aarav", base_amount=Decimal("500.00"), now=now)
        res = process_detected_credit_email(
            s,
            message_uid="1002",
            mailbox="INBOX",
            sender_email="alerts@fampay.in",
            sender_domain="fampay.in",
            subject="Payment Received",
            amount=Decimal("500.09"),
            utr="436499999999",
            now=now + timedelta(minutes=1),
        )
        assert res["status"] == "unmatched"
        assert s.get(UpiPaymentOrder, order.id).status == "PENDING"
    assert "INV-101" not in upi_env["paid_invoices"]


def test_parser_and_sender_whitelist(upi_env):
    assert is_allowed_sender_domain("alerts.hdfcbank.net") is True
    assert is_allowed_sender_domain("fampay.in") is True
    assert is_allowed_sender_domain("evil-hdfcbank.net.attacker.com") is False
    assert parse_credit_email(
        "You received ₹500.01",
        "Your FamPay account has been credited with Rs. 500.01 via UPI Ref No: 436412340001.",
    ) == (Decimal("500.01"), "436412340001")
    assert parse_credit_email(
        "Rs. 500.01 debited",
        "Your account has been debited by Rs. 500.01. Ref 436412340002.",
    ) is None
