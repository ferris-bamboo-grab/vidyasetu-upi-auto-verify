"""Settings, audit logging, atomic invoice settlement, and admin review actions."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional
from sqlalchemy import select
from sqlalchemy.orm import Session

from upi.hooks import get_hooks
from upi.db import get_session
from upi.models import UpiAuditLog, UpiPaymentOrder, UpiSetting, utcnow
from upi.security import encrypt_secret


def to_money(value: Decimal | float | int | str) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def log_audit(
    session: Session,
    action: str,
    actor_type: str = "SYSTEM",
    actor_id: Optional[str] = None,
    order_id: Optional[str] = None,
    metadata: Optional[dict] = None,
) -> None:
    session.add(
        UpiAuditLog(
            order_id=order_id,
            actor_type=actor_type,
            actor_id=actor_id,
            action=action,
            metadata_json=metadata or {},
        )
    )


def get_or_create_settings(session: Session) -> UpiSetting:
    setting = session.get(UpiSetting, 1)
    if setting is None:
        setting = UpiSetting(id=1, is_enabled=False)
        session.add(setting)
        session.flush()
    return setting


def is_upi_enabled() -> bool:
    try:
        with get_session() as session:
            setting = session.get(UpiSetting, 1)
            return bool(setting and setting.is_enabled and setting.upi_id)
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
    admin_id: str,
) -> UpiSetting:
    setting = get_or_create_settings(session)
    setting.upi_id = upi_id.strip()
    setting.payee_name = payee_name.strip()
    setting.imap_email = imap_email.strip()
    setting.is_enabled = bool(is_enabled)
    setting.updated_by = admin_id
    setting.updated_at = utcnow()
    if imap_app_password_plain and imap_app_password_plain.strip():
        setting.imap_app_password_enc = encrypt_secret(imap_app_password_plain.strip())

    log_audit(
        session,
        action="SETTINGS_UPDATED",
        actor_type="ADMIN",
        actor_id=admin_id,
        metadata={
            "upi_id": setting.upi_id,
            "payee_name": setting.payee_name,
            "imap_email": setting.imap_email,
            "is_enabled": setting.is_enabled,
            "password_updated": bool(imap_app_password_plain and imap_app_password_plain.strip()),
        },
    )
    return setting


def settle_order_paid(
    session: Session,
    order: UpiPaymentOrder,
    utr: str,
    *,
    actor_type: str,
    actor_id: Optional[str],
    action: str,
    now: datetime,
) -> UpiPaymentOrder:
    clean_utr = utr.strip().upper()
    existing = session.execute(
        select(UpiPaymentOrder).where(UpiPaymentOrder.utr == clean_utr)
    ).scalar_one_or_none()
    if existing and existing.id != order.id:
        log_audit(
            session,
            action="DUPLICATE_UTR_BLOCKED",
            actor_type=actor_type,
            actor_id=actor_id,
            order_id=order.id,
            metadata={"utr": clean_utr, "existing_order_id": existing.id},
        )
        raise ValueError(f"UTR {clean_utr} has already been used for another order.")

    hooks = get_hooks()
    receipt_no = hooks.mark_invoice_paid(
        order.invoice_id,
        order.id,
        clean_utr,
        to_money(order.unique_amount),
    )

    order.status = "PAID"
    order.utr = clean_utr
    order.paid_at = as_utc(now)
    order.receipt_number = receipt_no or f"RCPT-{order.id}"
    session.flush()

    log_audit(
        session,
        action=action,
        actor_type=actor_type,
        actor_id=actor_id,
        order_id=order.id,
        metadata={"utr": clean_utr, "receipt_number": order.receipt_number},
    )
    hooks.notify_student(
        order.student_id,
        f"Payment Confirmed ({order.receipt_number})",
        (
            f"Your UPI payment of ₹{to_money(order.unique_amount):.2f} for invoice {order.invoice_id} "
            f"is verified (UTR: {clean_utr}). Receipt: {order.receipt_number}."
        ),
    )
    return order


def admin_approve_late_order(
    session: Session,
    *,
    order_id: str,
    admin_id: str,
    now: Optional[datetime] = None,
) -> UpiPaymentOrder:
    ts = as_utc(now or utcnow())
    order = session.get(UpiPaymentOrder, order_id)
    if not order:
        raise ValueError("Payment order not found.")
    if order.status != "LATE_PAID":
        raise ValueError(f"Only LATE_PAID orders can be approved (current: {order.status}).")
    if not order.utr:
        raise ValueError("Cannot approve an order without a UTR.")

    order.reviewed_by = admin_id
    order.reviewed_at = ts
    return settle_order_paid(
        session,
        order,
        order.utr,
        actor_type="ADMIN",
        actor_id=admin_id,
        action="ADMIN_APPROVED_LATE_PAID",
        now=ts,
    )


def admin_reject_late_order(
    session: Session,
    *,
    order_id: str,
    admin_id: str,
    reason: str = "Rejected by admin during review.",
    now: Optional[datetime] = None,
) -> UpiPaymentOrder:
    ts = as_utc(now or utcnow())
    order = session.get(UpiPaymentOrder, order_id)
    if not order:
        raise ValueError("Payment order not found.")
    if order.status != "LATE_PAID":
        raise ValueError(f"Only LATE_PAID orders can be rejected (current: {order.status}).")

    order.status = "REJECTED"
    order.failure_reason = reason.strip()
    order.reviewed_by = admin_id
    order.reviewed_at = ts
    session.flush()

    log_audit(
        session,
        action="ADMIN_REJECTED_LATE_PAID",
        actor_type="ADMIN",
        actor_id=admin_id,
        order_id=order.id,
        metadata={"reason": order.failure_reason, "utr": order.utr},
    )
    get_hooks().notify_student(
        order.student_id,
        f"Payment Review Update ({order.id})",
        f"Your late payment for invoice {order.invoice_id} was rejected: {order.failure_reason}",
    )
    return order
