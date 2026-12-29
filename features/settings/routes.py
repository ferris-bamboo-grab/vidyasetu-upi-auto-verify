"""Admin settings routes (GET/POST settings + POST IMAP connection test)."""

from __future__ import annotations

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from extensions import get_session
from features.settings.service import check_imap_connection, get_or_create_settings, update_settings
from shared.security import admin_required, csrf_protected, get_csrf_token

settings_bp = Blueprint("settings", __name__, url_prefix="/admin/settings")


@settings_bp.route("", methods=["GET", "POST"])
@admin_required
@csrf_protected
def index():
    if request.method == "POST":
        with get_session() as db:
            _, error = update_settings(
                db,
                upi_id=request.form.get("upi_id", ""),
                payee_name=request.form.get("payee_name", ""),
                imap_email=request.form.get("imap_email", ""),
                imap_app_password_plain=request.form.get("imap_app_password", ""),
                is_enabled=request.form.get("is_enabled") == "on",
                admin_username=session["admin_username"],
            )
        if error:
            flash(error, "danger")
        else:
            flash("UPI settings saved securely.", "success")
            return redirect(url_for("settings.index"))

    with get_session() as db:
        st = get_or_create_settings(db)
        view = {
            "upi_id": st.upi_id,
            "payee_name": st.payee_name,
            "imap_email": st.imap_email,
            "has_app_password": st.has_app_password,
            "is_enabled": st.is_enabled,
        }

    return render_template("settings/settings.html", setting=view, csrf_token=get_csrf_token())


@settings_bp.route("/test", methods=["POST"])
@admin_required
@csrf_protected
def test_imap():
    with get_session() as db:
        ok, msg = check_imap_connection(db, admin_username=session["admin_username"])
    flash(msg, "success" if ok else "danger")
    return redirect(url_for("settings.index"))
