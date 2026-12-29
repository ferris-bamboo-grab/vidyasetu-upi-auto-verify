"""Render Background Worker entrypoint for VidyaSetu UPI Gmail IMAP poller.

Render start command:
    python worker.py
"""

import logging
import os
from decimal import Decimal

from upi.hooks import UpiHooks, configure_hooks
from upi.db import init_db
from upi.services.poller import run_poller_forever

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")


def _build_hooks() -> UpiHooks:
    def mark_invoice_paid(invoice_id: str, order_id: str, utr: str, amount: Decimal) -> str:
        # Hook into existing VidyaSetu fees/invoice settlement function here
        return f"RCPT-{order_id}"

    def notify_student(student_id: str, title: str, msg: str) -> None:
        # Hook into existing VidyaSetu notification service here
        logging.info("Notify student=%s title=%s", student_id, title)

    return UpiHooks(
        get_current_user=lambda: None,
        get_invoice=lambda _invoice_id: None,
        mark_invoice_paid=mark_invoice_paid,
        notify_student=notify_student,
    )


if __name__ == "__main__":
    init_db(os.environ.get("DATABASE_URL"))
    configure_hooks(_build_hooks())
    run_poller_forever(interval_seconds=10)
