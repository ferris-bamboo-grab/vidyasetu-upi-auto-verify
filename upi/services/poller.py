"""Gmail IMAP polling service (INBOX + [Gmail]/Spam every 10 seconds)."""

from __future__ import annotations

import email
import imaplib
import logging
import re
import time
from decimal import Decimal
from email.header import decode_header
from email.message import Message
from email.utils import parseaddr, parsedate_to_datetime
from typing import Optional

from upi.db import get_session
from upi.models import UpiSetting
from upi.security import decrypt_secret, is_allowed_sender_domain
from upi.services.matcher import process_detected_credit_email

logger = logging.getLogger("vidyasetu.upi.gmail_imap")

IMAP_HOST = "imap.gmail.com"
IMAP_PORT = 993
POLL_INTERVAL_SECONDS = 10
MAILBOXES = ("INBOX", "[Gmail]/Spam")

CREDIT_KEYWORDS = re.compile(
    r"\b(credited|received|deposited|upi\s+credit|payment\s+received|got\s+paid|money\s+received)\b",
    re.IGNORECASE,
)
DEBIT_SUBJECT = re.compile(r"\b(debited|sent|paid\s+to|withdrawn|otp)\b", re.IGNORECASE)
DEBIT_BODY = re.compile(r"\bhas\s+been\s+debited\b|\bdebited\s+by\b|\bdebited\s+for\b", re.IGNORECASE)

AMOUNT_PATTERNS = [
    re.compile(r"(?:₹|rs\.?|inr)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", re.IGNORECASE),
    re.compile(r"(?:amount|credited\s+(?:with|by))\s*[:\-]?\s*(?:₹|rs\.?|inr)?\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", re.IGNORECASE),
]
UTR_PATTERNS = [
    re.compile(r"\b(?:utr|rrn|upi\s*ref(?:erence)?(?:\s*no\.?|\s*id)?|ref(?:erence)?\s*no\.?|txn\s*id|transaction\s*id)\s*[:\-#]?\s*([A-Za-z0-9]{10,22})\b", re.IGNORECASE),
    re.compile(r"\b([0-9]{12})\b"),
]


def _decode_hdr(value: Optional[str]) -> str:
    if not value:
        return ""
    out = []
    for raw, charset in decode_header(value):
        out.append(raw.decode(charset or "utf-8", errors="replace") if isinstance(raw, bytes) else raw)
    return "".join(out)


def _extract_body(msg: Message) -> str:
    chunks: list[str] = []
    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            if "attachment" in str(part.get("Content-Disposition") or "").lower():
                continue
            if ctype in ("text/plain", "text/html"):
                payload = part.get_payload(decode=True)
                if payload:
                    txt = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
                    if ctype == "text/html":
                        txt = re.sub(r"<[^>]+>", " ", txt)
                    chunks.append(txt)
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            txt = payload.decode(msg.get_content_charset() or "utf-8", errors="replace")
            if msg.get_content_type() == "text/html":
                txt = re.sub(r"<[^>]+>", " ", txt)
            chunks.append(txt)
    return " ".join(" ".join(chunks).split())


def parse_credit_email(subject: str, body: str) -> Optional[tuple[Decimal, str]]:
    combined = f"{subject} {body}"
    if not CREDIT_KEYWORDS.search(combined):
        return None
    if DEBIT_BODY.search(combined):
        return None
    if DEBIT_SUBJECT.search(subject) and not CREDIT_KEYWORDS.search(subject):
        return None

    amount: Optional[Decimal] = None
    for pat in AMOUNT_PATTERNS:
        m = pat.search(combined)
        if m:
            try:
                parsed = Decimal(m.group(1).replace(",", "")).quantize(Decimal("0.01"))
                if parsed > 0:
                    amount = parsed
                    break
            except Exception:
                continue

    utr: Optional[str] = None
    for pat in UTR_PATTERNS:
        m = pat.search(combined)
        if m:
            utr = m.group(1).strip().upper()
            break

    return (amount, utr) if amount is not None and utr else None


def _handle_message(mailbox: str, uid: str, raw_bytes: bytes) -> Optional[dict]:
    msg = email.message_from_bytes(raw_bytes)
    _, sender_email = parseaddr(msg.get("From", ""))
    sender_email = sender_email.strip().lower()
    sender_domain = sender_email.split("@")[-1] if "@" in sender_email else ""
    if not is_allowed_sender_domain(sender_domain):
        return None

    subject = _decode_hdr(msg.get("Subject"))
    body = _extract_body(msg)
    parsed = parse_credit_email(subject, body)
    if not parsed:
        return None

    amount, utr = parsed
    received_at = None
    if msg.get("Date"):
        try:
            received_at = parsedate_to_datetime(msg.get("Date"))
        except Exception:
            received_at = None

    with get_session() as session:
        return process_detected_credit_email(
            session,
            message_uid=uid,
            mailbox=mailbox,
            sender_email=sender_email,
            sender_domain=sender_domain,
            subject=subject,
            amount=amount,
            utr=utr,
            received_at=received_at,
            raw_snippet=body[:400],
        )


def poll_once() -> int:
    with get_session() as session:
        setting = session.get(UpiSetting, 1)
        if not setting or not setting.is_enabled or not setting.imap_email or not setting.imap_app_password_enc:
            return 0
        imap_email = setting.imap_email
        imap_password = decrypt_secret(setting.imap_app_password_enc)

    processed = 0
    conn: Optional[imaplib.IMAP4_SSL] = None
    try:
        conn = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT, timeout=20)
        conn.login(imap_email, imap_password)
        for mailbox in MAILBOXES:
            st, _ = conn.select(f'"{mailbox}"', readonly=True)
            if st != "OK":
                continue
            st, data = conn.uid("search", None, "UNSEEN")
            if st != "OK" or not data or not data[0]:
                st, data = conn.uid("search", None, "ALL")
                if st != "OK" or not data or not data[0]:
                    continue
                uids = data[0].split()[-20:]
            else:
                uids = data[0].split()[-50:]

            for uid_b in uids:
                uid = uid_b.decode("ascii", errors="ignore")
                fst, msg_data = conn.uid("fetch", uid_b, "(BODY.PEEK[])")
                if fst != "OK" or not msg_data:
                    continue
                raw = next((i[1] for i in msg_data if isinstance(i, tuple) and len(i) >= 2), None)
                if not raw:
                    continue
                res = _handle_message(mailbox, uid, raw)
                if res:
                    processed += 1
                    logger.info("IMAP [%s] uid=%s -> %s", mailbox, uid, res)
    except Exception:
        logger.exception("Gmail IMAP poll error")
    finally:
        if conn is not None:
            try:
                conn.logout()
            except Exception:
                pass
    return processed


def run_poller_forever(interval_seconds: int = POLL_INTERVAL_SECONDS) -> None:
    logger.info("Starting Gmail IMAP poller (every %ss)...", interval_seconds)
    while True:
        poll_once()
        time.sleep(interval_seconds)
