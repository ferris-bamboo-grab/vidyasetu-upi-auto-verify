from decimal import Decimal
import pytest

from upi.db import get_session
from upi.models import UpiSetting
from upi.security import decrypt_secret
from upi.services.orders import create_payment_order
from upi.services.settlement import is_upi_enabled, update_settings


def test_toggle_off_hides_pay_now_and_blocks_orders(upi_env):
    with get_session() as s:
        st = s.get(UpiSetting, 1)
        assert "abcd efgh" not in st.imap_app_password_enc
        assert decrypt_secret(st.imap_app_password_enc) == "abcd efgh ijkl mnop"

        update_settings(
            s,
            upi_id="vidyasetu@okaxis",
            payee_name="VidyaSetu School",
            imap_email="alerts@gmail.com",
            imap_app_password_plain=None,
            is_enabled=False,
            admin_id="admin-1",
        )

    assert is_upi_enabled() is False

    client = upi_env["app"].test_client()
    with client.session_transaction() as sess:
        sess["_upi_csrf_token"] = "tok-1"
    resp = client.post("/fees/upi/pay/INV-101", data={"csrf_token": "tok-1"})
    assert resp.status_code == 404

    with get_session() as s:
        with pytest.raises(ValueError, match="disabled"):
            create_payment_order(s, invoice_id="INV-101", student_id="stu-1", student_name="Aarav", base_amount=Decimal("500.00"))
