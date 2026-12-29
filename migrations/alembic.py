"""Safe additive Alembic migration for VidyaSetu UPI Auto-Verify.

Revision ID: add_upi_auto_verify_tables
Revises:
Create Date: 2026-12-29
"""

from alembic import op
import sqlalchemy as sa


revision = "add_upi_auto_verify_tables"
down_revision = None  # Set to your current Alembic head revision
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "upi_settings",
        sa.Column("id", sa.Integer(), primary_key=True, server_default="1"),
        sa.Column("upi_id", sa.String(120), nullable=False, server_default=""),
        sa.Column("payee_name", sa.String(120), nullable=False, server_default=""),
        sa.Column("imap_email", sa.String(255), nullable=False, server_default=""),
        sa.Column("imap_app_password_enc", sa.Text(), nullable=False, server_default=""),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("updated_by", sa.String(120), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.CheckConstraint("id = 1", name="chk_upi_settings_singleton"),
    )

    op.create_table(
        "upi_payment_orders",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("invoice_id", sa.String(64), nullable=False),
        sa.Column("student_id", sa.String(64), nullable=False),
        sa.Column("student_name", sa.String(160), nullable=True),
        sa.Column("base_amount", sa.Numeric(10, 2), nullable=False),
        sa.Column("unique_amount", sa.Numeric(10, 2), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="PENDING"),
        sa.Column("utr", sa.String(32), nullable=True),
        sa.Column("upi_uri", sa.Text(), nullable=False),
        sa.Column("receipt_number", sa.String(64), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by", sa.String(120), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.CheckConstraint("base_amount > 0", name="chk_upi_orders_base_positive"),
        sa.CheckConstraint("unique_amount > 0", name="chk_upi_orders_unique_positive"),
        sa.CheckConstraint("status IN ('PENDING','PAID','LATE_PAID','EXPIRED','FAILED','REJECTED')", name="chk_upi_orders_status"),
    )
    op.create_index("ix_upi_orders_status_amount", "upi_payment_orders", ["status", "unique_amount"])
    op.create_index("ix_upi_orders_base_amount_expires", "upi_payment_orders", ["base_amount", "status", "expires_at"])
    op.create_index("ix_upi_orders_invoice_id", "upi_payment_orders", ["invoice_id"])
    op.create_index("ix_upi_orders_student_id", "upi_payment_orders", ["student_id"])
    op.create_index(
        "uq_upi_payment_orders_utr",
        "upi_payment_orders",
        ["utr"],
        unique=True,
        postgresql_where=sa.text("utr IS NOT NULL"),
    )

    op.create_table(
        "upi_email_credits",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("message_uid", sa.String(128), nullable=False),
        sa.Column("mailbox", sa.String(64), nullable=False),
        sa.Column("sender_email", sa.String(255), nullable=False),
        sa.Column("sender_domain", sa.String(255), nullable=False),
        sa.Column("subject", sa.Text(), nullable=True),
        sa.Column("amount", sa.Numeric(10, 2), nullable=False),
        sa.Column("utr", sa.String(32), nullable=False),
        sa.Column("matched_order_id", sa.String(40), sa.ForeignKey("upi_payment_orders.id"), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("raw_snippet", sa.Text(), nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.UniqueConstraint("utr", name="uq_upi_email_credits_utr"),
        sa.UniqueConstraint("mailbox", "message_uid", name="uq_upi_email_credits_mailbox_uid"),
    )

    op.create_table(
        "upi_audit_logs",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("order_id", sa.String(40), sa.ForeignKey("upi_payment_orders.id"), nullable=True),
        sa.Column("actor_type", sa.String(20), nullable=False),
        sa.Column("actor_id", sa.String(120), nullable=True),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_upi_audit_logs_order_id", "upi_audit_logs", ["order_id"])


def downgrade():
    op.drop_table("upi_audit_logs")
    op.drop_table("upi_email_credits")
    op.drop_table("upi_payment_orders")
    op.drop_table("upi_settings")
