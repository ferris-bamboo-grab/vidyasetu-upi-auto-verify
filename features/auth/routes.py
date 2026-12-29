"""Admin login and logout routes."""

from __future__ import annotations

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from extensions import get_session
from features.auth.service import authenticate_admin
from shared.security import csrf_protected, get_csrf_token, rate_limit

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


@auth_bp.route("/login", methods=["GET", "POST"])
@csrf_protected
@rate_limit(max_requests=10, window_seconds=60, scope="auth_login")
def login():
    if session.get("admin_username"):
        return redirect(url_for("review.payments"))

    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        with get_session() as db:
            user = authenticate_admin(db, username, password)
        if user:
            session["admin_username"] = user.username
            next_url = request.args.get("next") or url_for("review.payments")
            if not next_url.startswith("/"):
                next_url = url_for("review.payments")
            return redirect(next_url)
        flash("Invalid username or password.", "danger")

    return render_template("auth/login.html", csrf_token=get_csrf_token())


@auth_bp.route("/logout", methods=["POST"])
@csrf_protected
def logout():
    session.pop("admin_username", None)
    flash("Signed out.", "info")
    return redirect(url_for("auth.login"))
