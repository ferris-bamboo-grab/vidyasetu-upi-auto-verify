"""Payment order creation with concurrency-safe unique paise allocation and 15-min expiry."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional
from sqlalchemy import and_, select, text
from sqlalchemy.orm import Session

from upi.models import UpiPaymentOrder, utcnow
from upi.services.qr import build_upi_uri
from upi.services.settlement import as_utc, get_or_create_settings, log_audit, to_money

ORDER_EXPIRY_MINUTES = 15


def _allocate_unique_amount(session: Session, base_amount: Decimal, now: datetime) -> Decimal:
    dialect = session.bind.dialect.name if session.bind is not None else ""
    if dialect == "postgresql":
        lock_key = int(base_amount * 100) % (2**31 - 1)
        session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_key})

    active_amounts = {
        to_money(row[0])
        for row in session.execute(
            select(UpiPaymentOrder.unique_amount).where(
                and_(
                    UpiPaymentOrder.base_amount == base_amount,
                    UpiPaymentOrder.status == "PENDING",
                    UpiPaymentOrder.expires_at > now,
                )
            )
        ).all()
    }

    for paise_offset in range(0, 100):
        candidate = to_money(base_amount + Decimal(paise_offset) / Decimal("100"))
        if candidate not in active_amounts:
            return candidate

    raise RuntimeError("Too many concurrent pending UPI orders for this fee amount.")


def create_payment_order(
    session: Session,
    *,
    invoice_id: str,
    student_id: str,
    student_name: str,
    base_amount: Decimal,
    now: Optional[datetime] = None,
) -> UpiPaymentOrder:
    setting = get_or_create_settings(session)
    if not setting.is_enabled or not setting.upi_id:
        raise ValueError("UPI auto-verify payments are currently disabled.")

    ts = as_utc(now or utcnow())
    base = to_money(base_amount)
    if base <= Decimal("0.00"):
        raise ValueError("Invoice amount must be greater than zero.")

    stale = session.execute(
        select(UpiPaymentOrder).where(
            and_(UpiPaymentOrder.status == "PENDING", UpiPaymentOrder.expires_at <= ts)
        )
    ).scalars().all()
    for row in stale:
        row.status = "EXPIRED"

    unique_amount = _allocate_unique_amount(session, base, ts)
    order_id = f"VS{ts.strftime('%y%m%d%H%M')}{secrets.token_hex(3).upper()}"
    upi_uri = build_upi_uri(setting.upi_id, setting.payee_name, unique_amount, order_id)

    order = UpiPaymentOrder(
        id=order_id,
        invoice_id=str(invoice_id),
        student_id=str(student_id),
        student_name=student_name,
        base_amount=base,
        unique_amount=unique_amount,
        status="PENDING",
        upi_uri=upi_uri,
        expires_at=ts + timedelta(minutes=ORDER_EXPIRY_MINUTES),
        created_at=ts,
    )
    session.add(order)
    session.flush()

    log_audit(
        session,
        action="ORDER_CREATED",
        actor_type="STUDENT",
        actor_id=str(student_id),
        order_id=order.id,
        metadata={
            "invoice_id": order.invoice_id,
            "base_amount": f"{base:.2f}",
            "unique_amount": f"{unique_amount:.2f}",
            "expires_at": order.expires_at.isoformat(),
        },
    )
    return order
