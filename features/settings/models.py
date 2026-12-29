"""Singleton UPI settings model with encrypted Gmail App Password."""

from __future__ import annotations

from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, Integer, String, Text
from extensions import Base, utcnow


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
