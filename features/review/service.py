"""Admin payment review service: filter/search, approve/reject late orders, CSV export."""

from __future__ import annotations

import csv
import io
from datetime import datetime
from decimal import Decimal
from typing import Optional
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from extensions import utcnow
from features.orders.models import PaymentOrder
from features.orders.service import as_utc, mark_order_paid
from shared.audit import AuditLog, log_audit


def query_payments(session: Session, *, status_filter: str = "ALL", query_text: str = "") -> dict:
    sf = (status_filter or "ALL").upper()
    stmt = select(PaymentOrder).order_by(PaymentOrder.created_at.desc())
    if sf == "FAILED":
        stmt = stmt.where(PaymentOrder.status.in_(("FAILED", "REJECTED", "EXPIRED")))
    elif sf in ("PENDING", "PAID", "LATE_PAID"):
        stmt = stmt.where(PaymentOrder.status == sf)

    q = (query_text or "").strip()
    if q:
        like = f"%{q}%"
        stmt = stmt.where(
            or_(
                PaymentOrder.id.ilike(like),
                PaymentOrder.reference_id.ilike(like),
                PaymentOrder.payer_name.ilike(like),
                PaymentOrder.utr.ilike(like),
            )
        )

    orders = [o.to_dict() for o in session.execute(stmt.limit(200)).scalars().all()]
    all_rows = session.execute(select(PaymentOrder.status, PaymentOrder.unique_amount)).all()
    counts = {
        "ALL": len(all_rows),
        "PENDING": sum(1 for s, _ in all_rows if s == "PENDING"),
        "PAID": sum(1 for s, _ in all_rows if s == "PAID"),
        "LATE_PAID": sum(1 for s, _ in all_rows if s == "LATE_PAID"),
        "FAILED": sum(1 for s, _ in all_rows if s in ("FAILED", "REJECTED", "EXPIRED")),
    }
    total_paid = sum((Decimal(str(a)) for s, a in all_rows if s == "PAID"), Decimal("0.00"))
    return {"orders": orders, "counts": counts, "total_paid": f"{total_paid:.2f}"}


def get_payment_detail(session: Session, order_id: str) -> Optional[tuple[dict, list[dict]]]:
    order = session.get(PaymentOrder, order_id)
    if not order:
        return None
    logs = (
        session.execute(
            select(AuditLog).where(AuditLog.order_id == order_id).order_by(AuditLog.created_at.desc())
        )
        .scalars()
        .all()
    )
    audit_list = [
        {
            "action": l.action,
            "actor": f"{l.actor_type}:{l.actor_id or 'system'}",
            "metadata": l.metadata_json or {},
            "created_at": l.created_at.isoformat() if l.created_at else "",
        }
        for l in logs
    ]
    return order.to_dict(), audit_list


def approve_late_order(
    session: Session,
    *,
    order_id: str,
    admin_username: str,
    now: Optional[datetime] = None,
) -> PaymentOrder:
    ts = as_utc(now or utcnow())
    order = session.get(PaymentOrder, order_id)
    if not order:
        raise ValueError("Order not found.")
    if order.status != "LATE_PAID":
        raise ValueError(f"Only LATE_PAID orders can be approved (current: {order.status}).")
    if not order.utr:
        raise ValueError("Cannot approve an order without a UTR.")
    order.reviewed_by = admin_username
    order.reviewed_at = ts
    return mark_order_paid(
        session,
        order,
        order.utr,
        actor_type="ADMIN",
        actor_id=admin_username,
        action="ADMIN_APPROVED_LATE_PAID",
        now=ts,
    )


def reject_late_order(
    session: Session,
    *,
    order_id: str,
    admin_username: str,
    reason: str = "Rejected by admin.",
    now: Optional[datetime] = None,
) -> PaymentOrder:
    ts = as_utc(now or utcnow())
    order = session.get(PaymentOrder, order_id)
    if not order:
        raise ValueError("Order not found.")
    if order.status != "LATE_PAID":
        raise ValueError(f"Only LATE_PAID orders can be rejected (current: {order.status}).")
    order.status = "REJECTED"
    order.failure_reason = (reason or "Rejected by admin.").strip()
    order.reviewed_by = admin_username
    order.reviewed_at = ts
    session.flush()
    log_audit(
        session,
        "ADMIN_REJECTED_LATE_PAID",
        actor_type="ADMIN",
        actor_id=admin_username,
        order_id=order.id,
        metadata={"reason": order.failure_reason, "utr": order.utr},
    )
    return order


def export_csv(session: Session, *, status_filter: str = "ALL", query_text: str = "") -> str:
    data = query_payments(session, status_filter=status_filter, query_text=query_text)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Order ID", "Reference", "Payer", "Base Amount", "Unique Amount", "Status", "UTR", "Receipt", "Created At"])
    for o in data["orders"]:
        writer.writerow([o["id"], o["reference_id"], o["payer_name"], o["base_amount"], o["unique_amount"], o["status"], o["utr"], o["receipt_number"], o["created_at"]])
    return buf.getvalue()
