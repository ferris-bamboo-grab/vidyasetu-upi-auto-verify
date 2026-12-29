"""Student request/response routes for Pay Now, QR display, status polling, UTR entry, and receipt."""

from __future__ import annotations

from flask import Response, abort, flash, jsonify, redirect, render_template, request, url_for

from upi.hooks import get_hooks, upi_student_bp
from upi.db import get_session
from upi.models import UpiPaymentOrder
from upi.security import csrf_protected, get_csrf_token, rate_limit, require_login
from upi.services.matcher import verify_student_submitted_utr
from upi.services.orders import create_payment_order
from upi.services.qr import generate_qr_png_bytes
from upi.services.settlement import is_upi_enabled


def _load_authorized_order(order_id: str, user: dict) -> dict:
    with get_session() as session:
        order = session.get(UpiPaymentOrder, order_id)
        if not order:
            abort(404, description="Payment order not found.")
        if order.student_id != str(user.get("id")) and str(user.get("role", "")).lower() != "admin":
            abort(403, description="Access denied.")
        return order.to_dict()


@upi_student_bp.route("/pay/<invoice_id>", methods=["POST"])
@require_login()
@csrf_protected
@rate_limit(max_requests=10, window_seconds=60, scope="upi_create")
def pay_now(invoice_id: str):
    if not is_upi_enabled():
        abort(404, description="UPI payments are currently disabled.")

    hooks = get_hooks()
    user = hooks.get_current_user()
    assert user is not None

    invoice = hooks.get_invoice(invoice_id)
    if not invoice:
        abort(404, description="Invoice not found.")
    if str(invoice.student_id) != str(user.get("id")) and str(user.get("role", "")).lower() != "admin":
        abort(403, description="You cannot pay another student's invoice.")
    if invoice.is_paid:
        flash("This invoice is already paid.", "info")
        return redirect(request.referrer or "/")

    with get_session() as session:
        order = create_payment_order(
            session,
            invoice_id=invoice.invoice_id,
            student_id=invoice.student_id,
            student_name=invoice.student_name,
            base_amount=invoice.amount_due,
        )
        order_id = order.id

    return redirect(url_for("upi_student.pay_page", order_id=order_id))


@upi_student_bp.route("/order/<order_id>", methods=["GET"])
@require_login()
def pay_page(order_id: str):
    user = get_hooks().get_current_user()
    assert user is not None
    order = _load_authorized_order(order_id, user)
    if order["status"] == "PAID":
        return redirect(url_for("upi_student.receipt", order_id=order_id))
    return render_template(
        "student/pay.html",
        order=order,
        csrf_token=get_csrf_token(),
    )


@upi_student_bp.route("/order/<order_id>/status", methods=["GET"])
@require_login()
def payment_status(order_id: str):
    user = get_hooks().get_current_user()
    assert user is not None
    order = _load_authorized_order(order_id, user)
    return render_template("student/status.html", order=order)


@upi_student_bp.route("/order/<order_id>/status.json", methods=["GET"])
@require_login()
@rate_limit(max_requests=40, window_seconds=60, scope="upi_poll")
def status_json(order_id: str):
    user = get_hooks().get_current_user()
    assert user is not None
    order = _load_authorized_order(order_id, user)
    return jsonify(
        {
            "id": order["id"],
            "status": order["status"],
            "utr": order["utr"],
            "receipt_number": order["receipt_number"],
        }
    )


@upi_student_bp.route("/order/<order_id>/qr.png", methods=["GET"])
@require_login()
def qr_png(order_id: str):
    user = get_hooks().get_current_user()
    assert user is not None
    order = _load_authorized_order(order_id, user)
    png = generate_qr_png_bytes(order["upi_uri"])
    return Response(png, mimetype="image/png", headers={"Cache-Control": "no-store"})


@upi_student_bp.route("/order/<order_id>/utr", methods=["POST"])
@require_login()
@csrf_protected
@rate_limit(max_requests=6, window_seconds=60, scope="upi_utr")
def submit_utr(order_id: str):
    user = get_hooks().get_current_user()
    assert user is not None
    with get_session() as session:
        ok, message = verify_student_submitted_utr(
            session,
            order_id=order_id,
            student_id=str(user.get("id")),
            submitted_utr=request.form.get("utr", ""),
        )
    flash(message, "success" if ok else "warning")
    if ok:
        return redirect(url_for("upi_student.receipt", order_id=order_id))
    return redirect(url_for("upi_student.pay_page", order_id=order_id))


@upi_student_bp.route("/order/<order_id>/receipt", methods=["GET"])
@require_login()
def receipt(order_id: str):
    user = get_hooks().get_current_user()
    assert user is not None
    order = _load_authorized_order(order_id, user)
    return render_template("student/receipt.html", order=order)
