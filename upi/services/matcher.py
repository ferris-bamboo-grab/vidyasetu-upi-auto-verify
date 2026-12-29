"""Exact amount + unused UTR reconciliation for bank/FamPay alerts and student UTR entry."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional
from sqlalchemy import and_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from upi.forms import validate_utr_input
from upi.models import UpiEmailCredit, UpiPaymentOrder, utcnow
from upi.services.settlement import as_utc, log_audit, settle_order_paid, to_money


def process_detected_credit_email(
    session: Session,
    *,
    message_uid: str,
    mailbox: str,
    sender_email: str,
    sender_domain: str,
    subject: str,
    amount: Decimal,
    utr: str,
    received_at: Optional[datetime] = None,
    raw_snippet: str = "",
    now: Optional[datetime] = None,
) -> dict:
    ts = as_utc(now or utcnow())
    clean_amount = to_money(amount)
    clean_utr = utr.strip().upper()

    if session.execute(select(UpiEmailCredit).where(UpiEmailCredit.utr == clean_utr)).scalar_one_or_none():
        log_audit(
            session,
            action="DUPLICATE_EMAIL_UTR_IGNORED",
            actor_type="SYSTEM",
            metadata={"utr": clean_utr, "amount": f"{clean_amount:.2f}"},
        )
        return {"status": "duplicate_utr", "utr": clean_utr}

    dup_order = session.execute(
        select(UpiPaymentOrder).where(UpiPaymentOrder.utr == clean_utr)
    ).scalar_one_or_none()
    if dup_order:
        log_audit(
            session,
            action="DUPLICATE_UTR_BLOCKED",
            actor_type="SYSTEM",
            order_id=dup_order.id,
            metadata={"utr": clean_utr, "amount": f"{clean_amount:.2f}"},
        )
        return {"status": "duplicate_utr", "utr": clean_utr}

    credit = UpiEmailCredit(
        message_uid=str(message_uid),
        mailbox=mailbox,
        sender_email=sender_email,
        sender_domain=sender_domain,
        subject=subject[:500] if subject else "",
        amount=clean_amount,
        utr=clean_utr,
        received_at=as_utc(received_at) if received_at else ts,
        raw_snippet=raw_snippet[:500] if raw_snippet else "",
    )
    session.add(credit)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        return {"status": "duplicate_utr", "utr": clean_utr}

    pending_order = session.execute(
        select(UpiPaymentOrder)
        .where(
            and_(
                UpiPaymentOrder.unique_amount == clean_amount,
                UpiPaymentOrder.status == "PENDING",
                UpiPaymentOrder.expires_at >= ts,
            )
        )
        .order_by(UpiPaymentOrder.created_at.desc())
    ).scalars().first()

    if pending_order:
        settle_order_paid(
            session,
            pending_order,
            clean_utr,
            actor_type="SYSTEM",
            actor_id="gmail_imap_service",
            action="AUTO_MATCHED_PAID",
            now=ts,
        )
        credit.matched_order_id = pending_order.id
        return {"status": "matched_paid", "order_id": pending_order.id, "utr": clean_utr}

    expired_order = session.execute(
        select(UpiPaymentOrder)
        .where(
            and_(
                UpiPaymentOrder.unique_amount == clean_amount,
                UpiPaymentOrder.status.in_(("PENDING", "EXPIRED")),
                UpiPaymentOrder.expires_at < ts,
            )
        )
        .order_by(UpiPaymentOrder.created_at.desc())
    ).scalars().first()

    if expired_order:
        expired_order.status = "LATE_PAID"
        expired_order.utr = clean_utr
        expired_order.failure_reason = "Payment received after 15-minute expiry; awaiting admin review."
        credit.matched_order_id = expired_order.id
        session.flush()
        log_audit(
            session,
            action="LATE_PAYMENT_FLAGGED",
            actor_type="SYSTEM",
            actor_id="gmail_imap_service",
            order_id=expired_order.id,
            metadata={"utr": clean_utr, "amount": f"{clean_amount:.2f}"},
        )
        return {"status": "late_paid", "order_id": expired_order.id, "utr": clean_utr}

    log_audit(
        session,
        action="UNMATCHED_CREDIT_STORED",
        actor_type="SYSTEM",
        metadata={"utr": clean_utr, "amount": f"{clean_amount:.2f}", "sender_domain": sender_domain},
    )
    return {"status": "unmatched", "utr": clean_utr}


def verify_student_submitted_utr(
    session: Session,
    *,
    order_id: str,
    student_id: str,
    submitted_utr: str,
    now: Optional[datetime] = None,
) -> tuple[bool, str]:
    ts = as_utc(now or utcnow())
    clean_utr, err = validate_utr_input(submitted_utr)
    if err or not clean_utr:
        return False, err or "Invalid UTR."

    order = session.get(UpiPaymentOrder, order_id)
    if not order or order.student_id != str(student_id):
        return False, "Payment order not found."
    if order.status == "PAID":
        return True, "This payment is already confirmed."

    existing = session.execute(
        select(UpiPaymentOrder).where(UpiPaymentOrder.utr == clean_utr)
    ).scalar_one_or_none()
    if existing and existing.id != order.id:
        log_audit(
            session,
            action="DUPLICATE_UTR_BLOCKED",
            actor_type="STUDENT",
            actor_id=str(student_id),
            order_id=order.id,
            metadata={"utr": clean_utr, "existing_order_id": existing.id},
        )
        return False, "This UTR has already been used for another payment."

    credit = session.execute(
        select(UpiEmailCredit).where(UpiEmailCredit.utr == clean_utr)
    ).scalar_one_or_none()
    if not credit:
        return False, "UTR not yet detected in bank alerts. Please wait 30 seconds and retry."

    if credit.matched_order_id and credit.matched_order_id != order.id:
        return False, "This UTR is already linked to another payment order."

    if to_money(credit.amount) != to_money(order.unique_amount):
        return False, (
            f"Amount mismatch: bank alert shows ₹{credit.amount:.2f}, "
            f"expected ₹{order.unique_amount:.2f}."
        )

    if as_utc(order.expires_at) < ts:
        order.status = "LATE_PAID"
        order.utr = clean_utr
        order.failure_reason = "Matched UTR submitted after expiry; awaiting admin review."
        credit.matched_order_id = order.id
        log_audit(
            session,
            action="LATE_PAYMENT_FLAGGED",
            actor_type="STUDENT",
            actor_id=str(student_id),
            order_id=order.id,
            metadata={"utr": clean_utr},
        )
        return False, "Payment arrived after expiry and has been sent for admin review."

    settle_order_paid(
        session,
        order,
        clean_utr,
        actor_type="STUDENT",
        actor_id=str(student_id),
        action="STUDENT_UTR_MATCHED_PAID",
        now=ts,
    )
    credit.matched_order_id = order.id
    return True, f"Payment verified! Receipt: {order.receipt_number}"
