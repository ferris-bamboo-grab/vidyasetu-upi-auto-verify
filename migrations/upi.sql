-- Safe additive PostgreSQL (Neon) migration for VidyaSetu UPI Auto-Verify.
-- Does NOT alter or drop any existing fees/invoice/student tables.
-- Uses IF NOT EXISTS so re-running is safe.

BEGIN;

CREATE TABLE IF NOT EXISTS upi_settings (
    id INTEGER PRIMARY KEY DEFAULT 1,
    upi_id VARCHAR(120) NOT NULL DEFAULT '',
    payee_name VARCHAR(120) NOT NULL DEFAULT '',
    imap_email VARCHAR(255) NOT NULL DEFAULT '',
    imap_app_password_enc TEXT NOT NULL DEFAULT '',
    is_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    updated_by VARCHAR(120),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_upi_settings_singleton CHECK (id = 1)
);

-- Seed singleton row disabled by default
INSERT INTO upi_settings (id, is_enabled)
VALUES (1, FALSE)
ON CONFLICT (id) DO NOTHING;

CREATE TABLE IF NOT EXISTS upi_payment_orders (
    id VARCHAR(40) PRIMARY KEY,
    invoice_id VARCHAR(64) NOT NULL,
    student_id VARCHAR(64) NOT NULL,
    student_name VARCHAR(160),
    base_amount NUMERIC(10, 2) NOT NULL CHECK (base_amount > 0),
    unique_amount NUMERIC(10, 2) NOT NULL CHECK (unique_amount > 0),
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING'
        CHECK (status IN ('PENDING', 'PAID', 'LATE_PAID', 'EXPIRED', 'FAILED', 'REJECTED')),
    utr VARCHAR(32),
    upi_uri TEXT NOT NULL,
    receipt_number VARCHAR(64),
    failure_reason TEXT,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    paid_at TIMESTAMP WITH TIME ZONE,
    reviewed_by VARCHAR(120),
    reviewed_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

-- Block duplicate UTRs at the database level (multiple NULLs allowed in Postgres)
CREATE UNIQUE INDEX IF NOT EXISTS uq_upi_payment_orders_utr
    ON upi_payment_orders (utr)
    WHERE utr IS NOT NULL;

CREATE INDEX IF NOT EXISTS ix_upi_orders_status_amount
    ON upi_payment_orders (status, unique_amount);

CREATE INDEX IF NOT EXISTS ix_upi_orders_base_amount_expires
    ON upi_payment_orders (base_amount, status, expires_at);

CREATE INDEX IF NOT EXISTS ix_upi_orders_invoice_id
    ON upi_payment_orders (invoice_id);

CREATE INDEX IF NOT EXISTS ix_upi_orders_student_id
    ON upi_payment_orders (student_id);

-- Staging table for parsed bank/FamPay credit emails
CREATE TABLE IF NOT EXISTS upi_email_credits (
    id BIGSERIAL PRIMARY KEY,
    message_uid VARCHAR(128) NOT NULL,
    mailbox VARCHAR(64) NOT NULL,
    sender_email VARCHAR(255) NOT NULL,
    sender_domain VARCHAR(255) NOT NULL,
    subject TEXT,
    amount NUMERIC(10, 2) NOT NULL CHECK (amount > 0),
    utr VARCHAR(32) NOT NULL,
    matched_order_id VARCHAR(40) REFERENCES upi_payment_orders(id),
    received_at TIMESTAMP WITH TIME ZONE,
    raw_snippet TEXT,
    processed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_upi_email_credits_utr UNIQUE (utr),
    CONSTRAINT uq_upi_email_credits_mailbox_uid UNIQUE (mailbox, message_uid)
);

CREATE INDEX IF NOT EXISTS ix_upi_email_credits_amount_unmatched
    ON upi_email_credits (amount)
    WHERE matched_order_id IS NULL;

-- Immutable security & reconciliation audit log
CREATE TABLE IF NOT EXISTS upi_audit_logs (
    id BIGSERIAL PRIMARY KEY,
    order_id VARCHAR(40) REFERENCES upi_payment_orders(id),
    actor_type VARCHAR(20) NOT NULL CHECK (actor_type IN ('SYSTEM', 'ADMIN', 'STUDENT')),
    actor_id VARCHAR(120),
    action VARCHAR(80) NOT NULL,
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_upi_audit_logs_order_id
    ON upi_audit_logs (order_id);

COMMIT;
