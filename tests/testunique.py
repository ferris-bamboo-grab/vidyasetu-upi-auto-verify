from datetime import datetime, timezone
from decimal import Decimal

from upi.db import get_session
from upi.services.orders import create_payment_order


def test_two_same_amount_orders_get_different_paise(upi_env):
    now = datetime(2026, 12, 29, 7, 0, tzinfo=timezone.utc)
    with get_session() as s:
        o1 = create_payment_order(s, invoice_id="INV-101", student_id="stu-1", student_name="Aarav", base_amount=Decimal("500.00"), now=now)
        o2 = create_payment_order(s, invoice_id="INV-102", student_id="stu-2", student_name="Diya", base_amount=Decimal("500.00"), now=now)
        o3 = create_payment_order(s, invoice_id="INV-103", student_id="stu-3", student_name="Rohan", base_amount=Decimal("500.00"), now=now)
        assert (o1.unique_amount, o2.unique_amount, o3.unique_amount) == (
            Decimal("500.00"),
            Decimal("500.01"),
            Decimal("500.02"),
        )
        assert "pa=vidyasetu%40okaxis" in o2.upi_uri
        assert "am=500.01" in o2.upi_uri
        assert "cu=INR" in o2.upi_uri
        assert f"tn={o2.id}" in o2.upi_uri
