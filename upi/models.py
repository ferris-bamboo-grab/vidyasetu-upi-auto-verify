"""Additive SQLAlchemy models for VidyaSetu UPI Auto-Verify."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import declarative_base

Base = declarative_base()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UpiSetting(Base):
    __tablename__ = "upi_settings"
    __table_args__ = (CheckConstraint("id = 1", name="chk_upi_settings_singleton"),)

    id = Column(Integer, primary_key=True, default=1)
    upi_id = Column(String(120), nullable=False, default="")
    payee_name = Column(String(120), nullable=False, default="")
    imap_email = Column(String(255), nullable=False, default="")
    imap_app_password_enc = Column(Text, nullable=False, default="")
    is_enabled = Column(Boolean, nullable=False, default=False)
    updated_by = Column(String(120), nullable=True)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    @property
    def has_app_password(self) -> bool:
        return bool(self.imap_app_password_enc)


class UpiPaymentOrder(Base):
    __tablename__ = "upi_payment_orders"
    __table_args__ = (
        CheckConstraint("base_amount > 0", name="chk_upi_orders_base_positive"),
        CheckConstraint("unique_amount > 0", name="chk_upi_orders_unique_positive"),
        CheckConstraint(
            "status IN ('PENDING', 'PAID', 'LATE_PAID', 'EXPIRED', 'FAILED', 'REJECTED')",
            name="chk_upi_orders_status",
        ),
        Index("ix_upi_orders_status_amount", "status", "unique_amount"),
        Index("ix_upi_orders_base_amount_expires", "base_amount", "status", "expires_at"),
        Index("ix_upi_orders_invoice_id", "invoice_id"),
        Index("ix_upi_orders_student_id", "student_id"),
        Index(
            "uq_upi_payment_orders_utr",
            "utr",
            unique=True,
            postgresql_where=text("utr IS NOT NULL"),
            sqlite_where=text("utr IS NOT NULL"),
        ),
    )

    id = Column(String(40), primary_key=True)
    invoice_id = Column(String(64), nullable=False)
    student_id = Column(String(64), nullable=False)
    student_name = Column(String(160), nullable=True)
    base_amount = Column(Numeric(10, 2), nullable=False)
    unique_amount = Column(Numeric(10, 2), nullable=False)
    status = Column(String(20), nullable=False, default="PENDING")
    utr = Column(String(32), nullable=True)
    upi_uri = Column(Text, nullable=False)
    receipt_number = Column(String(64), nullable=True)
    failure_reason = Column(Text, nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    paid_at = Column(DateTime(timezone=True), nullable=True)
    reviewed_by = Column(String(120), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "invoice_id": self.invoice_id,
            "student_id": self.student_id,
            "student_name": self.student_name or "",
            "base_amount": f"{Decimal(str(self.base_amount)):.2f}",
            "unique_amount": f"{Decimal(str(self.unique_amount)):.2f}",
            "status": self.status,
            "utr": self.utr or "",
            "upi_uri": self.upi_uri,
            "receipt_number": self.receipt_number or "",
            "failure_reason": self.failure_reason or "",
            "expires_at": self.expires_at.isoformat() if self.expires_at else "",
            "paid_at": self.paid_at.isoformat() if self.paid_at else "",
            "reviewed_by": self.reviewed_by or "",
            "reviewed_at": self.reviewed_at.isoformat() if self.reviewed_at else "",
            "created_at": self.created_at.isoformat() if self.created_at else "",
        }


class UpiEmailCredit(Base):
    __tablename__ = "upi_email_credits"
    __table_args__ = (
        UniqueConstraint("utr", name="uq_upi_email_credits_utr"),
        UniqueConstraint("mailbox", "message_uid", name="uq_upi_email_credits_mailbox_uid"),
    )

    id = Column(BigInteger().with_variant(Integer(), "sqlite"), primary_key=True, autoincrement=True)
    message_uid = Column(String(128), nullable=False)
    mailbox = Column(String(64), nullable=False)
    sender_email = Column(String(255), nullable=False)
    sender_domain = Column(String(255), nullable=False)
    subject = Column(Text, nullable=True)
    amount = Column(Numeric(10, 2), nullable=False)
    utr = Column(String(32), nullable=False)
    matched_order_id = Column(String(40), ForeignKey("upi_payment_orders.id"), nullable=True)
    received_at = Column(DateTime(timezone=True), nullable=True)
    raw_snippet = Column(Text, nullable=True)
    processed_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class UpiAuditLog(Base):
    __tablename__ = "upi_audit_logs"
    __table_args__ = (Index("ix_upi_audit_logs_order_id", "order_id"),)

    id = Column(BigInteger().with_variant(Integer(), "sqlite"), primary_key=True, autoincrement=True)
    order_id = Column(String(40), ForeignKey("upi_payment_orders.id"), nullable=True)
    actor_type = Column(String(20), nullable=False)
    actor_id = Column(String(120), nullable=True)
    action = Column(String(80), nullable=False)
    metadata_json = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
