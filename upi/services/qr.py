"""Dynamic UPI URI builder and mobile-friendly QR PNG generator."""

from __future__ import annotations

import io
from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import urlencode
import qrcode


def build_upi_uri(upi_id: str, payee_name: str, unique_amount: Decimal, order_id: str) -> str:
    amount_2dp = Decimal(str(unique_amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    params = {
        "pa": upi_id.strip(),
        "pn": payee_name.strip(),
        "am": f"{amount_2dp:.2f}",
        "cu": "INR",
        "tn": order_id,
    }
    return "upi://pay?" + urlencode(params)


def generate_qr_png_bytes(upi_uri: str) -> bytes:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=3,
    )
    qr.add_data(upi_uri)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0f172a", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
