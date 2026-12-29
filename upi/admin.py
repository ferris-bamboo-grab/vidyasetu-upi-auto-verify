"""Admin request/response routes for UPI settings and payment review."""

from __future__ import annotations

from sqlalchemy import or_, select
from flask import abort, flash, redirect, render_template, request, url_for

from upi.hooks import get_hooks, upi_admin_bp
from upi.db import get_session
from upi.forms import parse_and_validate_settings_form
from upi.models import UpiAuditLog, UpiPaymentOrder
from upi.security import csrf_protected, get_csrf_token, require_login
from upi.services.settlement import (
    admin_approve_late_order,
    admin_reject_late_order,
    get_or_create_settings,
    update_settings,
)


@upi_admin_bp.route("/settings", methods=["GET", "POST"])
@require_login(role="admin")
@csrf_protected
def settings():
    user = get_hooks().get_current_user()
    assert user is not None

    if request.method == "POST":
        form_data, error = parse_and_validate_settings_form(request.form)
        if error or not form_data:
            flash(error or "Invalid settings.", "danger")
        else:
            with get_session() as session:
                update_settings(
                    session,
                    upi_id=form_data.upi_id,
                    payee_name=form_data.payee_name,
                    imap_email=form_data.imap_email,
                    imap_app_password_plain=form_data.imap_app_password,
                    is_enabled=form_data.is_enabled,
                    admin_id=str(user.get("id")),
                )
            flash("UPI Auto-Verify settings saved securely.", "success")
            return redirect(url_for("upi_admin.settings"))

    with get_session() as session:
        setting = get_or_create_settings(session)
        setting_view = {
            "upi_id": setting.upi_id,
            "payee_name": setting.payee_name,
            "imap_email": setting.imap_email,
            "has_app_password": setting.has_app_password,
            "is_enabled": setting.is_enabled,
            "updated_at": setting.updated_at,
        }

    return render_template(
        "admin/settings.html",
        setting=setting_view,
        csrf_token=get_csrf_token(),
    )


@upi_admin_bp.route("/payments", methods=["GET"])
@require_login(role="admin")
def payments():
    status_filter = request.args.get("status", "ALL").upper()
    query_text = request.args.get("q", "").strip()

    with get_session() as session:
        stmt = select(UpiPaymentOrder).order_by(UpiPaymentOrder.created_at.desc())
        if status_filter == "FAILED":
            stmt = stmt.where(UpiPaymentOrder.status.in_(("FAILED", "REJECTED", "EXPIRED")))
        elif status_filter in ("PENDING", "PAID", "LATE_PAID"):
            stmt = stmt.where(UpiPaymentOrder.status == status_filter)

        if query_text:
            like = f"%{query_text}%"
            stmt = stmt.where(
                or_(
                    UpiPaymentOrder.id.ilike(like),
                    UpiPaymentOrder.invoice_id.ilike(like),
                    UpiPaymentOrder.student_id.ilike(like),
                    UpiPaymentOrder.student_name.ilike(like),
                    UpiPaymentOrder.utr.ilike(like),
                )
            )

        orders = [o.to_dict() for o in session.execute(stmt.limit(200)).scalars().all()]
        all_statuses = [r[0] for r in session.execute(select(UpiPaymentOrder.status)).all()]
        counts = {
            "ALL": len(all_statuses),
            "PENDING": all_statuses.count("PENDING"),
            "PAID": all_statuses.count("PAID"),
            "LATE_PAID": all_statuses.count("LATE_PAID"),
            "FAILED": sum(1 for s in all_statuses if s in ("FAILED", "REJECTED", "EXPIRED")),
        }

    return render_template(
        "admin/payments.html",
        orders=orders,
        counts=counts,
        status_filter=status_filter,
        query_text=query_text,
        csrf_token=get_csrf_token(),
    )


@upi_admin_bp.route("/payments/<order_id>", methods=["GET"])
@require_login(role="admin")
def payment_detail(order_id: str):
    with get_session() as session:
        order = session.get(UpiPaymentOrder, order_id)
        if not order:
            abort(404, description="Payment order not found.")
        logs = (
            session.execute(
                select(UpiAuditLog)
                .where(UpiAuditLog.order_id == order_id)
                .order_by(UpiAuditLog.created_at.desc())
            )
            .scalars()
            .all()
        )
        order_data = order.to_dict()
        audit_data = [
            {
                "action": l.action,
                "actor_type": l.actor_type,
                "actor_id": l.actor_id or "system",
                "metadata": l.metadata_json or {},
                "created_at": l.created_at.isoformat() if l.created_at else "",
            }
            for l in logs
        ]

    return render_template(
        "admin/detail.html",
        order=order_data,
        audit_logs=audit_data,
        csrf_token=get_csrf_token(),
    )


@upi_admin_bp.route("/payments/<order_id>/approve", methods=["POST"])
@require_login(role="admin")
@csrf_protected
def approve_payment(order_id: str):
    user = get_hooks().get_current_user()
    assert user is not None
    try:
        with get_session() as session:
            order = admin_approve_late_order(session, order_id=order_id, admin_id=str(user.get("id")))
            flash(f"Approved order {order.id}. Receipt: {order.receipt_number}", "success")
    except ValueError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("upi_admin.payment_detail", order_id=order_id))


@upi_admin_bp.route("/payments/<order_id>/reject", methods=["POST"])
@require_login(role="admin")
@csrf_protected
def reject_payment(order_id: str):
    user = get_hooks().get_current_user()
    assert user is not None
    reason = request.form.get("reason", "Rejected by admin during review.")
    try:
        with get_session() as session:
            order = admin_reject_late_order(
                session, order_id=order_id, admin_id=str(user.get("id")), reason=reason
            )
            flash(f"Rejected late order {order.id}.", "info")
    except ValueError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("upi_admin.payment_detail", order_id=order_id))
