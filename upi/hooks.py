"""VidyaSetu UPI Auto-Verify Feature Package.

Registers admin and student blueprints cleanly without touching existing fees routes.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Callable, Optional
from flask import Blueprint, Flask

upi_admin_bp = Blueprint(
    "upi_admin",
    __name__,
    url_prefix="/admin/upi",
    template_folder="../templates",
    static_folder="../static",
)

upi_student_bp = Blueprint(
    "upi_student",
    __name__,
    url_prefix="/fees/upi",
    template_folder="../templates",
    static_folder="../static",
)


@dataclass
class InvoiceDTO:
    """Minimal read-only invoice snapshot from existing VidyaSetu fees models."""

    invoice_id: str
    student_id: str
    student_name: str
    amount_due: Decimal
    is_paid: bool = False


@dataclass
class UpiHooks:
    """Callbacks injected once from the host Flask app factory."""

    get_current_user: Callable[[], Optional[dict]]
    get_invoice: Callable[[str], Optional[InvoiceDTO]]
    mark_invoice_paid: Callable[[str, str, str, Decimal], Optional[str]]
    notify_student: Callable[[str, str, str], None]


_hooks: Optional[UpiHooks] = None


def configure_hooks(hooks: UpiHooks) -> None:
    global _hooks
    _hooks = hooks


def get_hooks() -> UpiHooks:
    if _hooks is None:
        raise RuntimeError(
            "UPI payment hooks are not configured. Call register_upi_feature(app, hooks=...) in create_app()."
        )
    return _hooks


def register_upi_feature(app: Flask, hooks: UpiHooks) -> None:
    """Mount admin and student UPI blueprints + template global flag."""
    configure_hooks(hooks)
    from upi import admin, student  # noqa: F401
    from upi.services.settlement import is_upi_enabled

    if "upi_admin" not in app.blueprints:
        app.register_blueprint(upi_admin_bp)
    if "upi_student" not in app.blueprints:
        app.register_blueprint(upi_student_bp)

    @app.context_processor
    def _inject_upi_flag():
        return {"upi_auto_verify_enabled": is_upi_enabled()}
